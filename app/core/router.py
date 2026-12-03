from app.core.config import GatewayConfig , RouteConfig

class Router:
    """
    Matches incoming HTTP (method , path) requests to a configured RouteConfig
    """

    def __init__(self , config : GatewayConfig):
        self._routes = sorted(config.routes , key = lambda r : len(r.path_prefix) , reverse=True)

    def match(self , method : str , path: str) -> RouteConfig | None:
        """
        Returns the best matching RouteConfig for a given HTTP method and path or None if no route matches
        """

        m = method.upper()
        for route in self._routes:
            if m in route.methods:
                if self._path_matches(path , route.path_prefix):
                    return route
        return None

    def _path_matches(self , path: str , prefix : str) -> bool:
        if prefix == "/" or path == prefix or path.startswith(prefix + "/"):
            return True
        return False
