"""Keeps the state of all walls of one host: events while they come, questions otherwise."""

from __future__ import annotations

import asyncio
from datetime import datetime
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import const
from .api import VerpixeldClient, VerpixeldError
from .const import (
    CHECK_INTERVAL,
    DASHBOARD_EXTENSION,
    DOMAIN,
    EXTENSIONS_INTERVAL,
    LIBRARY_INTERVAL,
    LOGGER,
    NEEDED_API,
    NEEDED_VERSION,
    POLL_INTERVAL,
)
from .models import Choice, Dashboard, Extension, Host, Json, Library, Wall
from .old_host import OldShows, read_wall
from .presets import Preset, presets_of
from .show import Shows

type VerpixeldConfigEntry = ConfigEntry[VerpixeldCoordinator]


def device_key(entry: VerpixeldConfigEntry, wall_id: str) -> str:
    """Identifies the device of a wall."""
    return f"{entry.entry_id}_{wall_id}"


def old_host_issue(entry: VerpixeldConfigEntry) -> str:
    """Name of the entry under repairs."""
    return f"old_host_{entry.entry_id}"


class VerpixeldCoordinator(DataUpdateCoordinator[dict[str, Wall]]):
    """State of one host; every wall is a device."""

    config_entry: VerpixeldConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VerpixeldConfigEntry, client: VerpixeldClient) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=POLL_INTERVAL,
            always_update=False,
            # After a command: soon, but only once while a slider moves.
            request_refresh_debouncer=Debouncer(hass, LOGGER, cooldown=0.4, immediate=False),
        )
        self.client = client
        self.old_shows = OldShows(hass, client, lambda wall: self.data[wall], self.async_request_refresh)
        self.shows = Shows(client, self.old_shows)
        self.stations: tuple[Choice, ...] = ()
        self.extensions: tuple[Extension, ...] = ()
        self.dashboards: tuple[Dashboard, ...] = ()
        # Walls as in the list of the host, and the state each one last sent with the time of its arrival.
        self._listed: dict[str, Wall] = {}
        self._events: dict[str, tuple[Json, datetime]] = {}
        self._streams: dict[str, asyncio.Task[None]] = {}
        self._tried: dict[str, float] = {}
        self._libraries: dict[str, Library] = {}
        self._library_marks: dict[str, str | None] = {}
        self._library_at: datetime | None = None
        self._extensions_at: datetime | None = None
        self._host: Host | None = None

    # What entities ask

    def library(self, wall: str) -> Library:
        """Layouts, favorites and remembered songs of a wall."""
        return self._libraries.get(wall) or Library()

    @property
    def presets(self) -> tuple[Preset, ...]:
        """Extensions with settings, set up in Home Assistant."""
        return presets_of(self.config_entry)

    @property
    def shows_by_name(self) -> dict[str, Preset]:
        """Everything that can be put over a wall: presets first, then dashboards, then extensions."""
        plain = (Preset(name=e.name, extension=e.name) for e in self.extensions)
        return {p.name: p for p in (*self.presets, *self.boards, *plain)}

    @property
    def boards(self) -> list[Preset]:
        """Every dashboard, followed by its views if there are several."""
        found = []
        for board in self.dashboards:
            found.append(_board(board.path, board.title))
            if len(board.views) > 1:
                found += [_board(board.path, f"{board.title} - {v.name}", v.id) for v in board.views]
        return found

    def dashboard(self, name: str, view: str = "") -> Preset:
        """A dashboard by its title or address, all its views or one."""
        wanted = name.strip().casefold()
        known = next((d for d in self.dashboards if wanted in (d.title.casefold(), d.path.casefold())), None)
        path, title = (known.path, known.title) if known else (name.strip(), name.strip())
        return _board(path, title, view)

    def find_show(self, name: str) -> Preset:
        """A preset or an extension, without regard to capitals."""
        for known in self.shows_by_name.values():
            if known.name.casefold() == name.strip().casefold():
                return known
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_extension",
            translation_placeholders={"name": name, "known": ", ".join(self.shows_by_name)},
        )

    def can(self, api: int) -> bool:
        """The host is new enough."""
        return self.client.host.api >= api

    def gets_events(self, wall: str) -> bool:
        """The wall tells its changes by itself."""
        return wall in self._events

    async def async_told(self, wall: str) -> None:
        """A wall was told something. Its events say what came of it, otherwise look."""
        if wall not in self._events:
            await self.async_request_refresh()

    # Questions

    async def _async_update_data(self) -> dict[str, Wall]:
        try:
            infos = await self.client.walls()
            walls = {wall.id: wall for wall in await asyncio.gather(*(self._read(info) for info in infos))}
        except VerpixeldError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="no_answer",
                translation_placeholders={"url": self.client.url, "reason": str(err)},
            ) from err
        self._remember_host()
        self._remove_gone(walls)
        online = [wall for wall in walls.values() if wall.online]
        await self._read_library(online)
        if self.client.host.api:
            for wall in online:
                self._follow(wall.id)
        self.update_interval = CHECK_INTERVAL if all(wall.id in self._events for wall in online) else POLL_INTERVAL
        return walls

    async def _read(self, info: Json) -> Wall:
        listed = self._listed[info["id"]] = Wall.parse(info)
        # A wall that is starting has no status yet.
        if info.get("state") != "running" or not info.get("light"):
            return listed
        now = dt_util.utcnow()
        try:
            if not self.client.host.api:
                return await read_wall(self.client, listed)
            state, at = self._events.get(listed.id) or (await self.client.state(listed.id), now)
            return listed.with_state(state, at, now)
        except (VerpixeldError, AttributeError, KeyError, TypeError, ValueError) as err:
            LOGGER.debug("%s: %s", listed.name, err)
            return listed

    async def _read_library(self, walls: list[Wall]) -> None:
        """Names for the lists. An old list is better than none, so failures only wait for the next round."""
        now = dt_util.utcnow()
        aged = self._library_at is None or now - self._library_at >= LIBRARY_INTERVAL
        stale = [w for w in walls if self._library_marks.get(w.id, "") != w.lists or (w.lists is None and aged)]
        try:
            for wall in stale:
                self._libraries[wall.id] = await self.client.library(wall.id)
                self._library_marks[wall.id] = wall.lists
            if stale:
                self.stations = await self.client.stations()
                if self.can(3):
                    self.dashboards = await self.client.dashboards(stale[0].id)
                self._library_at = now
            if walls and (not self._extensions_at or now - self._extensions_at >= EXTENSIONS_INTERVAL):
                self.extensions = await self.client.extensions(walls[0].id)
                self._extensions_at = now
        except (VerpixeldError, KeyError, TypeError, AttributeError) as err:
            LOGGER.debug("Lists: %s", err)

    def _remember_host(self) -> None:
        """The host is known by its own id, so it may get another address. Older ones are known by that."""
        entry, host = self.config_entry, self.client.host
        if self._host and (self._host.version, self._host.api) != (host.version, host.api):
            # It was updated and may offer more than there are entities for.
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        if self._host != host:
            self._report_old_host(host)
        self._host, known = host, host.id
        if known is None or entry.unique_id == known:
            return
        if not self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, known):
            self.hass.config_entries.async_update_entry(entry, unique_id=known)

    def _report_old_host(self, host: Host) -> None:
        """An entry under repairs while the host lacks what is offered here."""
        issue = old_host_issue(self.config_entry)
        if host.api >= NEEDED_API:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            learn_more_url="https://github.com/Jan1503/verpixeld",
            translation_key="old_host",
            translation_placeholders={"url": self.client.url, "needed": NEEDED_VERSION},
        )

    def _remove_gone(self, walls: dict[str, Wall]) -> None:
        """Devices of walls that were removed at the host."""
        registry = dr.async_get(self.hass)
        keep = {(DOMAIN, device_key(self.config_entry, wall)) for wall in walls}
        for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
            if not device.identifiers & keep:
                registry.async_remove_device(device.id)

    # Events

    def _follow(self, wall: str) -> None:
        """Listen to a wall, unless somebody does or just tried."""
        now = time.monotonic()
        if wall in self._streams or now - self._tried.get(wall, -const.EVENTS_RETRY) < const.EVENTS_RETRY:
            return
        self._tried[wall] = now
        self._streams[wall] = self.config_entry.async_create_background_task(
            self.hass, self._listen(wall), f"events of {wall}", eager_start=False
        )

    async def _listen(self, wall: str) -> None:
        try:
            async for state in self.client.events(wall):
                now = dt_util.utcnow()
                try:
                    current = self._listed[wall].with_state(state, now, now)
                except (AttributeError, KeyError, TypeError, ValueError) as err:
                    LOGGER.debug("%s: unexpected state: %s", wall, err)
                    break
                self._events[wall] = (state, now)
                await self._read_library([current])
                self.async_set_updated_data({**self.data, wall: current})
        except VerpixeldError as err:
            LOGGER.debug("%s: events ended: %s", wall, err)
        finally:
            self._events.pop(wall, None)
            self._streams.pop(wall, None)
        # The wall restarts, or the host is away: find out, and ask more often until events come again.
        self.update_interval = POLL_INTERVAL
        await self.async_request_refresh()


def _board(path: str, title: str, view: str = "") -> Preset:
    options = {"Dashboard": path, **({"View": view} if view else {})}
    key = f"dashboard:{path}/{view}"
    return Preset(id=key, name=f"Dashboard: {title}", extension=DASHBOARD_EXTENSION, options=options)
