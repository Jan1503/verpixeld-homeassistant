"""What hosts from before December 2026 (API level 0) need: more questions, and the end of a show kept here."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timedelta

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .api import VerpixeldClient, VerpixeldError, part
from .const import LOGGER
from .models import OLD_SHOW_CANVAS, Json, Media, Show, Wall

# Above the media player and the layout, below the toasts (340).
Z_ORDER = 335


async def read_wall(client: VerpixeldClient, wall: Wall) -> Wall:
    """The wall with what is on it."""
    media, radio, layout, content = await asyncio.gather(
        client.get("/api/media/status?lite=true", wall.id),
        client.get("/api/radio/now", wall.id),
        client.get("/api/layout/current", wall.id),
        client.get("/api/layout/content", wall.id),
    )
    contents = {c["canvasName"]: c["extensionName"] for c in content.get("contents", [])}
    shown = contents.pop(OLD_SHOW_CANVAS, None)
    return replace(
        wall,
        online=True,
        media=Media.parse_old(media, radio, dt_util.utcnow()),
        layout=layout.get("scene"),
        contents=contents,
        show=Show(name=shown) if shown else None,
        sleep_minutes=int(radio.get("sleepMinutes") or 0),
    )


class OldShows:
    """Puts extensions over walls, on a canvas of their own, and takes them away again."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: VerpixeldClient,
        find: Callable[[str], Wall],
        changed: Callable[[], Awaitable[None]],
    ) -> None:
        self._hass = hass
        self._client = client
        self._find = find
        self._changed = changed
        self._ends: dict[str, CALLBACK_TYPE] = {}

    async def show(
        self, wall: str, extension: str, options: Json | None = None, duration: timedelta | None = None
    ) -> None:
        """The layout below goes on and is back when the extension ends."""
        self._forget_end(wall)
        if OLD_SHOW_CANVAS not in (stack := await self._stack(wall)):
            info = self._find(wall)
            canvas: Json = {"name": OLD_SHOW_CANVAS, "x": 0, "y": 0, "width": info.width, "height": info.height}
            canvas["zOrder"] = max(Z_ORDER, max(stack.values(), default=0) + 1)
            await self._client.post("/api/canvas/create", wall, canvas)
        body: Json = {"canvasName": OLD_SHOW_CANVAS, "extensionName": extension}
        if options:
            body["config"] = options
        try:
            await self._client.post("/api/layout/assign", wall, body)
        except VerpixeldError:
            # An empty canvas would cover the layout with black.
            await self.hide(wall)
            raise
        if duration:

            async def end(_now: datetime) -> None:
                self._ends.pop(wall, None)
                try:
                    await self.hide(wall)
                except VerpixeldError as err:
                    LOGGER.warning("%s: the extension could not be ended: %s", wall, err)
                await self._changed()

            self._ends[wall] = async_call_later(self._hass, duration, end)

    async def hide(self, wall: str) -> None:
        """Back to the layout."""
        self._forget_end(wall)
        if OLD_SHOW_CANVAS in await self._stack(wall):
            await self._client.post(f"/api/canvas/{part(OLD_SHOW_CANVAS)}/remove", wall)

    async def _stack(self, wall: str) -> dict[str, int]:
        """Canvases and how high they lie, without those of the host itself."""
        stack = await self._client.get("/api/canvas/stack", wall)
        return {c["name"]: c["zOrder"] for c in stack if not c.get("isSystem")}

    def _forget_end(self, wall: str) -> None:
        if cancel := self._ends.pop(wall, None):
            cancel()

    @callback
    def close(self) -> None:
        """The entry is unloaded; nothing may fire any more."""
        for wall in list(self._ends):
            self._forget_end(wall)
