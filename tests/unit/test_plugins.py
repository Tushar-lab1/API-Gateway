import asyncio

import httpx
from fastapi import Response
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core.context import GatewayContext
from app.core.plugin_loader import shutdown_plugins, startup_plugins
from app.core.plugin_registry import PluginRegistry, PluginState
from app.core.proxy import UpstreamProxy
from app.main import create_app
from plugins.auth_plugin import AuthConfig, AuthPlugin
from plugins.logger_plugin import LoggerConfig, LoggerPlugin
from plugins.rate_limit_plugin import RateLimitConfig, RateLimitPlugin


def make_request(path: str = "/test", headers: list[tuple[bytes, bytes]] | None = None) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "headers": headers or [],
        "client": ("127.0.0.1", 12345),
    }
    return Request(scope)


def test_logger_plugin_adds_timing_header():
    plugin = LoggerPlugin()
    context = GatewayContext(make_request())
    context.response = Response(content="ok", status_code=200)

    async def run():
        await plugin.initialize(LoggerConfig(add_timing_header=True))
        await plugin.on_request(context)
        await plugin.on_response(context)

    asyncio.run(run())

    assert "X-Process-Time-Ms" in context.response.headers
    assert float(context.response.headers["X-Process-Time-Ms"]) >= 0.0


def test_auth_plugin_validates_api_key():
    plugin = AuthPlugin()

    async def run_missing():
        await plugin.initialize(AuthConfig(api_keys={"secret-key-1"}))
        ctx = GatewayContext(make_request())
        await plugin.on_request(ctx)
        return ctx

    ctx_missing = asyncio.run(run_missing())
    assert ctx_missing.is_aborted is True
    assert ctx_missing.response.status_code == 401

    async def run_valid():
        ctx = GatewayContext(make_request(headers=[(b"x-api-key", b"secret-key-1")]))
        await plugin.on_request(ctx)
        return ctx

    ctx_valid = asyncio.run(run_valid())
    assert ctx_valid.is_aborted is False
    assert ctx_valid.get("authenticated") is True


def test_rate_limit_plugin_blocks_excess_requests():
    plugin = RateLimitPlugin()

    async def run():
        await plugin.initialize(RateLimitConfig(max_requests=2, window_seconds=60.0))
        results = []
        for _ in range(3):
            ctx = GatewayContext(make_request())
            await plugin.on_request(ctx)
            results.append(ctx)
        return results

    contexts = asyncio.run(run())
    assert contexts[0].is_aborted is False
    assert contexts[1].is_aborted is False
    assert contexts[2].is_aborted is True
    assert contexts[2].response.status_code == 429


def test_plugin_loader_startup_and_shutdown():
    registry = PluginRegistry()
    plugins = [LoggerPlugin(), AuthPlugin()]

    async def run():
        await startup_plugins(
            registry,
            plugins,
            plugin_configs={"auth": {"api_keys": ["k1"]}},
        )
        assert registry.get_state("logger") == PluginState.ACTIVE
        assert registry.get_state("auth") == PluginState.ACTIVE

        await shutdown_plugins(registry)
        assert registry.get_state("logger") == PluginState.STOPPED
        assert registry.get_state("auth") == PluginState.STOPPED

    asyncio.run(run())


def test_full_gateway_with_lifespan_plugins():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    proxy = UpstreamProxy(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    app = create_app(
        proxy=proxy,
        plugin_configs={
            "auth": {"api_keys": {"my-secret"}},
            "rate_limit": {"max_requests": 2, "window_seconds": 60.0},
        },
    )

    # `with TestClient(app)` triggers FastAPI lifespan startup & shutdown!
    with TestClient(app) as client:
        # 1. /api/users requires auth + logger (from configs/routes.yaml)
        unauth = client.get("/api/users/42")
        assert unauth.status_code == 401
        assert "X-Process-Time-Ms" in unauth.headers

        authed = client.get("/api/users/42", headers={"X-API-Key": "my-secret"})
        assert authed.status_code == 200
        assert authed.json() == {"ok": True}
        assert "X-Process-Time-Ms" in authed.headers

        # 2. /api/orders requires rate_limit + logger (max_requests=2)
        assert client.get("/api/orders").status_code == 200
        assert client.get("/api/orders").status_code == 200
        limited = client.get("/api/orders")
        assert limited.status_code == 429
        assert "X-Process-Time-Ms" in limited.headers
