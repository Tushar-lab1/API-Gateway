from typing import Any , Sequence
from app.core.plugin_registry import PluginRegistry , PluginState
from plugins.base import BasePlugin

async def startup_plugins(registry: PluginRegistry, plugins: Sequence[BasePlugin] , plugin_configs: dict[str , dict[str , Any]] | None = None) -> None:
    """
    Runs each plugin through:
    DISCOVERED -> REGISTERED -> VALIDATED -> INITIALIZED -> ACTIVE
    """
    configs = plugin_configs or {}

    for plugin in plugins:
        name = plugin.metadata.name
        registry.discover(plugin)
        registry.transition_to(name , PluginState.REGISTERED)

        if plugin.config_model is not None:
            raw_config = configs.get(name , {})
            validated_cfg = plugin.config_model(**raw_config)
        else:
            validated_cfg = None

        registry.transition_to(name , PluginState.VALIDATED)
        await plugin.initialize(validated_cfg)
        registry.transition_to(name , PluginState.INITIALIZED)
        registry.transition_to(name , PluginState.ACTIVE)

async def shutdown_plugins(registry : PluginRegistry):
    """
    Gracefully shuts down all ACTIVE plugins:
    ACTIVE -> SHUTTING_DOWN -> STOPPED
    """
    for plugin in registry.get_plugin_by_state(PluginState.ACTIVE):
        name = plugin.metadata.name
        registry.transition_to(name , PluginState.SHUTTING_DOWN)
        await plugin.shutdown()
        registry.transition_to(name , PluginState.STOPPED)
        
