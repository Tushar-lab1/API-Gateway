from collections import defaultdict
import time
from fastapi import Response
from pydantic import BaseModel

from app.core.context import GatewayContext
from plugins.base import BasePlugin , PluginCategory , PluginMetadata

class RateLimitConfig(BaseModel):
    max_requests : int = 5
    window_seconds : float = 60.0

class RateLimitPlugin(BasePlugin):

    config_model = RateLimitConfig
    def __init__(self):
        self._config = RateLimitConfig()
        self._requests: dict[str, list[float]] = defaultdict(list)

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name = "rate_limit",
            version="0.1.0",
            description="Rate Limit Plugin",
            category= PluginCategory.REQUEST
        )

    async def initialize(self, config : BaseModel | None = None) -> None:
        if isinstance(config , RateLimitConfig):
            self._config = config

    async def on_request(self, context : GatewayContext) ->None:
        client_id = context.request.client.host if context.request.client else "unknown"

        now = time.monotonic()
        recent = [
            t for t in self._requests[client_id]
            if (now - t) < self._config.window_seconds
        ]
        if len(recent) >= self._config.max_requests:
            self._requests[client_id] = recent
            context.abort(Response(content="Too Many Requests", status_code=429))
            return
        recent.append(now)
        self._requests[client_id] = recent
        