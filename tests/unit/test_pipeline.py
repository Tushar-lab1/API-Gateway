import asyncio
from fastapi import Response
from starlette.requests import Request

from app.core.context import GatewayContext
from app.core.pipeline import PipelineEngine
from plugins.base import BasePlugin, PluginCategory, PluginMetadata


def make_request(path: str = "/test") -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "headers": [],
    }
    return Request(scope)


class TracePlugin(BasePlugin):
    """Records every lifecycle hook call into context.state['trace']."""

    def __init__(self, name: str, abort_on_request: bool = False, fail_on_request: bool = False):
        self._name = name
        self._abort_on_request = abort_on_request
        self._fail_on_request = fail_on_request
        self.error_received: Exception | None = None

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name=self._name,
            version="0.1.0",
            description="Trace test plugin",
            category=PluginCategory.REQUEST,
        )

    def _record(self, context: GatewayContext, hook: str) -> None:
        trace = context.state.setdefault("trace", [])
        trace.append(f"{self._name}:{hook}")

    async def on_request(self, context: GatewayContext) -> None:
        self._record(context, "on_request")
        if self._fail_on_request:
            raise RuntimeError("plugin failure")
        if self._abort_on_request:
            context.abort(Response(content="Blocked", status_code=403))

    async def on_route(self, context: GatewayContext) -> None:
        self._record(context, "on_route")

    async def before_upstream(self, context: GatewayContext) -> None:
        self._record(context, "before_upstream")

    async def after_upstream(self, context: GatewayContext) -> None:
        self._record(context, "after_upstream")

    async def on_response(self, context: GatewayContext) -> None:
        self._record(context, "on_response")

    async def on_error(self, context: GatewayContext, error: Exception) -> None:
        self.error_received = error
        self._record(context, "on_error")


def test_pipeline_onion_execution_order():
    engine = PipelineEngine()
    context = GatewayContext(make_request())
    plugins = [TracePlugin("A"), TracePlugin("B")]

    async def run():
        await engine.run_inbound(context, plugins)
        await engine.run_outbound(context, plugins)

    asyncio.run(run())

    assert context.state["trace"] == [
        # Inbound: forward order (A -> B)
        "A:on_request",
        "B:on_request",
        "A:on_route",
        "B:on_route",
        "A:before_upstream",
        "B:before_upstream",
        # Outbound: reverse order (B -> A)
        "B:after_upstream",
        "A:after_upstream",
        "B:on_response",
        "A:on_response",
    ]


def test_pipeline_aborts_and_short_circuits():
    engine = PipelineEngine()
    context = GatewayContext(make_request())
    plugins = [TracePlugin("A", abort_on_request=True), TracePlugin("B")]

    async def run():
        await engine.run_inbound(context, plugins)
        await engine.run_outbound(context, plugins)

    asyncio.run(run())

    assert context.is_aborted is True
    assert context.response is not None
    assert context.response.status_code == 403
    assert context.state["trace"] == [
        "A:on_request",
        # B:on_request, on_route, before_upstream, after_upstream are all skipped!
        # on_response still runs in reverse order:
        "B:on_response",
        "A:on_response",
    ]


def test_pipeline_error_handling_invokes_on_error():
    engine = PipelineEngine()
    context = GatewayContext(make_request())
    failing_plugin = TracePlugin("A", fail_on_request=True)
    healthy_plugin = TracePlugin("B")

    async def run():
        await engine.run_inbound(context, [failing_plugin, healthy_plugin])

    asyncio.run(run())

    assert isinstance(failing_plugin.error_received, RuntimeError)
    assert "A:on_error" in context.state["trace"]
    assert "B:on_request" in context.state["trace"]
