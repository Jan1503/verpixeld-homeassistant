"""The integration in a real Home Assistant, with a host that only pretends."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.verpixeld.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError

from .conftest import URL

LIGHT = "light.verpixeld_hallway"
PLAYER = "media_player.verpixeld_hallway_player"


@pytest.fixture
async def entry(hass: HomeAssistant, host):
    """A host that is set up, and taken down at the end."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id="host.test:5001", data={"url": URL, "verify_ssl": False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


def sent(host, path: str):
    """Body of the last request to a path."""
    return next(body for method, url, body, _ in reversed(host.mock_calls) if method == "POST" and path in str(url))


async def test_states(hass: HomeAssistant, entry) -> None:
    """Every entity says what the host said."""
    light = hass.states.get(LIGHT)
    assert (light.state, light.attributes["brightness"]) == ("on", 102)
    player = hass.states.get(PLAYER)
    assert player.state == "playing"
    assert player.attributes["media_title"] == "So What"
    assert player.attributes["source"] == "Jazz"
    assert hass.states.get("select.verpixeld_hallway_layout").state == "Evening"
    assert hass.states.get("select.verpixeld_hallway_extension").attributes["options"] == ["Off", "Aquarium", "Fireplace"]
    assert hass.states.get("sensor.verpixeld_hallway_content").state == "Analog Clock"
    assert hass.states.get("switch.verpixeld_hallway_night_mode_schedule").state == "off"
    assert hass.states.get("camera.verpixeld_hallway_live_picture")
    assert hass.states.get("notify.verpixeld_hallway_message")


async def test_light(hass: HomeAssistant, entry, host) -> None:
    """Brightness is percent at the host."""
    await hass.services.async_call("light", "turn_on", {"entity_id": LIGHT, "brightness_pct": 30}, blocking=True)
    assert sent(host, "/light") == {"on": True, "brightness": 30}


async def test_show_extension(hass: HomeAssistant, entry, host) -> None:
    """An extension gets a canvas over the whole wall and its options."""
    data = {"entity_id": LIGHT, "extension": "fireplace", "duration": "00:30:00", "options": {"FlameSpeed": 40}}
    await hass.services.async_call(DOMAIN, "show_extension", data, blocking=True)
    canvas = sent(host, "/api/canvas/create")
    assert (canvas["width"], canvas["height"], canvas["zOrder"]) == (384, 192, 335)
    shown = sent(host, "/api/layout/assign")
    assert (shown["extensionName"], shown["config"]) == ("Fireplace", {"FlameSpeed": 40})
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "show_extension", data | {"extension": "Nothing"}, blocking=True)


async def test_message(hass: HomeAssistant, entry, host) -> None:
    """The action and the notify entity end in the same toast."""
    await hass.services.async_call(
        DOMAIN, "show_message", {"entity_id": LIGHT, "message": "Done", "severity": "success"}, blocking=True
    )
    assert sent(host, "/toast") == {"message": "Done", "title": "Home Assistant", "severity": "success"}
    await hass.services.async_call(
        "notify",
        "send_message",
        {"entity_id": "notify.verpixeld_hallway_message", "message": "Hello", "title": "Door"},
        blocking=True,
    )
    assert sent(host, "/toast") == {"message": "Hello", "title": "Door"}


async def test_player(hass: HomeAssistant, entry, host) -> None:
    """Volume, station and an address."""

    async def call(service: str, **data) -> None:
        await hass.services.async_call("media_player", service, {"entity_id": PLAYER, **data}, blocking=True)

    await call("volume_set", volume_level=0.25)
    await call("select_source", source="Jazz")
    await call("play_media", media_content_id="https://files.test/a.mp3", media_content_type="music")
    assert sent(host, "/youtube/play") == {"url": "https://files.test/a.mp3", "audioOnly": True}


async def test_flow(hass: HomeAssistant, host) -> None:
    """Address without https, then the same host again."""
    for expected in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        assert flow["type"] is FlowResultType.FORM
        done = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"url": "host.test:5001/", "verify_ssl": False}
        )
        assert done["type"] is expected
        await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.data["url"] == URL
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_flow_no_host(hass: HomeAssistant, aioclient_mock) -> None:
    """Nobody answers."""
    aioclient_mock.get("https://nobody.test/api/walls", exc=TimeoutError)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"url": "nobody.test", "verify_ssl": False})
    assert done["errors"] == {"base": "cannot_connect"}
