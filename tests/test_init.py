"""Setting up, staying up to date and taking down."""

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.verpixeld.const import DOMAIN
from custom_components.verpixeld.diagnostics import async_get_config_entry_diagnostics
from custom_components.verpixeld.entity import _model
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .common import LAYOUT, LIGHT, PLAYER, later, settle, state
from .host import FakeHost


async def test_unload(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """Nothing stays behind."""
    assert running.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(running.entry_id)
    assert running.state is ConfigEntryState.NOT_LOADED
    assert state(hass, LIGHT).state == "unavailable"


async def test_no_host(hass: HomeAssistant, entry: MockConfigEntry, host: FakeHost) -> None:
    """Home Assistant tries again later."""
    host.down = True
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_host_away_and_back(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """Unavailable while the host is away."""
    host.down = True
    host.hang_up()
    await later(hass, minutes=1)
    assert state(hass, PLAYER).state == "unavailable"
    host.down = False
    await later(hass, minutes=5)
    assert state(hass, PLAYER).state == "playing"


async def test_wall_restarts(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """Only the button to restart it stays."""
    host.walls[0]["state"] = "starting"
    host.hang_up()
    await later(hass, minutes=1)
    assert state(hass, LIGHT).state == "unavailable"
    assert state(hass, "button.verpixeld_hallway_restart").state != "unavailable"


async def test_wall_refuses(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """A wall that runs but does not answer."""
    host.refuse["/api/state/events"] = 503
    host.refuse["/api/state"] = "busy"
    host.hang_up()
    await later(hass, minutes=1)
    assert state(hass, LIGHT).state == "unavailable"


async def test_events(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """Changes arrive without asking, also those of the lists."""
    assert running.runtime_data.gets_events("hallway")
    host.walls[0]["light"]["brightness"] = 80
    host.layouts.append("Night")
    host.lists = "2"
    host.tell()
    await settle(hass)
    assert state(hass, LIGHT).attributes["brightness"] == 204
    assert "Night" in state(hass, LAYOUT).attributes["options"]


async def test_events_break(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """Without events it asks, and listens again as soon as it can."""
    host.refuse["/api/state/events"] = 503
    host.hang_up()
    host.walls[0]["light"]["brightness"] = 80
    await later(hass, seconds=6)
    assert not running.runtime_data.gets_events("hallway")
    assert state(hass, LIGHT).attributes["brightness"] == 204
    host.refuse.clear()
    await later(hass, seconds=12)
    assert running.runtime_data.gets_events("hallway")


async def test_events_make_no_sense(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """Something unexpected is not fatal."""
    host.events[0].feed_data(b'data: {"light": 1}\n\n')
    await settle(hass)
    await later(hass, minutes=1)
    assert state(hass, LIGHT).state == "on"


async def test_walls_come_and_go(
    hass: HomeAssistant, running: MockConfigEntry, host: FakeHost, device_registry: dr.DeviceRegistry
) -> None:
    """A device per wall, as long as the host has it."""
    host.walls.append(host.wall("studio", "Studio"))
    await later(hass, minutes=1)
    assert state(hass, "light.verpixeld_studio").state == "on"
    device = device_registry.async_get_device_by_identifier((DOMAIN, f"{running.entry_id}_studio"), running.entry_id)
    assert device
    assert device.model == "LED wall 384 x 192"
    assert device.configuration_url == "https://host.test:5001/wall/studio/"

    host.walls.pop()
    await later(hass, minutes=2)
    assert hass.states.get("light.verpixeld_studio") is None
    host.walls.append(host.wall("studio", "Studio"))
    await later(hass, minutes=3)
    assert state(hass, "light.verpixeld_studio").state == "on"


async def test_lists_fail(hass: HomeAssistant, entry: MockConfigEntry, host: FakeHost) -> None:
    """Without names for the lists the rest works."""
    host.refuse["/api/favorites"] = "broken"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert state(hass, PLAYER).state == "playing"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """Helpful, and nothing about the home."""
    report = await async_get_config_entry_diagnostics(hass, running)
    assert report["walls"][0]["size"] == [384, 192]
    assert report["walls"][0]["extensions"] == ["Analog Clock"]
    for private in ("host.test", "Hallway", "hallway", "So What", "Evening"):
        assert private not in str(report)


def test_model_in_the_language_of_home_assistant() -> None:
    """Home Assistant has no translations for models, so the wall names its own."""
    assert _model("de", 512, 384) == "LED-Wand 512 x 384"
    assert _model("en-GB", None, None) == "LED wall"
