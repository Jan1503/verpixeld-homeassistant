"""The actions."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.verpixeld.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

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
