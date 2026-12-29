"""The actions."""

from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.verpixeld.const import DOMAIN
from homeassistant.components.media_source import PlayMedia
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.network import NoURLAvailableError

from .common import EXTENSION, LIGHT, act, settle, state
from .host import FakeHost

SHOW = "/api/show"


@pytest.mark.usefixtures("running")
async def test_show_extension(hass: HomeAssistant, host: FakeHost) -> None:
    """The host gets the options and when to end it."""
    options = {"FlameSpeed": 40}
    await act(hass, "verpixeld.show_extension", LIGHT, extension="fireplace ", duration="00:30:00", options=options)
    assert host.told(SHOW) == {"extension": "Fireplace", "config": options, "seconds": 1800}
    host.tell()
    await settle(hass)
    assert state(hass, EXTENSION).state == "Fireplace"
    assert state(hass, "sensor.verpixeld_hallway_content").state == "Fireplace"
    await act(hass, "verpixeld.hide_extension", LIGHT)
    assert host.paths() == [SHOW, SHOW]
    host.tell()
    await settle(hass)
    assert state(hass, EXTENSION).state == "off"


@pytest.mark.usefixtures("running")
async def test_select_extension(hass: HomeAssistant, host: FakeHost) -> None:
    """The same from the list."""
    await act(hass, "select.select_option", EXTENSION, option="Aquarium")
    assert host.told(SHOW) == {"extension": "Aquarium"}
    await act(hass, "select.select_option", EXTENSION, option="off")
    assert host.told(SHOW) is None


@pytest.mark.usefixtures("running")
async def test_show_extension_fails(hass: HomeAssistant, host: FakeHost) -> None:
    """Unknown to the host, or refused by it."""
    with pytest.raises(ServiceValidationError):
        await act(hass, "verpixeld.show_extension", LIGHT, extension="Nothing")
    host.refuse[SHOW] = "broken"
    with pytest.raises(HomeAssistantError):
        await act(hass, "verpixeld.show_extension", LIGHT, extension="Fireplace")


@pytest.mark.usefixtures("running")
async def test_show_dashboard(hass: HomeAssistant, host: FakeHost) -> None:
    """By its title or address, also one the host has not told about yet."""
    board = {"extension": "HA Dashboard", "title": "Dashboard: Wall", "config": {"Dashboard": "dashboard-wall"}}
    await act(hass, "select.select_option", EXTENSION, option="Dashboard: Wall")
    assert host.told(SHOW) == board
    host.tell()
    await settle(hass)
    assert state(hass, EXTENSION).state == "Dashboard: Wall"
    await act(hass, "verpixeld.show_dashboard", LIGHT, dashboard="wall ", view="Energy", duration="00:10:00")
    config = {"Dashboard": "dashboard-wall", "View": "Energy"}
    assert host.told(SHOW) == board | {"config": config, "seconds": 600}
    await act(hass, "verpixeld.show_dashboard", LIGHT, dashboard="Wall", interval=0)
    assert host.told(SHOW)["config"] == {"Dashboard": "dashboard-wall", "SecondsPerPage": 0}
    await act(hass, "verpixeld.show_dashboard", LIGHT, dashboard="dashboard-new")
    assert host.told(SHOW)["config"] == {"Dashboard": "dashboard-new"}


async def test_views_of_a_dashboard(hass: HomeAssistant, entry: MockConfigEntry, host: FakeHost) -> None:
    """Each one can be picked if there are several."""
    host.dashboards[0]["views"] = [{"title": "Only", "view": "only"}]
    host.dashboards[1]["views"] = [{"title": "Energy", "view": "power"}, {"title": "Garden", "view": "2"}]
    await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    names = [x for x in state(hass, EXTENSION).attributes["options"] if x.startswith("Dashboard")]
    wall = "Dashboard: Wall"
    assert names == ["Dashboard: Overview", wall, f"{wall} - Energy", f"{wall} - Garden"]
    await act(hass, "select.select_option", EXTENSION, option=f"{wall} - Energy")
    assert host.told(SHOW)["config"] == {"Dashboard": "dashboard-wall", "View": "power"}


@pytest.mark.usefixtures("running")
async def test_show_entities(hass: HomeAssistant, host: FakeHost) -> None:
    """The host arranges them."""
    entities = ["sensor.outside", "sensor.power"]
    await act(hass, "verpixeld.show_entities", LIGHT, entities=entities, title="House", duration=30)
    config = {"Entities": "sensor.outside, sensor.power", "Title": "House", "ShowGraphs": True}
    assert host.told(SHOW) == {"extension": "HA Dashboard", "title": "House", "config": config, "seconds": 30}


async def test_dashboards_need_a_newer_host(hass: HomeAssistant, entry: MockConfigEntry, host: FakeHost) -> None:
    """The rest goes on with the one from before."""
    host.api = 2
    await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert "Dashboard: Wall" not in state(hass, EXTENSION).attributes["options"]
    with pytest.raises(HomeAssistantError):
        await act(hass, "verpixeld.show_dashboard", LIGHT, dashboard="Wall")


@pytest.mark.usefixtures("running")
async def test_show_camera(hass: HomeAssistant, host: FakeHost) -> None:
    """Its own stream first, then the pictures of Home Assistant."""
    hass.config.internal_url = "http://ha.test:8123"
    camera = "camera.front_door"
    hass.states.async_set(camera, "idle", {"friendly_name": "Front door"})
    source = "custom_components.verpixeld.sources.async_get_stream_source"
    with patch(source, return_value="rtsp://cam.test/1"):
        await act(hass, "verpixeld.show_camera", LIGHT, camera=camera, duration="00:00:30")
    assert host.told(SHOW) == {"cameras": ["rtsp://cam.test/1"], "title": "Front door", "seconds": 30}
    picture = f"/api/camera_proxy/{camera}?token=x"
    hass.states.async_set(camera, "idle", {"entity_picture": picture})
    with patch(source, return_value=None):
        await act(hass, "verpixeld.show_camera", LIGHT, camera=camera, title="Door")
        stream = f"http://ha.test:8123/api/camera_proxy_stream/{camera}?token=x"
        assert host.told(SHOW) == {"cameras": [stream], "title": "Door"}
        own = patch("custom_components.verpixeld.sources.get_url", side_effect=NoURLAvailableError)
        with own, pytest.raises(HomeAssistantError):
            await act(hass, "verpixeld.show_camera", LIGHT, camera=camera)


@pytest.mark.usefixtures("running")
async def test_show_image(hass: HomeAssistant, host: FakeHost) -> None:
    """An address, or something from the media browser."""
    await act(hass, "verpixeld.show_image", LIGHT, image="https://files.test/a.jpg")
    assert host.told(SHOW) == {"image": "https://files.test/a.jpg"}
    media = {"media_content_id": "media-source://image/a", "media_content_type": "image/png", "metadata": {}}
    found = PlayMedia("https://files.test/b.png", "image/png")
    with patch("homeassistant.components.media_source.async_resolve_media", return_value=found):
        await act(hass, "verpixeld.show_image", LIGHT, image=media, title="B", duration=60)
    assert host.told(SHOW) == {"image": "https://files.test/b.png", "title": "B", "seconds": 60}


@pytest.mark.usefixtures("running")
async def test_call_method(hass: HomeAssistant, host: FakeHost) -> None:
    """The extension on top, or one of the layout."""
    main, top = (f"/api/canvas/{canvas}/extension/actions" for canvas in ("Main", "Show"))
    await act(hass, "verpixeld.call_method", LIGHT, method="Next")
    assert host.told(f"{main}/Next") == {"arguments": []}
    with pytest.raises(ServiceValidationError):
        await act(hass, "verpixeld.call_method", LIGHT, method="Next", extension="Fireplace")
    await act(hass, "verpixeld.show_extension", LIGHT, extension="Fireplace")
    host.tell()
    await settle(hass)
    await act(hass, "verpixeld.call_method", LIGHT, method="Poke", arguments=[1, "a"])
    assert host.told(f"{top}/Poke") == {"arguments": [1, "a"]}
    await act(hass, "verpixeld.call_method", LIGHT, method="Next", extension="analog clock")
    assert host.paths()[-1] == f"{main}/Next"


async def test_call_method_needs_a_newer_host(hass: HomeAssistant, entry: MockConfigEntry, host: FakeHost) -> None:
    """The address came with version 4."""
    host.api = 3
    await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    with pytest.raises(HomeAssistantError):
        await act(hass, "verpixeld.call_method", LIGHT, method="Next")


@pytest.mark.usefixtures("running")
async def test_set_alarm(hass: HomeAssistant, host: FakeHost) -> None:
    """Changes one by its name, or adds one."""
    await act(hass, "verpixeld.set_alarm", LIGHT, time="06:30", name="work", fade="00:10:00")
    assert host.told("/api/alarms") == host.alarms[0] | {"label": "work", "minute": 30, "fadeMinutes": 10}
    new = {"days": ["mon", "sun"], "station": "jazz", "volume": 50, "enabled": False}
    await act(hass, "verpixeld.set_alarm", LIGHT, time="08:00:00", **new)
    assert host.told("/api/alarms") == {
        "label": "Home Assistant",
        "enabled": False,
        "hour": 8,
        "minute": 0,
        "days": 65,
        "stationId": "s1",
        "volume": 50,
    }
    with pytest.raises(ServiceValidationError):
        await act(hass, "verpixeld.set_alarm", LIGHT, time="08:00:00", station="Nothing")


@pytest.mark.usefixtures("running")
async def test_show_message(hass: HomeAssistant, host: FakeHost) -> None:
    """A toast in the color of its severity."""
    await act(hass, "verpixeld.show_message", LIGHT, message="Done", severity="success")
    expected = {"message": "Done", "title": "Home Assistant", "severity": "success"}
    assert host.told("/api/homeassistant/toast") == expected
    await act(hass, "verpixeld.show_message", LIGHT, message="Done", severity="success", duration="00:02:00")
    assert host.told("/api/homeassistant/toast") == expected | {"seconds": 120}


async def test_actions_without_host(hass: HomeAssistant, entry: MockConfigEntry, host: FakeHost) -> None:
    """Automations can be checked while the host is away."""
    host.down = True
    await hass.config_entries.async_setup(entry.entry_id)
    assert hass.services.has_service(DOMAIN, "show_extension")
