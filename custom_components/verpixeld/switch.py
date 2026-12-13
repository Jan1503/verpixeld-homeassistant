"""Night mode of a wall."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One switch per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [NightModeSwitch(c, wall)])


class NightModeSwitch(WallEntity, SwitchEntity):
    """The schedule that dims the wall at night. Its times are set at the host."""

    _attr_translation_key = "night_mode"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "night_mode")

    @property
    def is_on(self) -> bool:
        """The schedule is active, not necessarily night."""
        return bool(self.wall.light.get("nightMode"))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Follow the schedule."""
        await self.coordinator.async_light(self.wall_id, nightMode=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ignore the schedule."""
        await self.coordinator.async_light(self.wall_id, nightMode=False)
