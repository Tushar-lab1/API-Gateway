import asyncio

import pytest
from pydantic import BaseModel
from plugins.base import BasePlugin , PluginCategory , PluginMetadata

class DummyConfig(BaseModel):
    enabled : bool = True
    timeout : int = 10

class DummyPlugin(BasePlugin):
    config_model = DummyConfig

    def __init__(self):
        self.initialized = False
        self.stopped = False
        self.request_received = False

    # Check 1: Ensure the @property decorator is present
    # Check 2: Ensure the spelling is exactly "metadata"
    # Check 3: Ensure this is indented at the class level
    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name="dummy",
            version="1.0.0",
            description="A test plugin",
            category=PluginCategory.REQUEST,
        )

    async def initialize(self, config: BaseModel | None = None) -> None:
        self.initialized = True
        self.config = config

    async def shutdown(self) -> None:
        self.stopped = True

    async def on_request(self, context) -> None:
        self.request_received = True
        

def test_plugin_metadata():
    plugin = DummyPlugin()

    assert plugin.metadata.name == "dummy"
    assert plugin.metadata.version == "1.0.0"
    assert plugin.metadata.category == PluginCategory.REQUEST


def test_optional_hooks():
    plugin = DummyPlugin()

    # A plugin can inherit hooks it does not need.
    assert plugin.on_route.__func__ is BasePlugin.on_route
    assert plugin.before_upstream.__func__ is BasePlugin.before_upstream


def test_plugin_lifecycle():
    plugin = DummyPlugin()
    config = DummyConfig(enabled=True, timeout=20)

    async def run():
        await plugin.initialize(config)
        await plugin.on_request({})
        await plugin.shutdown()

    asyncio.run(run())

    assert plugin.initialized is True
    assert plugin.request_received is True
    assert plugin.stopped is True
    assert plugin.config.timeout == 20


def test_plugin_configuration_validation():
    config = DummyConfig(timeout=30)

    assert config.timeout == 30

    with pytest.raises(Exception):
        DummyConfig(timeout="invalid")


def test_metadata_is_mandatory():
    class IncompletePlugin(BasePlugin):
        pass

    with pytest.raises(TypeError):
        IncompletePlugin()
