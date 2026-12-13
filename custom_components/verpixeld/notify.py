"""Messages on a wall."""

from __future__ import annotations

from homeassistant.components.notify import NotifyEntity, NotifyEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One target per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [WallNotify(c, wall)])


class WallNotify(WallEntity, NotifyEntity):
    """Shows a message as a toast at the bottom of the wall."""

    _attr_translation_key = "message"
    _attr_supported_features = NotifyEntityFeature.TITLE

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "message")

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        """Queue a toast."""
        body = {"message": message, "title": title or "Home Assistant"}
        await self.coordinator.command("/api/homeassistant/toast", self.wall_id, body)
