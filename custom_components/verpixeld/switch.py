"""Switches of a wall."""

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
    """Switches of every wall."""

    def make(c: VerpixeldCoordinator, wall: str) -> list[WallSwitch]:
        night = NightModeSwitch(c, wall)
        return [night, AlarmSwitch(c, wall), SpectrumSwitch(c, wall)] if c.can(2) else [night]

    add_walls(entry, async_add_entities, make)


class WallSwitch(WallEntity, SwitchEntity):
    """On and off are the same with another word."""

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on."""
        await self._change(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self._change(False)

    async def _change(self, on: bool) -> None:
        raise NotImplementedError


class NightModeSwitch(WallSwitch):
    """The schedule that dims the wall at night. Its times are set at the host."""

    _attr_translation_key = "night_mode"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "night_mode")

    @property
    def is_on(self) -> bool:
        """The schedule is active, not necessarily night."""
        return self.wall.light.night_mode

    async def _change(self, on: bool) -> None:
        await self.tell_host(f"/api/walls/{part(self.wall_id)}/light", {"nightMode": on})


class AlarmSwitch(WallSwitch):
    """All alarms of the wall. Switched on again, those ring that were on before."""

    _attr_translation_key = "alarm"

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "alarm")

    @property
    def is_on(self) -> bool:
        """At least one is on."""
        return self.wall.alarm.on

    async def _change(self, on: bool) -> None:
        await self.tell(f"/api/alarms/enabled?on={str(on).lower()}")


class SpectrumSwitch(WallSwitch):
    """The levels of the music on the wall."""

    _attr_translation_key = "spectrum"

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "spectrum")

    @property
    def available(self) -> bool:
        """Only with an audio panel that sends them."""
        return super().available and self.wall.spectrum.available

    @property
    def is_on(self) -> bool:
        """They are on the wall."""
        return self.wall.spectrum.on

    async def _change(self, on: bool) -> None:
        await self.tell(f"/api/spectrum?on={str(on).lower()}")
