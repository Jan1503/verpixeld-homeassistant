"""Sleep timer of a wall."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One timer per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [SleepTimer(c, wall)])


class SleepTimer(WallEntity, NumberEntity):
    """Minutes until the music stops, 0 for never."""

    _attr_translation_key = "sleep_timer"
    _attr_native_min_value = 0
    _attr_native_max_value = 240
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "sleep_timer")

    @property
    def native_value(self) -> float:
        """Minutes left."""
        return self.wall.radio.get("sleepMinutes", 0)

    async def async_set_native_value(self, value: float) -> None:
        """Start or stop it."""
        await self.coordinator.command(f"/api/sleep?minutes={int(value)}", self.wall_id)
