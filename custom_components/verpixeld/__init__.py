"""LED walls driven by a verpixeld host."""

from __future__ import annotations

from homeassistant.config_entries import SIGNAL_CONFIG_ENTRY_CHANGED, ConfigEntry, ConfigEntryChange
from homeassistant.const import CONF_URL, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.typing import ConfigType

from .api import VerpixeldClient
from .cards import async_setup_cards
from .const import DOMAIN
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator, old_host_issue
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.EVENT,
    Platform.LIGHT,
    Platform.MEDIA_PLAYER,
    Platform.NOTIFY,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Actions and the cards of the walls are there before any host is."""
    async_setup_services(hass)
    await async_setup_cards(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VerpixeldConfigEntry) -> bool:
    """Connect to a host."""
    session = async_get_clientsession(hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, False))
    coordinator = VerpixeldCoordinator(hass, entry, VerpixeldClient(session, entry.data[CONF_URL]))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.old_shows.close)

    @callback
    def changed(change: ConfigEntryChange, what: ConfigEntry) -> None:
        # Presets came, went or have another name. An update listener would not go with reloading flows.
        if change is ConfigEntryChange.UPDATED and what is entry:
            coordinator.async_update_listeners()

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, changed))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VerpixeldConfigEntry) -> bool:
    """Disconnect from a host."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: VerpixeldConfigEntry) -> None:
    """Nothing to repair any more."""
    ir.async_delete_issue(hass, DOMAIN, old_host_issue(entry))
