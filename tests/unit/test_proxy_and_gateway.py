import httpx
from fastapi import Response
from fastapi.testclient import TestClient

from app.core.plugin_registry import PluginRegistry, PluginState
from app.core.proxy import UpstreamProxy
from app.main import create_app
from plugins.base import BasePlugin, PluginCategory, PluginMetadata


class HeaderInjectorPlugin(BasePlugin):
    """Test plugin that adds a custom header on response."""

    def __init__(self, name: str = "logger", block: bool = False):
        self._name = name
        self._block = block

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name=self._name,
            version="0.1.0",
            description="Test plugin",
            category=PluginCategory.REQUEST,
        )

    async def on_request(self, context) -> None:
        if self._block:
            context.abort(Response(content="Unauthorized", status_code=401))

    async def on_response(self, context) -> None:
        if context.response is not None:
            context.response.headers["X-Gateway-Plugin"] = self._name


def _activate_plugin(registry: PluginRegistry, plugin: BasePlugin) -> None:
    name = plugin.metadata.name
    registry.discover(plugin)
    for state in (
        PluginState.REGISTERED,
        PluginState.VALIDATED,
        PluginState.INITIALIZED,
        PluginState.ACTIVE,
    ):
        registry.transition_to(name, state)


def test_health_endpoint():
    app = create_app()
    client = TestClient(app)

    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "Healthy", "service": "API Gateway"}


def test_unknown_route_returns_404():
    app = create_app()
    client = TestClient(app)

    resp = client.get("/does/not/exist")
    assert resp.status_code == 404


def test_proxy_forwards_with_strip_prefix_and_plugins():
    captured_request: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_request["url"] = str(request.url)
        captured_request["method"] = request.method
        return httpx.Response(200, json={"user_id": 42})

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    proxy = UpstreamProxy(client=mock_client)

    registry = PluginRegistry()
    _activate_plugin(registry, HeaderInjectorPlugin(name="logger"))

    app = create_app(registry=registry, proxy=proxy)
    client = TestClient(app)

    resp = client.get("/api/users/42?active=true")

    assert resp.status_code == 200
    assert resp.json() == {"user_id": 42}
    # strip_prefix=True in configs/routes.yaml strips /api/users -> /42
    assert captured_request["url"] == "http://localhost:8001/42?active=true"
    assert captured_request["method"] == "GET"
    # Outbound plugin ran and added its header
    assert resp.headers["X-Gateway-Plugin"] == "logger"


def test_proxy_handles_timeout_and_connect_error():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    timeout_proxy = UpstreamProxy(
        client=httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
    )
    client_timeout = TestClient(create_app(proxy=timeout_proxy))
    assert client_timeout.get("/api/users/1").status_code == 504

    def connect_error_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    error_proxy = UpstreamProxy(
        client=httpx.AsyncClient(transport=httpx.MockTransport(connect_error_handler))
    )
    client_error = TestClient(create_app(proxy=error_proxy))
    assert client_error.get("/api/users/1").status_code == 502


def test_plugin_abort_skips_upstream_proxy():
    upstream_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal upstream_called
        upstream_called = True
        return httpx.Response(200)

    proxy = UpstreamProxy(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    registry = PluginRegistry()
    _activate_plugin(registry, HeaderInjectorPlugin(name="auth", block=True))

    app = create_app(registry=registry, proxy=proxy)
    client = TestClient(app)

    resp = client.get("/api/users/42")

    assert resp.status_code == 401
    assert resp.text == "Unauthorized"
    assert upstream_called is False
    # on_response still ran even though auth aborted!
    assert resp.headers["X-Gateway-Plugin"] == "auth"
