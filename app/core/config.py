from typing import Any
from pydantic import BaseModel , Field , field_validator
from pathlib import Path
import yaml

class RouteConfig(BaseModel):
    """
    Config for a single gateway route
    """
    name : str
    path_prefix : str
    upstream_url : str
    methods: list[str] = Field(default_factory= lambda: ["GET" , "POST" , "PUT" , "DELETE" , "PATCH"])
    plugins: list[str] = Field(default_factory=list)
    strip_prefix: bool = False


    @field_validator('path_prefix')
    @classmethod
    def must_start_with_slash(cls , v : str) -> str:
        if v.startswith("/"):
            return v
        else:
            raise ValueError("The prefix path should start with /")

    @field_validator('upstream_url')
    @classmethod
    def must_start_with_http(cls , v : str) -> str:
        if v.startswith("http://") or v.startswith("https://"):
            if(v.endswith("/")):
                v = v.rstrip("/")
            return v
        else:
            raise ValueError("The upstream url should start with http:// or https://")


    @field_validator('methods')
    @classmethod
    def must_contain_uppercase(cls , v : list) -> list:
        return [m.upper() for m in v]


class GatewayConfig(BaseModel):
    """
    Top level gateway config
    """
    routes: list[RouteConfig] = Field(default_factory=list)
    plugins: dict[str, dict[str, Any]] = Field(default_factory=dict)

def load_gateway_config(config_path : str | Path) -> GatewayConfig:
    """
    Reads a YAML file and vaidates it into a gatewayconfig
    """
    path = Path(config_path)

    if not path.exists():
        raise FileNotFoundError(f"No file is there on path {path}")

    with open(path , "r" , encoding="utf-8") as f:
        raw_data = yaml.safe_load(f) or {}
        return GatewayConfig(**raw_data) 