import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from app.api.gateway import create_gateway_router
from app.api.health import router as health_router
from app.core.config import load_gateway_config
from app.core.pipeline import PipelineEngine
from app.core.plugin_registry import PluginRegistry
from app.core.proxy import UpstreamProxy
from app.core.router import Router
from app.core.plugin_loader import shutdown_plugins , startup_plugins
from plugins.auth_plugin import AuthPlugin
from plugins.logger_plugin import LoggerPlugin
from plugins.rate_limit_plugin import RateLimitPlugin
from plugins.cache_plugin import CachePlugin


def create_app(
    config_path: str | None = None,
    registry: PluginRegistry | None = None,
    proxy: UpstreamProxy | None = None,
    plugin_configs: dict[str, dict[str, Any]] | None = None,
) -> FastAPI:
    resolved_config_path = config_path or os.getenv("GATEWAY_CONFIG_PATH", "configs/routes.yaml")
    config = load_gateway_config(resolved_config_path)
    resolved_plugin_configs = plugin_configs if plugin_configs is not None else config.plugins
    gateway_router = Router(config)
    plugin_registry = registry or PluginRegistry()
    default_plugins = [LoggerPlugin(), AuthPlugin(), RateLimitPlugin(), CachePlugin()]

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Runs ONCE when the server starts:
        if registry is None:
            await startup_plugins(plugin_registry, default_plugins, resolved_plugin_configs)
        yield
        # Runs ONCE when the server shuts down:
        if registry is None:
            await shutdown_plugins(plugin_registry)

    app = FastAPI(
        title="Reusable and Pluggable API Gateway",
        description="A modular API Gateway built using FastAPI",
        version="0.1.0",
        lifespan=lifespan,
    )

    pipeline = PipelineEngine()
    upstream_proxy = proxy or UpstreamProxy()

    app.include_router(health_router)
    app.include_router(
        create_gateway_router(
            gateway_router=gateway_router,
            registry=plugin_registry,
            pipeline=pipeline,
            proxy=upstream_proxy,
        )
    )
    
    return app


app = create_app()