import pytest
from app.core.plugin_registry import PluginRegistry , PluginState
from plugins.base import BasePlugin , PluginCategory , PluginMetadata

class DummyPlugin(BasePlugin):
    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name = "test-plugin",
            version = "0.1.0",
            description="A test Plugin",
            category=PluginCategory.REQUEST
        )

def test_plugin_discovery():
    registry = PluginRegistry()
    plugin = DummyPlugin()

    registry.discover(plugin)
    assert registry.get_plugin("test-plugin") is plugin
    assert registry.get_state("test-plugin") == PluginState.DISCOVERED

# test_plugin_discovery()

def test_duplicate_discovery_raises_error():
    registry = PluginRegistry()
    plugin = DummyPlugin()
    registry.discover(plugin)
    with pytest.raises(ValueError , match="already discovered"):
        registry.discover(plugin)

def test_valid_state_transitions():
    registry = PluginRegistry()
    plugin = DummyPlugin()
    registry.discover(plugin)

    registry.transition_to("test-plugin", PluginState.REGISTERED)
    assert registry.get_state("test-plugin") == PluginState.REGISTERED

    registry.transition_to("test-plugin", PluginState.VALIDATED)
    assert registry.get_state("test-plugin") == PluginState.VALIDATED

def test_invalid_state_transition_raises_error():
    registry = PluginRegistry()
    plugin = DummyPlugin()
    registry.discover(plugin)

    with pytest.raises(ValueError , match="Invalid state transition"):
        registry.transition_to("test-plugin" , PluginState.ACTIVE)

def test_get_plugin_by_state():
    registry = PluginRegistry()
    plugin = DummyPlugin()
    registry.discover(plugin)
    assert registry.get_plugin_by_state(PluginState.DISCOVERED) == [plugin]
    assert registry.get_plugin_by_state(PluginState.ACTIVE) == []
