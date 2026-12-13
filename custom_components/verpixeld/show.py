"""An extension over the whole wall, on a canvas of its own above the layout."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from .api import VerpixeldClient, VerpixeldError, part
from .const import LOGGER
from .models import SHOW_CANVAS, Json, Wall

# Above the media player and the layout, below the toasts (340).
Z_ORDER = 335


class Shows:
    """Puts extensions over walls and takes them away again."""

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
        if SHOW_CANVAS not in (stack := await self._stack(wall)):
            info = self._find(wall)
            canvas: Json = {"name": SHOW_CANVAS, "x": 0, "y": 0, "width": info.width, "height": info.height}
            canvas["zOrder"] = max(Z_ORDER, max(stack.values(), default=0) + 1)
            await self._client.post("/api/canvas/create", wall, canvas)
        body: Json = {"canvasName": SHOW_CANVAS, "extensionName": extension}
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
        if SHOW_CANVAS in await self._stack(wall):
            await self._client.post(f"/api/canvas/{part(SHOW_CANVAS)}/remove", wall)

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
