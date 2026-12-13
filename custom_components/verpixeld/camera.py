"""What is on the wall right now."""

from __future__ import annotations

from aiohttp import web

from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_aiohttp_proxy_web
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One picture per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [WallCamera(c, wall)])


class WallCamera(WallEntity, Camera):
    """Live picture of a wall."""

    _attr_translation_key = "live"

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        WallEntity.__init__(self, coordinator, wall_id, "live")
        Camera.__init__(self)

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """One picture."""
        picture = await self.coordinator.client.picture("/api/preview/frame", self.wall_id)
        return picture[0] if picture else None

    async def handle_async_mjpeg_stream(self, request: web.Request) -> web.StreamResponse | None:
        """The host's own stream, passed on."""
        return await async_aiohttp_proxy_web(self.hass, request, self.coordinator.client.preview_stream(self.wall_id))
