"""A wall as a lamp, and the actions that belong to a wall."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import part
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls
from .models import Json

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One lamp per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [WallLight(c, wall)])


class WallLight(WallEntity, LightEntity):
    """The wall itself."""

    _attr_name = None
    _attr_translation_key = "wall"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "light")

    @property
    def is_on(self) -> bool:
        """Dark means off; the host keeps running either way."""
        return self.wall.light.on

    @property
    def brightness(self) -> int:
        """1 to 100 at the host, 1 to 255 here."""
        return max(1, round(self.wall.light.brightness * 255 / 100))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on, with the last brightness unless one is given."""
        change: Json = {"on": True}
        if (level := kwargs.get(ATTR_BRIGHTNESS)) is not None:
            change["brightness"] = max(1, round(level * 100 / 255))
        await self._change(change)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self._change({"on": False})

    async def _change(self, change: Json) -> None:
        await self.tell_host(f"/api/walls/{part(self.wall_id)}/light", change)

    # Actions, see services.py

    async def async_show_extension(
        self, extension: str, duration: timedelta | None = None, options: Json | None = None
    ) -> None:
        """An extension over the layout, for a while or until further notice."""
        name = self.coordinator.find_extension(extension)
        async with self.telling():
            await self.coordinator.shows.extension(self.wall_id, name, options, duration)

    async def async_hide_extension(self) -> None:
        """Back to the layout."""
        async with self.telling():
            await self.coordinator.shows.hide(self.wall_id)

    async def async_show_message(self, message: str, title: str | None = None, severity: str = "info") -> None:
        """A toast on the wall."""
        body = {"message": message, "title": title or "Home Assistant", "severity": severity}
        await self.tell("/api/homeassistant/toast", body)
