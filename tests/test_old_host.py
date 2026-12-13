"""A host from before December 2026: it is asked piece by piece, and ends of shows are kept here."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.verpixeld.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir

from .common import EXTENSION, LIGHT, PLAYER, act, later, settle, state
from .host import HOST_ID, FakeHost
from .test_media_player import FILM

ASSIGN = "/api/layout/assign"
REMOVE = "/api/canvas/Home%20Assistant/remove"


@pytest.fixture
def host(aioclient_mock: AiohttpClientMocker) -> FakeHost:
    """The old host."""
    return FakeHost(aioclient_mock, api=0)


async def test_reads_piece_by_piece(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """The same entities with the same states, known by its address."""
    assert state(hass, PLAYER).attributes["media_title"] == "So What"
    assert state(hass, LIGHT).attributes["brightness"] == 102
    assert state(hass, "number.verpixeld_hallway_sleep_timer").state == "12"
    host.radio["streamTitle"] = None
    await later(hass, seconds=6)
    assert state(hass, PLAYER).attributes["media_title"] == "Jazz"
    host.media = FILM | {"currentVideo": "/media/films/Metropolis.mkv"}
    await later(hass, seconds=12)
    player = state(hass, PLAYER)
    assert player.attributes["media_title"] == "Metropolis.mkv"
    assert (player.attributes["media_duration"], player.attributes["media_position"]) == (9000, 60)
    host.media = {"isRunning": False, "volume": 40}
    await later(hass, seconds=18)
    assert state(hass, PLAYER).state == "idle"


@pytest.mark.usefixtures("running")
async def test_needs_update(hass: HomeAssistant, host: FakeHost) -> None:
    """What such a host cannot do is refused before it is asked."""
    for action, data in (
        ("show_camera", {"camera": "camera.door"}),
        ("show_image", {"image": "https://files.test/a.jpg"}),
        ("show_message", {"message": "Hello", "duration": 60}),
        ("set_alarm", {"time": "06:30"}),
    ):
        with pytest.raises(HomeAssistantError):
            await act(hass, f"verpixeld.{action}", LIGHT, **data)
    assert host.paths() == []


@pytest.mark.usefixtures("running")
async def test_wall_refuses(hass: HomeAssistant, host: FakeHost) -> None:
    """A wall that runs but does not answer."""
    host.refuse["/api/layout/current"] = "busy"
    await later(hass, minutes=1)
    assert state(hass, LIGHT).state == "unavailable"


@pytest.mark.usefixtures("running")
async def test_update_makes_it_known(hass: HomeAssistant, running: MockConfigEntry, entry: MockConfigEntry, host: FakeHost) -> None:
    """After an update of the host it is known by its id, and tells its changes."""
    hass.config_entries.async_update_entry(entry, unique_id="host.test:5001")
    await later(hass, minutes=1)
    assert entry.unique_id == "host.test:5001"
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, f"old_host_{running.entry_id}")
    assert hass.states.get("switch.verpixeld_hallway_alarm") is None
    host.api = 2
    await later(hass, minutes=2)
    await settle(hass)
    assert state(hass, "switch.verpixeld_hallway_alarm").state == "on"
    assert not issues.async_get_issue(DOMAIN, f"old_host_{running.entry_id}")
    assert entry.unique_id == HOST_ID
    assert entry.runtime_data.gets_events("hallway")


@pytest.mark.usefixtures("running")
async def test_show_extension(hass: HomeAssistant, host: FakeHost) -> None:
    """An extension gets a canvas over the whole wall and its options, for a while."""
    options = {"FlameSpeed": 40}
    await act(hass, "verpixeld.show_extension", LIGHT, extension="fireplace ", duration="00:30:00", options=options)
    canvas = host.told("/api/canvas/create")
    assert (canvas["width"], canvas["height"], canvas["zOrder"]) == (384, 192, 335)
    assert host.told(ASSIGN) == {"canvasName": "Home Assistant", "extensionName": "Fireplace", "config": options}
    await later(hass, minutes=1)
    assert state(hass, EXTENSION).state == "Fireplace"
    assert REMOVE not in host.paths()
    await later(hass, minutes=31)
    assert REMOVE in host.paths()


@pytest.mark.usefixtures("running")
async def test_hide_extension(hass: HomeAssistant, host: FakeHost) -> None:
    """By hand, and only when there is something to hide."""
    await act(hass, "verpixeld.hide_extension", LIGHT)
    assert REMOVE not in host.paths()
    await act(hass, "select.select_option", EXTENSION, option="Aquarium")
    assert host.told(ASSIGN)["extensionName"] == "Aquarium"
    await act(hass, "select.select_option", EXTENSION, option="off")
    assert REMOVE in host.paths()


@pytest.mark.usefixtures("running")
async def test_show_extension_fails(hass: HomeAssistant, host: FakeHost) -> None:
    """Unknown to the host, or refused by it."""
    with pytest.raises(ServiceValidationError):
        await act(hass, "verpixeld.show_extension", LIGHT, extension="Nothing")
    host.refuse[ASSIGN] = "broken"
    with pytest.raises(HomeAssistantError):
        await act(hass, "verpixeld.show_extension", LIGHT, extension="Fireplace")


async def test_unload_forgets_end(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """Nothing fires after the entry is gone."""
    await act(hass, "verpixeld.show_extension", LIGHT, extension="Fireplace", duration="00:30:00")
    assert await hass.config_entries.async_unload(running.entry_id)
    await later(hass, minutes=31)
    assert REMOVE not in host.paths()


@pytest.mark.usefixtures("running")
async def test_end_fails(hass: HomeAssistant, host: FakeHost, caplog: pytest.LogCaptureFixture) -> None:
    """The host is away when the time is up."""
    await act(hass, "verpixeld.show_extension", LIGHT, extension="Fireplace", duration="00:30:00")
    host.down = True
    await later(hass, minutes=31)
    assert "could not be ended" in caplog.text
