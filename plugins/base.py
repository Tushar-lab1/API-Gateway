"""
A Plugin Contract Interface
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any
from pydantic import BaseModel


class PluginCategory(str, Enum):
    REQUEST = "request" # dev-note : Inspects or modifies incoming requests (e.g., auth, validation, rate limiting).
    EXECUTION = "execution" # dev-note : Participates in routing or upstream execution (e.g., load balancing, retries, circuit breaking).
    OBSERVER = "observer" # dev-note : Passively monitors traffic without altering it (e.g., metrics, tracing, audit logging).


@dataclass(frozen=True) # dev-note : (frozen = True) means read-only. makes instances immutable, preventing a plugin or the gateway from accidentally modifying metadata at runtime.
class PluginMetadata:
    name: str
    version: str
    description: str
    category: PluginCategory


# An abstract class template that other developers must use to build their own specific plugins.
class BasePlugin(ABC):
    """
    Base Contract for all API Gateway Plugins
    """

    config_model: type[BaseModel] | None = None

    @property
    @abstractmethod
    def metadata(self) -> PluginMetadata:
        """Return plugin identification and category information."""
        raise NotImplementedError

    async def initialize(self, config: BaseModel | None = None) -> None:
        """Called when plugin is initalized"""
        pass

    async def shutdown(self) -> None:
        """Called when plugin is shutdown"""
        pass

    async def on_request(self, context: Any) -> None:
        pass

    async def on_route(self, context: Any) -> None:
        pass

    async def before_upstream(self, context: Any) -> None:
        pass

    async def after_upstream(self, context: Any) -> None:
        pass

    async def on_error(self, context: Any, error: Exception) -> None:
        pass

    async def on_response(self, context: Any) -> None:
        pass

    async def on_event(self, context: Any, event: str) -> None:
        pass