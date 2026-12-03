import httpx
from fastapi import Response

from app.core.config import RouteConfig
from app.core.context import GatewayContext

HOP_BY_HOP_HEADERS = {"host", "connection", "keep-alive", "transfer-encoding", "content-length"}

class UpstreamProxy:
    """
    Forwards incoming GatewayContext requests to the matched upstream service.
    """
    def __init__(self , timeout: float = 10.0 , client : httpx.AsyncClient | None = None):
        self._timeout = timeout
        self._client = client

    def build_target_url(self , path : str , route : RouteConfig) -> str:
        """
        Build the upstream url applying strip_prefix if configured
        """
        target_path = path
        if route.strip_prefix and target_path.startswith(route.path_prefix):
            target_path = target_path[len(route.path_prefix):]
            if target_path == "":
                target_path = "/"
        return f"{route.upstream_url}{target_path}"

    async def forward(self , context : GatewayContext) -> Response:
        """
        Forwards the request in context to context.route.upstream_url and returns a fastapi  response
        """

        if not context.route:
            raise ValueError("No route attached to context")

        target_url = self.build_target_url(context.request.url.path , context.route)
        headers = {
            k: v
            for k, v in context.request.headers.items()
            if k.lower() not in HOP_BY_HOP_HEADERS
        }
        body = await context.request.body()
        try:
            if self._client is not None:
                upstream_resp = await self._send_request(
                    self._client,
                    context.request.method,
                    target_url,
                    context.request.query_params,
                    headers,
                    body,
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    upstream_resp = await self._send_request(
                        client,
                        context.request.method,
                        target_url,
                        context.request.query_params,
                        headers,
                        body,
                    )

        except httpx.TimeoutException:
            return Response(content="Gateway Timeout", status_code=504)
        except httpx.RequestError:
            return Response(content="Bad Gateway", status_code=502)

        resp_headers = {
            k: v
            for k, v in upstream_resp.headers.items()
            if k.lower() not in HOP_BY_HOP_HEADERS and k.lower() != "content-encoding"
        }
        return Response(
            content=upstream_resp.content,
            status_code=upstream_resp.status_code,
            headers=resp_headers,
        )

    async def _send_request(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        params,
        headers: dict[str, str],
        content: bytes,
    ) -> httpx.Response:
        return await client.request(
            method=method,
            url=url,
            params=params,
            headers=headers,
            content=content,
        )