"""LED walls driven by a verpixeld host."""

from __future__ import annotations

from homeassistant.const import CONF_URL, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import VerpixeldClient
from .const import DOMAIN
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator

PLATFORMS = [
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.LIGHT,
    Platform.MEDIA_PLAYER,
    Platform.NOTIFY,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: VerpixeldConfigEntry) -> bool:
    """Connect to a host."""
    session = async_get_clientsession(hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False))
    coordinator = VerpixeldCoordinator(hass, entry, VerpixeldClient(session, entry.data[CONF_URL]))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.forget_ends)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VerpixeldConfigEntry) -> bool:
    """Disconnect from a host."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(hass: HomeAssistant, entry: VerpixeldConfigEntry, device: DeviceEntry) -> bool:
    """A device may be deleted once its wall is gone."""
    walls = {f"{entry.entry_id}_{wall}" for wall in entry.runtime_data.data}
    return not any(domain == DOMAIN and key in walls for domain, key in device.identifiers)
