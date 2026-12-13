"""Something over the whole wall for a while. The layout below goes on and is back when it ends."""

from __future__ import annotations

from datetime import timedelta

from .api import VerpixeldClient
from .models import Json
from .old_host import OldShows


class Shows:
    """Tells the host what to show. It ends it by itself, also while Home Assistant is away."""

    def __init__(self, client: VerpixeldClient, old: OldShows) -> None:
        self._client = client
        self._old = old

    async def extension(
        self, wall: str, name: str, options: Json | None = None, duration: timedelta | None = None
    ) -> None:
        """An extension with its parameters."""
        if not self._client.host.api:
            await self._old.show(wall, name, options, duration)
            return
        await self._show(wall, duration, extension=name, config=options)

    async def hide(self, wall: str) -> None:
        """Back to the layout."""
        if not self._client.host.api:
            await self._old.hide(wall)
            return
        await self._client.delete("/api/show", wall)

    async def _show(self, wall: str, duration: timedelta | None, **what: object) -> None:
        body: Json = {key: value for key, value in what.items() if value}
        if duration:
            body["seconds"] = duration.total_seconds()
        await self._client.post("/api/show", wall, body)
