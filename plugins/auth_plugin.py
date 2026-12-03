import hmac
from fastapi import Response
from pydantic import BaseModel , Field

from app.core.context import GatewayContext
from plugins.base import BasePlugin , PluginCategory , PluginMetadata

class AuthConfig(BaseModel):
    api_keys: set[str] = Field(default_factory=set)
    header_name : str = "X-API-Key"

class AuthPlugin(BasePlugin):
    """
    Request Plugin that validates an API key header and aborts with 401 if invalid
    """
    config_model = AuthConfig

    def __init__(self):
        self._config = AuthConfig()

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name = "auth",
            version="0.1.0",
            description="An Auth Plugin",
            category= PluginCategory.REQUEST
        )

    async def initialize(self, config: BaseModel | None = None) -> None:
        if isinstance(config , AuthConfig):
            self._config = config


    async def on_request(self, context : GatewayContext) -> None:
        provided_key = context.request.headers.get(self._config.header_name)
        if provided_key is None:
            context.abort(Response(content="Unauthorized", status_code=401))
            return

        is_valid = any(
            hmac.compare_digest(provided_key, valid_key)
            for valid_key in self._config.api_keys
        )
        if not is_valid:
            context.abort(Response(content="Unauthorized", status_code=401))
            return

        context.set("authenticated", True)