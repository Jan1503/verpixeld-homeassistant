"""The alarm clock of a wall rings."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls

PARALLEL_UPDATES = 0

RINGING = "ringing"


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [AlarmEvent(c, wall)] if c.can(2) else [])


class AlarmEvent(WallEntity, EventEntity):
    """For automations that go with the alarm: light, coffee."""

    _attr_translation_key = "alarm"
    _attr_event_types = [RINGING]

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "alarm_event")
        # What rang before is old news.
        self._known = self.wall.alarm.rang_at

    @callback
    def _handle_coordinator_update(self) -> None:
        alarm = self.wall.alarm
        if alarm.rang_at and alarm.rang_at != self._known:
            self._trigger_event(RINGING, {"alarm": alarm.rang})
        self._known = alarm.rang_at or self._known
        super()._handle_coordinator_update()
