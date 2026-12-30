import asyncio
import json

from fastapi import Response
from starlette.requests import Request

from app.core.context import GatewayContext
from plugins.cache_plugin import CacheConfig, CachePlugin


def make_request(method: str = "GET", path: str = "/api/orders", query: str = "") -> Request:
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query.encode("utf-8"),
        "headers": [],
        "client": ("127.0.0.1", 12345),
    }
    return Request(scope)


class FakeRedis:
    """In-memory async Redis double for testing CachePlugin without a Redis server."""

    def __init__(self, fail: bool = False):
        self.store: dict[str, tuple[str, int | None]] = {}
        self.fail = fail
        self.closed = False

    async def get(self, key: str) -> str | None:
        if self.fail:
            raise ConnectionError("Redis unavailable")
        entry = self.store.get(key)
        return entry[0] if entry is not None else None

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        if self.fail:
            raise ConnectionError("Redis unavailable")
        self.store[key] = (value, ex)

    async def aclose(self) -> None:
        self.closed = True


def test_cache_miss_then_hit():
    fake_redis = FakeRedis()
    plugin = CachePlugin(redis_client=fake_redis)

    async def run():
        await plugin.initialize(CacheConfig(ttl_seconds=120))

        # 1st request: MISS -> upstream runs -> after_upstream caches response
        ctx_miss = GatewayContext(make_request("GET", "/api/orders", "page=1"))
        await plugin.on_request(ctx_miss)
        assert ctx_miss.is_aborted is False
        assert ctx_miss.get("cache_key") == "gw:cache:GET:/api/orders?page=1"

        ctx_miss.response = Response(content='{"items": [1, 2]}', status_code=200)
        await plugin.after_upstream(ctx_miss)
        assert ctx_miss.response.headers["X-Cache"] == "MISS"

        # Verify TTL was passed to Redis
        _, ttl = fake_redis.store["gw:cache:GET:/api/orders?page=1"]
        assert ttl == 120

        # 2nd request: HIT -> on_request aborts with cached response
        ctx_hit = GatewayContext(make_request("GET", "/api/orders", "page=1"))
        await plugin.on_request(ctx_hit)
        assert ctx_hit.is_aborted is True
        assert ctx_hit.response is not None
        assert ctx_hit.response.status_code == 200
        assert ctx_hit.response.headers["X-Cache"] == "HIT"
        assert json.loads(ctx_hit.response.body) == {"items": [1, 2]}

    asyncio.run(run())


def test_cache_skips_non_get_and_non_200():
    fake_redis = FakeRedis()
    plugin = CachePlugin(redis_client=fake_redis)

    async def run():
        await plugin.initialize(CacheConfig())

        # POST request should bypass cache
        ctx_post = GatewayContext(make_request("POST", "/api/orders"))
        await plugin.on_request(ctx_post)
        assert ctx_post.get("cache_key") is None

        # GET returning 500 should NOT be cached
        ctx_err = GatewayContext(make_request("GET", "/api/orders"))
        await plugin.on_request(ctx_err)
        ctx_err.response = Response(content="Internal Error", status_code=500)
        await plugin.after_upstream(ctx_err)

        assert fake_redis.store == {}

    asyncio.run(run())


def test_cache_fails_open_when_redis_is_down():
    fake_redis = FakeRedis(fail=True)
    plugin = CachePlugin(redis_client=fake_redis)

    async def run():
        await plugin.initialize(CacheConfig())
        ctx = GatewayContext(make_request("GET", "/api/orders"))

        # Should not crash or abort when Redis raises ConnectionError
        await plugin.on_request(ctx)
        assert ctx.is_aborted is False

        ctx.response = Response(content="ok", status_code=200)
        await plugin.after_upstream(ctx)
        assert ctx.response.status_code == 200
        assert "X-Cache" not in ctx.response.headers

    asyncio.run(run())
