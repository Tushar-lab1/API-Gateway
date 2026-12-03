from fastapi import FastAPI

from app.api.gateway import create_gateway_router
from app.api.health import router as health_router
from app.core.config import load_gateway_config
from app.core.pipeline import PipelineEngine
from app.core.plugin_registry import PluginRegistry
from app.core.proxy import UpstreamProxy
from app.core.router import Router


def create_app(
    config_path: str = "configs/routes.yaml",
    registry: PluginRegistry | None = None,
    proxy: UpstreamProxy | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Reusable and Pluggable API Gateway",
        description="A modular API Gateway built using FastAPI",
        version="0.1.0",
    )

    config = load_gateway_config(config_path)
    gateway_router = Router(config)
    plugin_registry = registry or PluginRegistry()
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