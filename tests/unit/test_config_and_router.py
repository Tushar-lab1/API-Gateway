import pytest
from pydantic import ValidationError

from app.core.config import GatewayConfig, RouteConfig, load_gateway_config
from app.core.router import Router


def test_load_gateway_config_from_yaml():
    config = load_gateway_config("configs/routes.yaml")

    assert len(config.routes) == 2
    assert config.routes[0].name == "users-service"
    assert config.routes[0].path_prefix == "/api/users"
    assert config.routes[0].strip_prefix is True
    assert config.routes[1].name == "orders-service"


def test_load_missing_config_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_gateway_config("configs/does_not_exist.yaml")


def test_route_config_validators():
    with pytest.raises(ValidationError):
        RouteConfig(
            name="bad-prefix",
            path_prefix="api/users",
            upstream_url="http://localhost:8001",
        )

    with pytest.raises(ValidationError):
        RouteConfig(
            name="bad-upstream",
            path_prefix="/api/users",
            upstream_url="ftp://localhost:8001",
        )

    route = RouteConfig(
        name="normalized",
        path_prefix="/api/users",
        upstream_url="http://localhost:8001/",
        methods=["get", "Post"],
    )
    assert route.upstream_url == "http://localhost:8001"
    assert route.methods == ["GET", "POST"]


def test_router_longest_prefix_wins():
    config = GatewayConfig(
        routes=[
            RouteConfig(name="general", path_prefix="/api", upstream_url="http://localhost:8000"),
            RouteConfig(name="users", path_prefix="/api/users", upstream_url="http://localhost:8001"),
        ]
    )
    router = Router(config)

    matched = router.match("GET", "/api/users/42")
    assert matched is not None
    assert matched.name == "users"

    matched_general = router.match("GET", "/api/health")
    assert matched_general is not None
    assert matched_general.name == "general"


def test_router_segment_boundary_and_method_filtering():
    config = GatewayConfig(
        routes=[
            RouteConfig(
                name="single-user",
                path_prefix="/api/user",
                upstream_url="http://localhost:8001",
                methods=["GET"],
            )
        ]
    )
    router = Router(config)

    # Exact match and sub-path match should succeed
    assert router.match("get", "/api/user") is not None
    assert router.match("GET", "/api/user/42") is not None

    # Segment boundary: /api/users must NOT match /api/user
    assert router.match("GET", "/api/users") is None

    # Disallowed HTTP method must NOT match
    assert router.match("DELETE", "/api/user/42") is None
