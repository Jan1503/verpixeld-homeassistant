"""Something over the whole wall for a while. The layout below goes on and is back when it ends."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from .api import PLAY_TIMEOUT, VerpixeldClient
from .models import Json
from .old_host import OldShows
from .presets import Preset


class Shows:
    """Tells the host what to show. It ends it by itself, also while Home Assistant is away."""

    def __init__(self, client: VerpixeldClient, old: OldShows) -> None:
        self._client = client
        self._old = old

    async def extension(
        self, wall: str, preset: Preset, options: Json | None = None, duration: timedelta | None = None
    ) -> None:
        """An extension or a preset; options count more than those of the preset."""
        config = preset.options | (options or {})
        if not self._client.host.api:
            await self._old.show(wall, preset.extension, config, duration)
            return
        title = preset.name if preset.id else None
        await self._show(wall, duration, extension=preset.extension, config=config, title=title)

    async def camera(self, wall: str, addresses: list[str], title: str | None, duration: timedelta | None) -> None:
        """A camera, whose addresses are tried in turn."""
        await self._show(wall, duration, cameras=addresses, title=title)

    async def image(self, wall: str, address: str, title: str | None, duration: timedelta | None) -> None:
        """A picture."""
        await self._show(wall, duration, image=address, title=title)

    async def hide(self, wall: str) -> None:
        """Back to the layout."""
        if not self._client.host.api:
            await self._old.hide(wall)
            return
        await self._client.delete("/api/show", wall)

    async def _show(self, wall: str, duration: timedelta | None, **what: Any) -> None:
        body: Json = {key: value for key, value in what.items() if value}
        if duration:
            body["seconds"] = duration.total_seconds()
        # The host tries a camera before it answers.
        await self._client.post("/api/show", wall, body, timeout=PLAY_TIMEOUT)
