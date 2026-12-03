from fastapi import APIRouter, Request , Response

from app.core.context import GatewayContext
from app.core.pipeline import PipelineEngine
from app.core.plugin_registry import PluginRegistry , PluginState
from app.core.proxy import UpstreamProxy
from app.core.router import Router

def create_gateway_router(gateway_router : Router , registry : PluginRegistry , pipeline : PipelineEngine , proxy : UpstreamProxy) -> APIRouter:
    api_router = APIRouter()

    @api_router.api_route(
        "/{full_path:path}",
        methods=["GET" , "POST" , "PUT" , "DELETE" , "PATCH"],
    )

    async def gateway_entry(request : Request , full_path : str) -> Response:
        matched_route = gateway_router.match(request.method , request.url.path)

        if matched_route is None:
            return Response(content="Route not found" , status_code=404)
        context = GatewayContext(request)
        context.route = matched_route

        active_plugins = [p for p in registry.get_plugin_by_state(PluginState.ACTIVE) if p.metadata.name in matched_route.plugins]

        await pipeline.run_inbound(context , active_plugins)
        if not context.is_aborted:
            context.response = await proxy.forward(context)

        await pipeline.run_outbound(context , active_plugins)
        return context.response or Response(status_code=500)

    return api_router