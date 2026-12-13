"""Whether it is night for a wall."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [NightSensor(c, wall)] if c.can(1) else [])


class NightSensor(WallEntity, BinarySensorEntity):
    """The schedule for the night dims the wall right now."""

    _attr_translation_key = "night"

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "night")

    @property
    def is_on(self) -> bool:
        """Off also while the schedule is."""
        return bool(self.wall.light.night_active)
