"""Buttons of a wall."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import part
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Two buttons per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [RememberSongButton(c, wall), RestartButton(c, wall)])


class RememberSongButton(WallEntity, ButtonEntity):
    """Puts the song that plays on the list of remembered songs."""

    _attr_translation_key = "remember_song"

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "remember_song")

    async def async_press(self) -> None:
        """Fails with the host's words when nothing with a title plays."""
        await self.coordinator.command("/api/songs/save", self.wall_id)


class RestartButton(WallEntity, ButtonEntity):
    """Restarts the process of this wall, not the host."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "restart")

    @property
    def available(self) -> bool:
        """Also when the wall does not answer: that is what it is for."""
        return self.coordinator.last_update_success and self.wall_id in self.coordinator.data

    async def async_press(self) -> None:
        """Takes a few seconds, the wall is dark meanwhile."""
        await self.coordinator.command(f"/api/walls/{part(self.wall_id)}/restart")
