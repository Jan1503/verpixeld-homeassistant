"""Client for the HTTP API of a verpixeld host. Knows nothing about Home Assistant."""

from __future__ import annotations

import asyncio
import base64
import binascii
from collections.abc import AsyncGenerator, Awaitable
import json
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .models import Choice, Dashboard, Extension, Host, Json, Library, Song

type Picture = tuple[bytes, str]

TIMEOUT = aiohttp.ClientTimeout(total=15)
# A video address is looked up and opened before the host answers.
PLAY_TIMEOUT = aiohttp.ClientTimeout(total=60)
# A stream of events shows every 15 seconds that it is alive.
EVENTS_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=40)
STREAM_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=60)


class VerpixeldError(Exception):
    """The host refused a request."""


class VerpixeldConnectionError(VerpixeldError):
    """The host does not answer, or something else answers in its place."""


class VerpixeldNotFoundError(VerpixeldError):
    """The host does not know the path: it is older than this client."""


def part(name: str) -> str:
    """A name as one segment of a path."""
    return quote(name, safe="")


class VerpixeldClient:
    """Talks to one host, which may drive several walls."""

    def __init__(self, session: aiohttp.ClientSession, url: str) -> None:
        self._session = session
        self.url = url.rstrip("/")
        # As it introduced itself the last time.
        self.host = Host()

    def wall_url(self, wall: str) -> str:
        """Web page of a wall."""
        return f"{self.url}/wall/{part(wall)}/"

    # Reading

    async def find(self) -> None:
        """See whether a host answers. Follows a redirect from HTTP to HTTPS once and stays there."""
        try:
            async with self._session.get(URL(f"{self.url}/api/walls", encoded=True), timeout=TIMEOUT) as answer:
                found = _data(await answer.json(content_type=None), answer.status)
                self._walls_in(found)
                self.url = str(answer.url.origin()).rstrip("/")
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise VerpixeldConnectionError(str(err) or type(err).__name__) from err

    async def walls(self) -> list[Json]:
        """All walls, without what is on them."""
        return self._walls_in(await self.get("/api/walls"))

    def _walls_in(self, found: Json) -> list[Json]:
        try:
            self.host = Host.parse(found.get("host") or {})
            return list(found["walls"])
        except (AttributeError, KeyError, TypeError) as err:
            raise VerpixeldConnectionError("Unexpected list of walls") from err

    async def state(self, wall: str) -> Json:
        """What is on a wall, how bright it is and what it plays."""
        state: Json = await self.get("/api/state", wall)
        return state

    async def events(self, wall: str) -> AsyncGenerator[Json]:
        """The state of a wall, now and whenever it changes, until the connection breaks."""
        address = self._address("/api/state/events", wall)
        try:
            async with self._session.get(address, timeout=EVENTS_TIMEOUT, allow_redirects=False) as answer:
                if answer.status != 200:
                    raise VerpixeldConnectionError(f"No events ({answer.status})")
                async for line in answer.content:
                    if line.startswith(b"data: "):
                        yield json.loads(line[6:])
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise VerpixeldConnectionError(str(err) or type(err).__name__) from err

    async def library(self, wall: str) -> Library:
        """Layouts, favorites and remembered songs of a wall."""
        layouts, favorites, songs = await asyncio.gather(
            self.get("/api/layout/saved", wall),
            self.get("/api/favorites", wall),
            self.get("/api/songs", wall),
        )
        return Library(
            layouts=tuple(sorted({x["name"] for x in layouts if x.get("name")}, key=str.casefold)),
            favorites=tuple(Choice.favorite(f) for f in favorites.get("favorites", [])),
            songs=tuple(dict.fromkeys(s["title"] for s in songs.get("saved", []) if s.get("title"))),
        )

    async def stations(self) -> tuple[Choice, ...]:
        """Saved radio stations, the same on all walls."""
        return tuple(Choice.station(s) for s in (await self.get("/api/radio/stations")).get("stations", []))

    async def dashboards(self, wall: str) -> tuple[Dashboard, ...]:
        """The dashboards a wall can show, the same on all walls."""
        found = await self.get("/api/homeassistant/dashboards", wall)
        return tuple(
            Dashboard(
                path=x["path"],
                title=x["title"],
                views=tuple(Choice(id=v["view"], name=v["title"]) for v in x.get("views", ())),
            )
            for x in found
        )

    async def extensions(self, wall: str) -> tuple[Extension, ...]:
        """The extensions, the same on all walls."""
        found = await self.get("/api/extensions/available", wall)
        return tuple(sorted((Extension.parse(x) for x in found), key=lambda e: e.name.casefold()))

    async def search(self, wall: str, words: str, limit: int) -> list[Song]:
        """Songs of YouTube Music."""
        body = {"query": words, "maxResults": limit}
        found = await self.post("/api/music/search", wall, body, timeout=PLAY_TIMEOUT)
        return [Song.parse(s) for s in found.get("results", []) if s.get("url")]

    async def cover(self, wall: str) -> Picture | str | None:
        """Picture of what plays, or the address of one that is elsewhere."""
        try:
            found = (await self.get("/api/media/current-thumbnail", wall)).get("thumbnail")
        except VerpixeldError:
            return None
        if not found:
            return None
        if found.startswith("data:"):
            head, _, data = found.partition(",")
            try:
                return base64.b64decode(data), head[5:].partition(";")[0]
            except binascii.Error:
                return None
        if found.startswith("/"):
            return await self.picture(found, wall)
        return str(found)

    async def picture(self, path: str, wall: str) -> Picture | None:
        """A picture and its type, or nothing."""
        try:
            async with self._session.get(self._address(path, wall), timeout=TIMEOUT) as answer:
                if answer.status != 200 or not answer.content_type.startswith("image/"):
                    return None
                return await answer.read(), answer.content_type
        except (aiohttp.ClientError, TimeoutError):
            return None

    async def card_picture(self, wall: str, card: Json, width: int, height: int) -> bytes | None:
        """One card of a dashboard as the wall draws it, as a PNG, or nothing if the host cannot draw it."""
        body = {"card": card, "width": width, "height": height}
        try:
            async with self._session.post(
                self._address("/api/homeassistant/card-preview", wall),
                json=body,
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as answer:
                if answer.status != 200 or answer.content_type != "image/png":
                    return None
                return await answer.read()
        except (aiohttp.ClientError, TimeoutError):
            return None

    def preview_stream(self, wall: str) -> Awaitable[aiohttp.ClientResponse]:
        """The wall as it is now, as a request that still has to be awaited."""
        return self._session.get(self._address("/api/preview/stream", wall), timeout=STREAM_TIMEOUT)

    # Asking

    async def get(self, path: str, wall: str | None = None) -> Any:
        """Read something; with a wall, from that wall."""
        return await self._request("GET", path, wall)

    async def post(
        self,
        path: str,
        wall: str | None = None,
        body: Json | None = None,
        *,
        timeout: aiohttp.ClientTimeout = TIMEOUT,  # noqa: ASYNC109 - passed on to aiohttp
    ) -> Any:
        """Change something; with a wall, on that wall."""
        return await self._request("POST", path, wall, body, timeout)

    async def delete(self, path: str, wall: str | None = None) -> Any:
        """Take something away; with a wall, from that wall."""
        return await self._request("DELETE", path, wall)

    def _address(self, path: str, wall: str | None) -> URL:
        prefix = f"/wall/{part(wall)}" if wall else ""
        return URL(f"{self.url}{prefix}{path}", encoded=True)

    async def _request(
        self,
        method: str,
        path: str,
        wall: str | None,
        body: Json | None = None,
        timeout: aiohttp.ClientTimeout = TIMEOUT,  # noqa: ASYNC109 - passed on to aiohttp
    ) -> Any:
        # A redirect would turn a POST into a GET and look like success.
        options: Json = {"timeout": timeout, "allow_redirects": False}
        if body is not None:
            options["json"] = body
        try:
            async with self._session.request(method, self._address(path, wall), **options) as answer:
                if answer.status in (301, 302, 307, 308):
                    raise VerpixeldConnectionError("The host moved to another address")
                if answer.status == 404:
                    raise VerpixeldNotFoundError(f"The host does not know {path}; is it up to date?")
                return _data(await answer.json(content_type=None), answer.status)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise VerpixeldConnectionError(str(err) or type(err).__name__) from err


def _data(answer: Any, status: int) -> Any:
    if not isinstance(answer, dict):
        raise VerpixeldConnectionError(f"Unexpected answer ({status})")
    if not answer.get("success", status < 400):
        raise VerpixeldError(str(answer.get("error") or answer.get("message") or f"Refused ({status})"))
    # Some answers carry their content directly instead of in "data".
    return answer["data"] if answer.get("data") is not None else answer
