"""Reads the state of all walls of one host."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import VerpixeldClient, VerpixeldError, part
from .const import (
    DOMAIN,
    EXTENSIONS_INTERVAL,
    LIBRARY_INTERVAL,
    LOGGER,
    OPTION_OFF,
    SHOW_CANVAS,
    SHOW_Z_ORDER,
    STATE_INTERVAL,
)

type VerpixeldConfigEntry = ConfigEntry[VerpixeldCoordinator]


@dataclass
class Wall:
    """One wall as last seen."""

    id: str
    name: str
    info: dict[str, Any]
    online: bool = False
    media: dict[str, Any] = field(default_factory=dict)
    radio: dict[str, Any] = field(default_factory=dict)
    layout: str | None = None
    contents: dict[str, str] = field(default_factory=dict)
    read_at: datetime | None = None

    @property
    def light(self) -> dict[str, Any]:
        """Switch, brightness and night mode."""
        return self.info.get("light") or {}

    @property
    def shown(self) -> str | None:
        """Extension Home Assistant put on top of the layout."""
        return self.contents.get(SHOW_CANVAS)


@dataclass
class Library:
    """What can be chosen on a wall. Changes rarely."""

    layouts: list[str] = field(default_factory=list)
    favorites: list[dict[str, Any]] = field(default_factory=list)


class VerpixeldCoordinator(DataUpdateCoordinator[dict[str, Wall]]):
    """State of one host; every wall is a device."""

    config_entry: VerpixeldConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VerpixeldConfigEntry, client: VerpixeldClient) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=STATE_INTERVAL,
            # After a command: soon, but only once while a slider moves.
            request_refresh_debouncer=Debouncer(hass, LOGGER, cooldown=0.4, immediate=False),
        )
        self.client = client
        self.libraries: dict[str, Library] = {}
        self.stations: list[dict[str, Any]] = []
        self.extensions: list[str] = []
        self._library_at: datetime | None = None
        self._extensions_at: datetime | None = None
        self._ends: dict[str, CALLBACK_TYPE] = {}

    async def _async_update_data(self) -> dict[str, Wall]:
        try:
            infos = (await self.client.get("/api/walls"))["walls"]
        except (VerpixeldError, KeyError, TypeError) as err:
            raise UpdateFailed(f"No answer from {self.client.url}: {err}") from err
        walls = {w.id: w for w in await asyncio.gather(*(self._read(info) for info in infos))}
        await self._read_library([w.id for w in walls.values() if w.online])
        return walls

    async def _read(self, info: dict[str, Any]) -> Wall:
        wall = Wall(info["id"], info["name"], info)
        # A wall that is starting has no status yet.
        if info.get("state") != "running" or not info.get("light"):
            return wall
        try:
            media, radio, layout, content = await asyncio.gather(
                self.client.get("/api/media/status?lite=true", wall.id),
                self.client.get("/api/radio/now", wall.id),
                self.client.get("/api/layout/current", wall.id),
                self.client.get("/api/layout/content", wall.id),
            )
        except VerpixeldError as err:
            LOGGER.debug("%s: %s", wall.name, err)
            return wall
        wall.media, wall.radio, wall.layout = media, radio, layout.get("scene")
        wall.contents = {c["canvasName"]: c["extensionName"] for c in content.get("contents", [])}
        wall.read_at = dt_util.utcnow()
        wall.online = True
        return wall

    async def _read_library(self, walls: list[str]) -> None:
        """Names for the lists. An old list is better than none, so failures only wait for the next round."""
        if not walls:
            return
        now = dt_util.utcnow()
        if self._library_at and now - self._library_at < LIBRARY_INTERVAL and all(w in self.libraries for w in walls):
            return
        try:
            for wall in walls:
                layouts, favorites = await asyncio.gather(
                    self.client.get("/api/layout/saved", wall),
                    self.client.get("/api/favorites", wall),
                )
                self.libraries[wall] = Library(
                    sorted({x["name"] for x in layouts if x.get("name")}, key=str.casefold),
                    favorites.get("favorites", []),
                )
            # Stations and extensions are the same on all walls.
            self.stations = (await self.client.get("/api/radio/stations")).get("stations", [])
            if not self._extensions_at or now - self._extensions_at >= EXTENSIONS_INTERVAL:
                found = await self.client.get("/api/extensions/available", walls[0])
                self.extensions = sorted({x["displayName"] for x in found}, key=str.casefold)
                self._extensions_at = now
            self._library_at = now
        except (VerpixeldError, KeyError, TypeError, AttributeError) as err:
            LOGGER.debug("Lists: %s", err)

    def library(self, wall: str) -> Library:
        """Layouts and favorites of a wall."""
        return self.libraries.get(wall) or Library()

    async def command(self, path: str, wall: str | None = None, body: dict[str, Any] | None = None, **options: Any) -> Any:
        """Change something, and show the result at once."""
        try:
            return await self.client.post(path, wall, body, **options)
        except VerpixeldError as err:
            raise HomeAssistantError(f"verpixeld: {err}") from err
        finally:
            await self.async_request_refresh()

    async def async_light(self, wall: str, **change: Any) -> None:
        """Switch or dim one wall."""
        await self.command(f"/api/walls/{part(wall)}/light", body=change)

    async def async_show(
        self,
        wall: str,
        extension: str,
        options: dict[str, Any] | None = None,
        duration: timedelta | None = None,
    ) -> None:
        """Put an extension over the whole wall. The layout below goes on and is back when it ends."""
        name = next((x for x in self.extensions if x.casefold() == extension.strip().casefold()), None)
        if name is None:
            raise ServiceValidationError(f"There is no extension '{extension}'. Known: {', '.join(self.extensions)}")
        self._forget_end(wall)
        info = self.data[wall].info
        try:
            stack = await self.client.get("/api/canvas/stack", wall)
            if all(c["name"] != SHOW_CANVAS for c in stack):
                top = max((c["zOrder"] for c in stack if not c.get("isSystem")), default=0)
                await self.client.post(
                    "/api/canvas/create",
                    wall,
                    {
                        "name": SHOW_CANVAS,
                        "x": 0,
                        "y": 0,
                        "width": info["width"],
                        "height": info["height"],
                        "zOrder": max(SHOW_Z_ORDER, top + 1),
                    },
                )
        except VerpixeldError as err:
            raise HomeAssistantError(f"verpixeld: {err}") from err
        body: dict[str, Any] = {"canvasName": SHOW_CANVAS, "extensionName": name}
        if options:
            body["config"] = options
        try:
            await self.command("/api/layout/assign", wall, body)
        except HomeAssistantError:
            # An empty canvas would cover the layout with black.
            await self.async_hide(wall)
            raise
        if duration:

            async def end(_now: datetime) -> None:
                self._ends.pop(wall, None)
                await self.async_hide(wall)

            self._ends[wall] = async_call_later(self.hass, duration, end)

    async def async_hide(self, wall: str) -> None:
        """Take away what async_show put there."""
        self._forget_end(wall)
        try:
            stack = await self.client.get("/api/canvas/stack", wall)
        except VerpixeldError as err:
            raise HomeAssistantError(f"verpixeld: {err}") from err
        if any(c["name"] == SHOW_CANVAS for c in stack):
            await self.command(f"/api/canvas/{part(SHOW_CANVAS)}/remove", wall)

    async def async_select(self, wall: str, option: str) -> None:
        """The same from a list, where the first entry ends it."""
        if option == OPTION_OFF:
            await self.async_hide(wall)
        else:
            await self.async_show(wall, option)

    def _forget_end(self, wall: str) -> None:
        if cancel := self._ends.pop(wall, None):
            cancel()

    @callback
    def forget_ends(self) -> None:
        """The entry is unloaded; nothing may fire any more."""
        for wall in list(self._ends):
            self._forget_end(wall)
