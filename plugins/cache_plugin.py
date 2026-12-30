import json
import logging
import os
from fastapi import Response
from pydantic import BaseModel
import redis.asyncio as aioredis

from app.core.context import GatewayContext
from plugins.base import BasePlugin, PluginCategory, PluginMetadata

logger = logging.getLogger(__name__)

class CacheConfig(BaseModel):
    redis_url: str = "redis://localhost:6379/0"
    ttl_seconds: int = 60

class CachePlugin(BasePlugin):
    """
    Request/Execution plugin that caches GET 200 responses in Redis.
    """
    config_model = CacheConfig
    def __init__(self , redis_client : aioredis.Redis | None = None):
        self._config = CacheConfig()
        self._redis = redis_client
        self._owns_client = redis_client is None

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name="cache",
            version="0.1.0",
            description="A cache plugin",
            category=PluginCategory.REQUEST
        )

    async def initialize(self, config: BaseModel | None = None) -> None:
        if isinstance(config , CacheConfig):
            self._config = config
        if self._redis is None:
            redis_url = os.getenv("REDIS_URL", self._config.redis_url)
            self._redis = aioredis.from_url(redis_url , decode_responses = True)

    async def shutdown(self) -> None:
        if self._redis is not None and self._owns_client:
            await self._redis.aclose()

    def _build_cache_key(self , context : GatewayContext) -> str:
        return f"gw:cache:{context.request.method}:{context.request.url.path}?{context.request.url.query}"

    async def on_request(self , context : GatewayContext) -> None:
        if context.request.method != "GET" or self._redis is None:
            return
        cache_key = self._build_cache_key(context)
        try:
            cached = await self._redis.get(cache_key)
        except Exception as e:
            logger.warning("Cache read failed: %s", e)
            return

        if cached is not None:
            data = json.loads(cached)
            headers = data.get("headers" , {})
            headers["X-Cache"] = "HIT"
            context.abort(Response(content = data["body"] , status_code=data["status_code"] , headers=headers))
            return
        else:
            context.set("cache_key", cache_key)


    async def after_upstream(self, context: GatewayContext) -> None:
        cache_key = context.get("cache_key")
        if not cache_key or self._redis is None or context.response is None:
            return
        if context.response.status_code != 200:
            return
        payload = json.dumps({
            "status_code" : context.response.status_code,
            "body" : context.response.body.decode("utf-8"),
            "headers" : dict(context.response.headers),
        })

        try:
            await self._redis.set(cache_key , payload , ex = self._config.ttl_seconds)
        except Exception as e:
            logger.warning("Cache read failed: %s", e)

        context.response.headers["X-Cache"] = "MISS"


