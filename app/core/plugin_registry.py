from enum import Enum
from typing import Dict

from plugins.base import BasePlugin

class PluginState(str , Enum):
    DISCOVERED = "discovered"
    REGISTERED = "registered"
    VALIDATED = "validated"
    INITIALIZED = "initialized"
    ACTIVE = "active"
    SHUTTING_DOWN = "shutting_down"
    STOPPED = "stopped"

class PluginRegistry:

    ALLOWED_TRANSITIONS = {
        PluginState.DISCOVERED: {PluginState.REGISTERED},
        PluginState.REGISTERED : {PluginState.VALIDATED},
        PluginState.VALIDATED: {PluginState.INITIALIZED},
        PluginState.INITIALIZED: {PluginState.ACTIVE},
        PluginState.ACTIVE: {PluginState.SHUTTING_DOWN},
        PluginState.SHUTTING_DOWN: {PluginState.STOPPED},
        PluginState.STOPPED: set(),
    }

    def __init__(self):
        self._plugins : Dict[str , BasePlugin] = {}
        self._states : Dict[str , PluginState] = {}

    def discover(self , plugin : BasePlugin) -> None:
        name = plugin.metadata.name
        # version = plugin.metadata.version
        # description = plugin.metadata.description
        # category = plugin.metadata.category

        if name in self._plugins:
            raise ValueError(f"Plugin {name} is already discovered")
        self._plugins[name] = plugin
        self._states[name] = PluginState.DISCOVERED

    def transition_to(self , plugin_name : str , target_state: PluginState) -> None:
        if plugin_name not in self._plugins:
            raise ValueError(f"Plugin {plugin_name} not found in the registry")

        current_state = self._states[plugin_name]
        allowed = self.ALLOWED_TRANSITIONS.get(current_state , set())

        if target_state not in allowed:
            raise ValueError(f"Invalid state transition for {plugin_name} : Cannot transition from {current_state} to {target_state}")

        self._states[plugin_name] = target_state

    def get_plugin(self , name: str) -> BasePlugin | None:
        # if name not in self._plugins:
        #     raise ValueError(f"Plugin name not found")
        return self._plugins.get(name)

    def get_state(self , name : str) -> PluginState | None:
        # if name not in self._plugins:
        #     raise ValueError(f"Plugin not found")
        return self._states.get(name)

    def get_plugin_by_state(self , state : PluginState) -> list[BasePlugin] | None:
        matching_plugins: list[BasePlugin] = []
        for name , current_state in self._states.items():
            if current_state == state:
                matching_plugins.append(self._plugins[name])
        return matching_plugins