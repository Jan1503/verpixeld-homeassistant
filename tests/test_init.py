"""Setting up, staying up to date and taking down."""

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.verpixeld.const import DOMAIN
from custom_components.verpixeld.diagnostics import async_get_config_entry_diagnostics
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .common import LIGHT, PLAYER, later, state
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
    await later(hass, minutes=1)
    assert state(hass, PLAYER).state == "unavailable"
    host.down = False
    await later(hass, minutes=5)
    assert state(hass, PLAYER).state == "playing"


async def test_wall_restarts(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """Only the button to restart it stays."""
    host.walls[0]["state"] = "starting"
    await later(hass, minutes=1)
    assert state(hass, LIGHT).state == "unavailable"
    assert state(hass, "button.verpixeld_hallway_restart").state != "unavailable"


async def test_wall_refuses(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """A wall that runs but does not answer."""
    host.refuse["/api/layout/current"] = "busy"
    await later(hass, minutes=1)
    assert state(hass, LIGHT).state == "unavailable"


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
    await hass.async_block_till_done()
    assert state(hass, PLAYER).state == "playing"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """Helpful, and nothing about the home."""
    report = await async_get_config_entry_diagnostics(hass, running)
    assert report["walls"][0]["size"] == [384, 192]
    assert report["walls"][0]["extensions"] == ["Analog Clock"]
    for private in ("host.test", "Hallway", "hallway", "So What", "Evening"):
        assert private not in str(report)
