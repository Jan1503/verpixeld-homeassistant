"""Reads the state of all walls of one host."""

from __future__ import annotations

from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import VerpixeldClient, VerpixeldError
from .const import DOMAIN, EXTENSIONS_INTERVAL, LIBRARY_INTERVAL, LOGGER, STATE_INTERVAL
from .models import Choice, Library, Wall
from .show import Shows

type VerpixeldConfigEntry = ConfigEntry[VerpixeldCoordinator]


def device_key(entry: VerpixeldConfigEntry, wall_id: str) -> str:
    """Identifies the device of a wall."""
    return f"{entry.entry_id}_{wall_id}"


class VerpixeldCoordinator(DataUpdateCoordinator[dict[str, Wall]]):
    """State of one host; every wall is a device."""

    config_entry: VerpixeldConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VerpixeldConfigEntry, client: VerpixeldClient) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=STATE_INTERVAL,
            always_update=False,
            # After a command: soon, but only once while a slider moves.
            request_refresh_debouncer=Debouncer(hass, LOGGER, cooldown=0.4, immediate=False),
        )
        self.client = client
        self.shows = Shows(hass, client, lambda wall: self.data[wall], self.async_request_refresh)
        self.stations: tuple[Choice, ...] = ()
        self.extensions: tuple[str, ...] = ()
        self._libraries: dict[str, Library] = {}
        self._library_at: datetime | None = None
        self._extensions_at: datetime | None = None

    def library(self, wall: str) -> Library:
        """Layouts and favorites of a wall."""
        return self._libraries.get(wall) or Library()

    def find_extension(self, name: str) -> str:
        """The name of an extension as the host writes it."""
        for known in self.extensions:
            if known.casefold() == name.strip().casefold():
                return known
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_extension",
            translation_placeholders={"name": name, "known": ", ".join(self.extensions)},
        )

    async def _async_update_data(self) -> dict[str, Wall]:
        try:
            walls = await self.client.walls()
        except VerpixeldError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="no_answer",
                translation_placeholders={"url": self.client.url, "reason": str(err)},
            ) from err
        await self._read_library([wall.id for wall in walls.values() if wall.online])
        self._remove_gone(walls)
        return walls

    async def _read_library(self, walls: list[str]) -> None:
        """Names for the lists. An old list is better than none, so failures only wait for the next round."""
        if not walls:
            return
        now = dt_util.utcnow()
        if self._library_at and now - self._library_at < LIBRARY_INTERVAL and all(w in self._libraries for w in walls):
            return
        try:
            for wall in walls:
                self._libraries[wall] = await self.client.library(wall)
            self.stations = await self.client.stations()
            if not self._extensions_at or now - self._extensions_at >= EXTENSIONS_INTERVAL:
                self.extensions = await self.client.extensions(walls[0])
                self._extensions_at = now
            self._library_at = now
        except (VerpixeldError, KeyError, TypeError, AttributeError) as err:
            LOGGER.debug("Lists: %s", err)

    def _remove_gone(self, walls: dict[str, Wall]) -> None:
        """Devices of walls that were removed at the host."""
        registry = dr.async_get(self.hass)
        keep = {(DOMAIN, device_key(self.config_entry, wall)) for wall in walls}
        for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
            if not device.identifiers & keep:
                registry.async_update_device(device.id, remove_config_entry_id=self.config_entry.entry_id)
