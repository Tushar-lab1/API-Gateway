"""Reproducible benchmark for the API Gateway.

Measures:
1. p95 proxy overhead (direct FastAPI echo upstream vs. through the gateway)
2. Throughput (requests/sec) at fixed concurrency

Usage:
    python scripts/benchmark.py
"""

from __future__ import annotations

import argparse
import asyncio
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI

# Ensure project root is on sys.path when invoked as `python scripts/benchmark.py`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.proxy import UpstreamProxy  # noqa: E402
from app.main import create_app  # noqa: E402


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = int(round((pct / 100.0) * (len(sorted_values) - 1)))
    return sorted_values[idx]


def run_upstream_server(port: int) -> None:
    echo_app = FastAPI()

    @echo_app.get("/ping")
    async def ping() -> dict[str, bool]:
        return {"ok": True}

    uvicorn.run(echo_app, host="127.0.0.1", port=port, workers=1, log_level="warning")


def run_gateway_server(port: int, config_path: str) -> None:
    shared_client = httpx.AsyncClient(
        timeout=10.0,
        trust_env=False,
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=50),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            await shared_client.aclose()

    gateway_app = create_app(
        config_path=config_path,
        proxy=UpstreamProxy(client=shared_client),
    )
    gateway_app.router.lifespan_context = lifespan
    uvicorn.run(gateway_app, host="127.0.0.1", port=port, workers=1, log_level="warning")


async def _wait_ready(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout_s
    async with httpx.AsyncClient(timeout=1.0, trust_env=False) as client:
        while time.perf_counter() < deadline:
            try:
                resp = await client.get(url)
                if resp.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.1)
    raise RuntimeError(f"Server at {url} did not become ready within {timeout_s}s")


async def _measure_latencies(url: str, n_requests: int, warmup: int = 20) -> list[float]:
    latencies_ms: list[float] = []
    async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
        for _ in range(warmup):
            r = await client.get(url)
            r.raise_for_status()

        for _ in range(n_requests):
            t0 = time.perf_counter()
            r = await client.get(url)
            t1 = time.perf_counter()
            r.raise_for_status()
            latencies_ms.append((t1 - t0) * 1000.0)

    latencies_ms.sort()
    return latencies_ms


async def _measure_throughput(url: str, concurrency: int, total_requests: int) -> tuple[float, float]:
    """Return (req_per_sec, p95_latency_ms)."""
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)

    async with httpx.AsyncClient(timeout=15.0, trust_env=False, limits=limits) as client:
        for _ in range(concurrency):
            r = await client.get(url)
            r.raise_for_status()

        async def one_req() -> None:
            async with sem:
                t0 = time.perf_counter()
                r = await client.get(url)
                t1 = time.perf_counter()
                r.raise_for_status()
                latencies_ms.append((t1 - t0) * 1000.0)

        t_start = time.perf_counter()
        await asyncio.gather(*(one_req() for _ in range(total_requests)))
        elapsed = time.perf_counter() - t_start

    latencies_ms.sort()
    rps = total_requests / elapsed
    p95 = _percentile(latencies_ms, 95)
    return rps, p95


async def run_benchmarks(
    upstream_url: str,
    gateway_url: str,
    rounds: int = 3,
    latency_requests: int = 200,
    concurrency: int = 25,
    throughput_requests: int = 500,
) -> None:
    await _wait_ready(f"{upstream_url}/ping")
    await _wait_ready(f"{gateway_url}/api/echo/ping")

    print("=== Environment ===", flush=True)
    print(f"OS: {platform.platform()}", flush=True)
    print(f"Python: {platform.python_version()}", flush=True)
    print(f"CPU cores: {os.cpu_count()}", flush=True)
    print("Uvicorn workers: 1 (separate processes on 127.0.0.1)", flush=True)
    print(f"Latency sample: {latency_requests} sequential requests/round ({rounds} rounds)", flush=True)
    print(f"Throughput sample: {throughput_requests} requests @ {concurrency} concurrent connections ({rounds} rounds)", flush=True)
    print(flush=True)

    overhead_p95_runs: list[float] = []
    direct_p95_runs: list[float] = []
    gateway_p95_runs: list[float] = []

    for i in range(1, rounds + 1):
        direct_lats = await _measure_latencies(f"{upstream_url}/ping", latency_requests)
        gw_lats = await _measure_latencies(f"{gateway_url}/api/echo/ping", latency_requests)
        direct_p95 = _percentile(direct_lats, 95)
        gw_p95 = _percentile(gw_lats, 95)
        overhead = max(0.0, gw_p95 - direct_p95)
        direct_p95_runs.append(direct_p95)
        gateway_p95_runs.append(gw_p95)
        overhead_p95_runs.append(overhead)
        print(
            f"[Overhead Round {i}] direct p95={direct_p95:.2f} ms | "
            f"gateway p95={gw_p95:.2f} ms | overhead={overhead:.2f} ms",
            flush=True,
        )

    rps_runs: list[float] = []
    conc_p95_runs: list[float] = []
    for i in range(1, rounds + 1):
        rps, p95 = await _measure_throughput(
            f"{gateway_url}/api/echo/ping",
            concurrency=concurrency,
            total_requests=throughput_requests,
        )
        rps_runs.append(rps)
        conc_p95_runs.append(p95)
        print(f"[Throughput Round {i}] {rps:.1f} req/s | p95={p95:.2f} ms", flush=True)

    print(flush=True)
    print("=== Median Results ===", flush=True)
    print(f"Direct upstream p95: {statistics.median(direct_p95_runs):.2f} ms", flush=True)
    print(f"Gateway p95:         {statistics.median(gateway_p95_runs):.2f} ms", flush=True)
    print(f"p95 Proxy Overhead:  {statistics.median(overhead_p95_runs):.2f} ms", flush=True)
    print(f"Throughput (@{concurrency} conc): {statistics.median(rps_runs):.1f} req/s", flush=True)
    print(f"Concurrent p95:      {statistics.median(conc_p95_runs):.2f} ms", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve-upstream", type=int, default=0)
    parser.add_argument("--serve-gateway", type=int, default=0)
    parser.add_argument("--config", type=str, default="")
    args = parser.parse_args()

    if args.serve_upstream:
        run_upstream_server(args.serve_upstream)
        return
    if args.serve_gateway:
        run_gateway_server(args.serve_gateway, args.config)
        return

    upstream_port = _find_free_port()
    gateway_port = _find_free_port()

    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as tmp:
        tmp.write(
            f"""routes:
  - name: echo-service
    path_prefix: /api/echo
    upstream_url: http://127.0.0.1:{upstream_port}
    methods:
      - GET
    plugins: []
    strip_prefix: true
"""
        )
        tmp_config_path = tmp.name

    upstream_proc = subprocess.Popen(
        [sys.executable, __file__, "--serve-upstream", str(upstream_port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    gateway_proc = subprocess.Popen(
        [sys.executable, __file__, "--serve-gateway", str(gateway_port), "--config", tmp_config_path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        asyncio.run(
            run_benchmarks(
                upstream_url=f"http://127.0.0.1:{upstream_port}",
                gateway_url=f"http://127.0.0.1:{gateway_port}",
            )
        )
    finally:
        gateway_proc.terminate()
        upstream_proc.terminate()
        gateway_proc.wait(timeout=5)
        upstream_proc.wait(timeout=5)
        Path(tmp_config_path).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
