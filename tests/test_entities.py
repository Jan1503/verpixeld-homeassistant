"""Everything but the player."""

from datetime import timedelta

import pytest

from homeassistant.components.camera import async_get_image
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .common import EXTENSION, LAYOUT, LIGHT, act, settle, state
from .host import FakeHost

pytestmark = pytest.mark.usefixtures("running")


async def test_states(hass: HomeAssistant) -> None:
    """Every entity says what the host said."""
    light = state(hass, LIGHT)
    assert (light.state, light.attributes["brightness"]) == ("on", 102)
    assert state(hass, LAYOUT).state == "Evening"
    assert state(hass, LAYOUT).attributes["options"] == ["Evening", "Morning"]
    assert state(hass, EXTENSION).state == "off"
    assert state(hass, EXTENSION).attributes["options"] == [
        "off",
        "Dashboard: Overview",
        "Dashboard: Wall",
        "Aquarium",
        "Fireplace",
    ]
    assert state(hass, "sensor.verpixeld_hallway_content").state == "Analog Clock"
    assert state(hass, "switch.verpixeld_hallway_night_mode_schedule").state == "off"
    assert state(hass, "number.verpixeld_hallway_sleep_timer").state == "0"


async def test_alarm(hass: HomeAssistant, host: FakeHost) -> None:
    """Next time, switch, button, and an event for every ringing."""
    event = "event.verpixeld_hallway_alarm_ringing"
    assert state(hass, "sensor.verpixeld_hallway_next_alarm").state == "2030-01-02T05:30:00+00:00"
    assert state(hass, event).state == "unknown"
    alarm = "switch.verpixeld_hallway_alarm"
    assert state(hass, alarm).state == "on"
    await act(hass, "switch.turn_off", alarm)
    await act(hass, "button.press", "button.verpixeld_hallway_stop_alarm")
    assert host.paths() == ["/api/alarms/enabled?on=false", "/api/alarms/stop?player=true"]

    host.alarm = {"on": True, "next": None, "rangAt": "2026-12-13T05:30:00.1234567Z", "rangLabel": "Work"}
    host.tell()
    await settle(hass)
    rang = state(hass, event)
    assert (rang.attributes["event_type"], rang.attributes["alarm"]) == ("ringing", "Work")
    host.walls[0]["light"]["brightness"] = 80
    host.tell()
    await settle(hass)
    assert state(hass, event).state == rang.state


async def test_spectrum(hass: HomeAssistant, host: FakeHost) -> None:
    """Only with an audio panel."""
    spectrum = "switch.verpixeld_hallway_spectrum"
    assert state(hass, spectrum).state == "off"
    await act(hass, "switch.turn_on", spectrum)
    assert host.paths() == ["/api/spectrum?on=true"]
    host.spectrum = {"available": False, "on": False}
    host.tell()
    await settle(hass)
    assert state(hass, spectrum).state == "unavailable"


async def test_identify(hass: HomeAssistant, host: FakeHost) -> None:
    """The wall shows its name."""
    assert state(hass, "binary_sensor.verpixeld_hallway_night").state == "off"
    await act(hass, "button.press", "button.verpixeld_hallway_identify")
    assert host.paths() == ["/api/identify"]


async def test_sleep_timer(hass: HomeAssistant, host: FakeHost) -> None:
    """Minutes until then."""
    host.sleep_until = (dt_util.utcnow() + timedelta(minutes=11, seconds=30)).isoformat()
    host.tell()
    await settle(hass)
    assert state(hass, "number.verpixeld_hallway_sleep_timer").state == "12"


async def test_light(hass: HomeAssistant, host: FakeHost) -> None:
    """Brightness is percent at the host."""
    await act(hass, "light.turn_on", LIGHT, brightness_pct=30)
    assert host.told("/api/walls/hallway/light") == {"on": True, "brightness": 30}
    await act(hass, "light.turn_off", LIGHT)
    assert host.told("/api/walls/hallway/light") == {"on": False}


async def test_night_mode(hass: HomeAssistant, host: FakeHost) -> None:
    """The schedule, on and off."""
    for action, on in (("switch.turn_on", True), ("switch.turn_off", False)):
        await act(hass, action, "switch.verpixeld_hallway_night_mode_schedule")
        assert host.told("/api/walls/hallway/light") == {"nightMode": on}


async def test_buttons_and_lists(hass: HomeAssistant, host: FakeHost) -> None:
    """One request each."""
    await act(hass, "button.press", "button.verpixeld_hallway_remember_song")
    await act(hass, "button.press", "button.verpixeld_hallway_restart")
    await act(hass, "number.set_value", "number.verpixeld_hallway_sleep_timer", value=30)
    await act(hass, "select.select_option", LAYOUT, option="Morning")
    assert host.paths() == [
        "/api/songs/save",
        "/api/walls/hallway/restart",
        "/api/sleep?minutes=30",
        "/api/layout/load/Morning",
    ]


async def test_camera(hass: HomeAssistant, host: FakeHost) -> None:
    """The picture of the wall, or none."""
    assert (await async_get_image(hass, "camera.verpixeld_hallway_live_picture")).content == b"picture"
    host.refuse["/api/preview/frame"] = 503
    with pytest.raises(HomeAssistantError):
        await async_get_image(hass, "camera.verpixeld_hallway_live_picture")


async def test_notify(hass: HomeAssistant, host: FakeHost) -> None:
    """A toast with a title."""
    await act(hass, "notify.send_message", "notify.verpixeld_hallway_message", message="Hello", title="Door")
    assert host.told("/api/homeassistant/toast") == {"message": "Hello", "title": "Door"}


@pytest.mark.parametrize(
    ("refusal", "key"), [("Nothing is playing", "refused"), (404, "host_too_old"), (302, "not_reached")]
)
async def test_refusals(hass: HomeAssistant, host: FakeHost, refusal: str | int, key: str) -> None:
    """The reason reaches the user."""
    host.refuse["/api/songs/save"] = refusal
    with pytest.raises(HomeAssistantError) as caught:
        await act(hass, "button.press", "button.verpixeld_hallway_remember_song")
    assert caught.value.translation_key == key
