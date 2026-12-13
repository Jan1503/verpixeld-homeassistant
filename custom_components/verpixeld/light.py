"""A wall as a lamp, and the actions that belong to a wall."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import voluptuous as vol

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls

SEVERITIES = ["info", "success", "warning", "error"]


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One lamp per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [WallLight(c, wall)])

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        "show_extension",
        {
            vol.Required("extension"): cv.string,
            vol.Optional("duration"): cv.positive_time_period,
            vol.Optional("options"): dict,
        },
        "async_show_extension",
    )
    platform.async_register_entity_service("hide_extension", None, "async_hide_extension")
    platform.async_register_entity_service(
        "show_message",
        {
            vol.Required("message"): cv.string,
            vol.Optional("title"): cv.string,
            vol.Optional("severity", default="info"): vol.In(SEVERITIES),
        },
        "async_show_message",
    )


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
        return bool(self.wall.light.get("on"))

    @property
    def brightness(self) -> int:
        """1 to 100 at the host, 1 to 255 here."""
        return max(1, round(self.wall.light.get("brightness", 100) * 255 / 100))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on, with the last brightness unless one is given."""
        change: dict[str, Any] = {"on": True}
        if (level := kwargs.get(ATTR_BRIGHTNESS)) is not None:
            change["brightness"] = max(1, round(level * 100 / 255))
        await self.coordinator.async_light(self.wall_id, **change)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self.coordinator.async_light(self.wall_id, on=False)

    async def async_show_extension(
        self, extension: str, duration: timedelta | None = None, options: dict[str, Any] | None = None
    ) -> None:
        """Action: an extension over the layout, for a while or until further notice."""
        await self.coordinator.async_show(self.wall_id, extension, options, duration)

    async def async_hide_extension(self) -> None:
        """Action: back to the layout."""
        await self.coordinator.async_hide(self.wall_id)

    async def async_show_message(self, message: str, title: str | None = None, severity: str = "info") -> None:
        """Action: a toast on the wall."""
        body = {"message": message, "title": title or "Home Assistant", "severity": severity}
        await self.coordinator.command("/api/homeassistant/toast", self.wall_id, body)
