"""The actions."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.verpixeld.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .common import EXTENSION, LIGHT, act, later, state
from .host import FakeHost

ASSIGN = "/api/layout/assign"
REMOVE = "/api/canvas/Home%20Assistant/remove"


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


@pytest.mark.usefixtures("running")
async def test_show_message(hass: HomeAssistant, host: FakeHost) -> None:
    """A toast in the color of its severity."""
    await act(hass, "verpixeld.show_message", LIGHT, message="Done", severity="success")
    expected = {"message": "Done", "title": "Home Assistant", "severity": "success"}
    assert host.told("/api/homeassistant/toast") == expected


async def test_actions_without_host(hass: HomeAssistant, entry: MockConfigEntry, host: FakeHost) -> None:
    """Automations can be checked while the host is away."""
    host.down = True
    await hass.config_entries.async_setup(entry.entry_id)
    assert hass.services.has_service(DOMAIN, "show_extension")
