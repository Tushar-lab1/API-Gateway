# Reusable and Pluggable API Gateway

A modular, async API Gateway built with **FastAPI**, **HTTPX**, and **Pydantic**, featuring declarative YAML routing, an ordered inbound/outbound plugin pipeline, built-in auth/rate-limiting/logging plugins, a state-machine-backed plugin registry, and Docker support.

---

## Features

- **Async Reverse Proxy (`UpstreamProxy`)**: Forwards `GET`, `POST`, `PUT`, `DELETE`, and `PATCH` requests using `httpx.AsyncClient`, strips hop-by-hop headers, supports optional path prefix stripping (`strip_prefix`), and handles upstream failures gracefully (`502 Bad Gateway`, `504 Gateway Timeout`).
- **Declarative YAML Routing & Plugin Config (`Router`, `GatewayConfig`)**: Validates route and plugin configurations with **Pydantic** (`RouteConfig`, `GatewayConfig`), supports `GATEWAY_CONFIG_PATH`, and performs longest-prefix + HTTP method matching.
- **Built-in Plugins**:
  - **Authentication (`AuthPlugin` / `auth`)**: Constant-time (`hmac.compare_digest`) API key validation against a configurable header (default `X-API-Key`), returning `401 Unauthorized` on missing or invalid keys.
  - **Rate Limiting (`RateLimitPlugin` / `rate_limit`)**: Sliding-window per-client IP rate limiter (`max_requests`, `window_seconds`), returning `429 Too Many Requests` when exceeded.
  - **Logging & Timing (`LoggerPlugin` / `logger`)**: Logs request method, path, status code, and latency, and optionally attaches `X-Process-Time-Ms` response headers (`add_timing_header`).
- **Lifecycle-Managed Plugin Pipeline (`PipelineEngine`, `plugin_loader`)**: Startup/shutdown wired into FastAPI's `lifespan` (`startup_plugins` / `shutdown_plugins`), executing active per-route plugins sequentially across inbound hooks (`on_request` → `on_route` → `before_upstream`) and in reverse order across outbound hooks (`after_upstream` → `on_response`), with request-abort short-circuiting and `on_error` isolation.
- **Plugin Registry State Machine (`PluginRegistry`)**: Tracks plugin lifecycles through explicit state transitions (`DISCOVERED` → `REGISTERED` → `VALIDATED` → `INITIALIZED` → `ACTIVE` → `SHUTTING_DOWN` → `STOPPED`).
- **Container-Ready (`Dockerfile`)**: Multi-layer `python:3.13-slim` image running as a non-root user (`appuser`) on port `8000`.
- **Health Check**: Exposes `GET /health` returning service health status.

---

## Request Lifecycle

```text
Incoming Request
       │
       ▼
  Router.match(method, path) ──(no match)──▶ 404 Route not found
       │
       ▼
  GatewayContext(request, route)
       │
       ▼
  Inbound Pipeline (active route plugins in order)
    on_request ─▶ on_route ─▶ before_upstream
       │
       ├──(if not context.is_aborted)──▶ UpstreamProxy.forward(context)
       │
       ▼
  Outbound Pipeline (active route plugins in reverse order)
    after_upstream (if not aborted) ─▶ on_response (always runs)
       │
       ▼
  Final HTTP Response
```

---

## Project Structure

```text
API-Gateway/
├── app/
│   ├── main.py                  # FastAPI app factory (create_app) & lifespan
│   ├── api/
│   │   ├── gateway.py           # Catch-all gateway router & request orchestration
│   │   └── health.py            # GET /health endpoint
│   └── core/
│       ├── config.py            # Pydantic config models & YAML loader
│       ├── context.py           # GatewayContext (request, response, state, abort)
│       ├── pipeline.py          # PipelineEngine (inbound/outbound hook execution)
│       ├── plugin_loader.py     # startup_plugins & shutdown_plugins lifecycle runner
│       ├── plugin_registry.py   # PluginRegistry & PluginState state machine
│       ├── proxy.py             # UpstreamProxy (HTTPX forwarding & error handling)
│       └── router.py            # Longest-prefix HTTP route matcher
├── configs/
│   └── routes.yaml              # Declarative route & plugin configuration
├── plugins/
│   ├── base.py                  # BasePlugin contract, PluginMetadata, PluginCategory
│   ├── auth_plugin.py           # API key authentication plugin (auth)
│   ├── logger_plugin.py         # Request logging & timing header plugin (logger)
│   └── rate_limit_plugin.py     # Sliding-window rate limiter plugin (rate_limit)
├── scripts/
│   └── benchmark.py             # Reproducible latency & throughput benchmark
├── tests/
│   ├── contract/
│   │   └── test_plugin_contract.py
│   └── unit/
│       ├── test_config_and_router.py
│       ├── test_pipeline.py
│       ├── test_plugin_registry.py
│       ├── test_plugins.py
│       └── test_proxy_and_gateway.py
├── Dockerfile
├── .dockerignore
├── requirements.docker.txt
└── requirements.txt
```

---

## Getting Started

### Prerequisites

- Python 3.11+ (tested on Python 3.13.7)

### Local Installation

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### Running the Gateway

```bash
uvicorn app.main:app --reload --port 8000
```

You can override the config file path via `GATEWAY_CONFIG_PATH` (defaults to `configs/routes.yaml`).

Verify it is running:

```bash
curl http://127.0.0.1:8000/health
# {"status":"Healthy","service":"API Gateway"}
```

### Running with Docker

```bash
docker build -t api-gateway .
docker run -p 8000:8000 api-gateway
```

To mount a custom config file:

```bash
docker run -p 8000:8000 -e GATEWAY_CONFIG_PATH=/app/configs/routes.yaml -v $(pwd)/configs/routes.yaml:/app/configs/routes.yaml:ro api-gateway
```

---

## Configuration (`configs/routes.yaml`)

Routes and plugin settings are defined declaratively in YAML and validated on startup via `load_gateway_config`:

```yaml
routes:
  - name: users-service
    path_prefix: /api/users
    upstream_url: http://localhost:8001
    methods:
      - GET
      - POST
      - PUT
      - DELETE
    plugins:
      - logger
      - auth
    strip_prefix: true

  - name: orders-service
    path_prefix: /api/orders
    upstream_url: http://localhost:8002
    methods:
      - GET
      - POST
    plugins:
      - logger
      - rate_limit
    strip_prefix: false

plugins:
  logger:
    add_timing_header: true
  auth:
    api_keys:
      - dev-secret-key
  rate_limit:
    max_requests: 10
    window_seconds: 60.0
```

### Route Fields

| Field | Description |
|---|---|
| `name` | Unique identifier for the route |
| `path_prefix` | URL prefix starting with `/` (matched longest-first) |
| `upstream_url` | Target service base URL (`http://` or `https://`) |
| `methods` | Allowed HTTP methods (defaults to `GET`, `POST`, `PUT`, `DELETE`, `PATCH`) |
| `plugins` | Ordered list of active plugin names to run for this route |
| `strip_prefix` | Whether to strip `path_prefix` before forwarding to upstream |

### Built-in Plugin Configs

| Plugin | Config Options |
|---|---|
| `logger` | `add_timing_header` (`bool`, default `true`) |
| `auth` | `api_keys` (`set[str]`), `header_name` (`str`, default `"X-API-Key"`) |
| `rate_limit` | `max_requests` (`int`, default `5`), `window_seconds` (`float`, default `60.0`) |

---

## Plugin Contract

Custom plugins subclass `BasePlugin` from `plugins/base.py`:

- **Categories (`PluginCategory`)**: `REQUEST`, `EXECUTION`, `OBSERVER`
- **Metadata (`PluginMetadata`)**: Immutable `name`, `version`, `description`, `category`
- **Lifecycle & Hooks**:
  - `initialize(config)` / `shutdown()`
  - `on_request(context)`
  - `on_route(context)`
  - `before_upstream(context)`
  - `after_upstream(context)`
  - `on_error(context, error)`
  - `on_response(context)`
  - `on_event(context, event)`

---

## Testing

Run the unit and contract test suites with `pytest`:

```bash
pytest -q
```

---

## Benchmarking

A self-contained benchmark script is included at `scripts/benchmark.py`. It spins up a minimal FastAPI echo upstream and the API Gateway in separate Uvicorn processes on `127.0.0.1` (using a shared `httpx.AsyncClient` connection pool), runs 3 rounds each for latency and concurrent throughput, and reports medians.

```bash
python scripts/benchmark.py
```

### Measured Results (3-Run Median)

- **Environment:** Windows 11, Python 3.13.7, 8 CPU cores, 1 Uvicorn worker each (`127.0.0.1`)
- **Workload:** 200 sequential requests/round (overhead) and 500 requests @ 25 concurrent connections/round (throughput)
- **Direct upstream p95:** `10.00 ms`
- **Gateway p95:** `19.75 ms`
- **p95 Proxy Overhead:** **`9.82 ms`**
- **Throughput (@ 25 concurrent):** **`152.7 req/s`**
