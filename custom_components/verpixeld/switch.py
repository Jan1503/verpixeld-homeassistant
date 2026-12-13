"""Night mode of a wall."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import part
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls

PARALLEL_UPDATES = 1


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
        return self.wall.light.night_mode

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Follow the schedule."""
        await self._change(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Ignore the schedule."""
        await self._change(False)

    async def _change(self, on: bool) -> None:
        await self.tell_host(f"/api/walls/{part(self.wall_id)}/light", {"nightMode": on})
