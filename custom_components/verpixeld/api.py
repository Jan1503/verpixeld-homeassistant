"""Client for the HTTP API of a verpixeld host."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

TIMEOUT = aiohttp.ClientTimeout(total=15)
# A video address is looked up and opened before the host answers.
PLAY_TIMEOUT = aiohttp.ClientTimeout(total=60)
STREAM_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=60)


class VerpixeldError(Exception):
    """The host refused a request."""


class VerpixeldConnectionError(VerpixeldError):
    """The host does not answer, or something else answers in its place."""


def part(name: str) -> str:
    """A name as one segment of a path."""
    return quote(name, safe="")


class VerpixeldClient:
    """Talks to one host, which may drive several walls."""

    def __init__(self, session: aiohttp.ClientSession, url: str) -> None:
        self._session = session
        self.url = url.rstrip("/")

    def wall_url(self, wall: str) -> str:
        """Web page of a wall."""
        return f"{self.url}/wall/{part(wall)}/"

    async def find(self) -> list[dict[str, Any]]:
        """Walls of the host. Follows a redirect from HTTP to HTTPS once and stays there."""
        try:
            async with self._session.get(URL(f"{self.url}/api/walls", encoded=True), timeout=TIMEOUT) as answer:
                walls = self._data(await answer.json(content_type=None), answer.status)["walls"]
                self.url = str(answer.url.origin()).rstrip("/")
                return walls
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError) as err:
            raise VerpixeldConnectionError(str(err) or type(err).__name__) from err

    async def get(self, path: str, wall: str | None = None) -> Any:
        """Read something; with a wall, from that wall."""
        return await self._request("GET", path, wall)

    async def post(
        self,
        path: str,
        wall: str | None = None,
        body: dict[str, Any] | None = None,
        *,
        timeout: aiohttp.ClientTimeout = TIMEOUT,
    ) -> Any:
        """Change something; with a wall, on that wall."""
        return await self._request("POST", path, wall, body, timeout)

    async def picture(self, path: str, wall: str) -> tuple[bytes | None, str | None]:
        """A picture and its type, or nothing."""
        try:
            async with self._session.get(self._address(path, wall), timeout=TIMEOUT) as answer:
                if answer.status != 200 or not answer.content_type.startswith("image/"):
                    return None, None
                return await answer.read(), answer.content_type
        except (aiohttp.ClientError, TimeoutError):
            return None, None

    def preview_stream(self, wall: str):
        """The wall as it is now, as a request that still has to be awaited."""
        return self._session.get(self._address("/api/preview/stream", wall), timeout=STREAM_TIMEOUT)

    def _address(self, path: str, wall: str | None) -> URL:
        prefix = f"/wall/{part(wall)}" if wall else ""
        return URL(f"{self.url}{prefix}{path}", encoded=True)

    async def _request(
        self,
        method: str,
        path: str,
        wall: str | None,
        body: dict[str, Any] | None = None,
        timeout: aiohttp.ClientTimeout = TIMEOUT,
    ) -> Any:
        # A redirect would turn a POST into a GET and look like success.
        options: dict[str, Any] = {"timeout": timeout, "allow_redirects": False}
        if body is not None:
            options["json"] = body
        try:
            async with self._session.request(method, self._address(path, wall), **options) as answer:
                if answer.status in (301, 302, 307, 308):
                    raise VerpixeldConnectionError("The host moved to another address")
                if answer.status == 404:
                    raise VerpixeldError(f"The host does not know {path}; is it up to date?")
                return self._data(await answer.json(content_type=None), answer.status)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise VerpixeldConnectionError(str(err) or type(err).__name__) from err

    @staticmethod
    def _data(answer: Any, status: int) -> Any:
        if not isinstance(answer, dict):
            raise VerpixeldConnectionError(f"Unexpected answer ({status})")
        if not answer.get("success", status < 400):
            raise VerpixeldError(str(answer.get("error") or answer.get("message") or f"Refused ({status})"))
        # Some answers carry their content directly instead of in "data".
        return answer["data"] if answer.get("data") is not None else answer
