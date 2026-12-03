import logging
import time
from pydantic import BaseModel
from app.core.context import GatewayContext
from plugins.base import BasePlugin , PluginCategory , PluginMetadata

logger = logging.getLogger(__name__)

class LoggerConfig(BaseModel):
    add_timing_header : bool = True

class LoggerPlugin(BasePlugin):
    """
    Observer Plugin that measures request duration and logs request/response details
    """
    config_model = LoggerConfig

    def __init__(self):
        self._config = LoggerConfig()

    @property
    def metadata(self):
        return PluginMetadata(
            name="logger",
            version="0.1.0",
            description="A logger plugin",
            category=PluginCategory.OBSERVER
        )

    async def initialize(self, config: BaseModel | None = None) -> None:
        if isinstance(config, LoggerConfig):
            self._config = config

    async def on_request(self, context : GatewayContext) -> None:
        context.set("logger_start_time" , time.perf_counter())

    async def on_response(self, context: GatewayContext) -> None:
        start_time = context.get("logger_start_time")
        elapsed_ms = (time.perf_counter() - start_time)*1000 if start_time is not None else 0.0
        status_code= context.response.status_code if context.response else 0
        logger.info("%s %s -> %s (%.2fms)", context.request.method, context.request.url.path, status_code, elapsed_ms)
        if self._config.add_timing_header and context.response is not None:
            context.response.headers["X-Process-Time-Ms"] = f"{elapsed_ms:.2f}"