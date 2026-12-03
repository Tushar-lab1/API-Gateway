from typing import Any
from fastapi import Request , Response
from app.core.config import RouteConfig

class GatewayContext:

    def __init__(self , request : Request):
        self.request: Request = request
        self.response: Response | None = None
        self.state: dict[str , Any] = {}
        self.route : RouteConfig | None = None
        self.is_aborted: bool = False

    def abort(self , response : Response) -> None:
        self.response = response
        self.is_aborted = True

    def get(self , key : str , default : Any = None) -> Any:
        return self.state.get(key , default)

    def set(self , key : str , value : Any) -> None:
        self.state[key] = value