"""A host that only pretends: it answers like a real one and writes down what it is told."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker, AiohttpClientMockResponse
from yarl import URL

ADDRESS = "https://host.test:5001"
HOST_ID = "0123456789abcdef0123456789abcdef"

type Json = dict[str, Any]


def parameter(name: str, kind: str, default: Any, **more: Any) -> Json:
    """As the host describes a setting of an extension."""
    return {"name": name.replace(" ", ""), "displayName": name, "parameterType": kind, "defaultValue": default, **more}


EXTENSIONS: list[Json] = [
    {
        "displayName": "Fireplace",
        "iconData": "PHN2Zy8+",
        "parameters": [
            parameter("Flame Speed", "Int32", 50, minValue=0, maxValue=100),
            parameter("Warmth", "Double", 0.5),
            parameter("Seed", "Int32", 0, minValue=0, maxValue=100000),
            parameter("Logs", "Boolean", True),
            parameter("Scene", "FireScene", 0, isEnum=True, enumValues=["Stove", "Camp"]),
            parameter("Glow", "SKColor", "#FF8000"),
            parameter("Smoke", "SKColor", "#FF203040"),
            parameter("Shadow", "SKColor", "#80000000"),
            parameter("Caption", "String", ""),
            parameter("Sources", "List`1", None),
            parameter("Frames", "Int32", 0, isReadOnly=True),
            {**parameter("Size", "Int32", 1), "name": "LogSize"},
            {**parameter("Size", "Int32", 1), "name": "FlameSize"},
        ],
    },
    {"displayName": "Aquarium"},
]


def ok(data: Any = None) -> Json:
    """Most answers look like this."""
    return {"success": True, "data": data}


class EventStream(AiohttpClientMockResponse):
    """An answer that does not end until the host says so."""

    @property
    def content(self) -> asyncio.StreamReader:
        """What the test feeds it."""
        return self.reader

    reader: asyncio.StreamReader


class FakeHost:
    """Its attributes may be changed while a test runs."""

    def __init__(self, mocker: AiohttpClientMocker, api: int = 3) -> None:
        self.down = False
        self.sent: list[tuple[str, Any]] = []
        # Path without the wall -> message of the refusal, or a status.
        self.refuse: dict[str, str | int] = {}
        # 0 is a host from before hosts said who they are.
        self.api = api
        self.id = HOST_ID
        self.show: Json | None = None
        self.lists = "1"
        self.version = "2026.12.2"
        self.alarm: Json = {"on": True, "next": "2030-01-02T05:30:00Z", "ringing": False, "rangAt": None}
        self.alarms = [{"id": "a1", "label": "Work", "enabled": True, "hour": 6, "minute": 0, "days": 31, "volume": 30}]
        self.spectrum = {"available": True, "on": False}
        self.sleep_until: str | None = None
        self.events: list[asyncio.StreamReader] = []
        self.walls = [self.wall("hallway", "Hallway")]
        self.station = {"id": "s1", "name": "Jazz", "favicon": "https://radio.test/logo.png"}
        self.media: Json = {
            "isRunning": True,
            "isPaused": False,
            "isAudioPlayback": True,
            "isRadioPlaying": True,
            "radioStationName": "Jazz",
            "volume": 40,
            "isMuted": False,
            "videoPosition": 0,
            "videoDuration": 0,
        }
        self.radio: Json = {"success": True, "station": self.station, "streamTitle": "So What", "sleepMinutes": 12}
        self.contents = {"Main": "Analog Clock"}
        self.thumbnail: str | None = None
        self.layouts = ["Morning", "Evening"]
        self.songs = ["Miles Davis - So What"]
        self.dashboards: list[dict[str, Any]] = [
            {"path": "", "title": "Overview"},
            {"path": "dashboard-wall", "title": "Wall"},
        ]
        self.announces = True
        self.found = [{"id": "y1", "title": "So What", "artist": "Miles Davis", "url": "https://y.test/1"}]
        self.favorites = [
            {"id": "f1", "name": "Film", "type": "YouTube", "thumbnail": "https://video.test/1.jpg"},
            {"id": "f2", "name": "Song", "type": "NetworkAudio"},
        ]
        for method in ("get", "post", "put", "delete"):
            mocker.request(method, re.compile("^https?://(host|moved).test"), side_effect=self._answer)

    @staticmethod
    def wall(id: str, name: str) -> Json:
        """As in the list of walls."""
        return {
            "id": id,
            "name": name,
            "default": True,
            "state": "running",
            "memoryMb": 200,
            "restarts": 0,
            "width": 384,
            "height": 192,
            "fps": 60,
            "output": "network",
            "light": {"on": True, "brightness": 40, "nightMode": False},
        }

    def told(self, path: str) -> Any:
        """Body of the last request that changed something at a path."""
        return next(body for where, body in reversed(self.sent) if where == path)

    def paths(self) -> list[str]:
        """Everything it was told, in order."""
        return [path for path, _ in self.sent]

    def read(self, path: str) -> Json | None:
        """Answer to a question."""
        match path:
            case "/api/walls":
                host = {"host": {"id": self.id, "version": self.version, "api": self.api}} if self.api else {}
                return ok({"inContainer": True, "walls": self.walls, **host})
            case "/api/state" if self.api:
                return ok(self.state())
            case "/api/media/status?lite=true":
                return ok(self.media)
            case "/api/radio/now":
                return self.radio
            case "/api/layout/current":
                return ok({"scene": "Evening"})
            case "/api/layout/content":
                return ok({"contents": [{"canvasName": c, "extensionName": e} for c, e in self.contents.items()]})
            case "/api/layout/saved":
                return ok([{"name": name} for name in self.layouts])
            case "/api/favorites":
                return {"success": True, "favorites": self.favorites}
            case "/api/extensions/available":
                return ok(EXTENSIONS)
            case "/api/homeassistant/dashboards" if self.api >= 3:
                return ok(self.dashboards)
            case "/api/alarms":
                return {"success": True, "alarms": self.alarms}
            case "/api/songs":
                return {"success": True, "current": None, "saved": [{"title": s} for s in self.songs]}
            case "/api/canvas/stack":
                return ok([{"name": c, "zOrder": 1, "isSystem": False} for c in self.contents])
            case "/api/radio/stations":
                return {"success": True, "stations": [self.station]}
            case "/api/media/current-thumbnail":
                return ok({"thumbnail": self.thumbnail})
        return None

    def change(self, path: str, body: Any) -> None:
        """What the rest of a test needs of a change."""
        match path:
            case "/api/layout/assign":
                self.contents[body["canvasName"]] = body["extensionName"]
            case "/api/canvas/Home%20Assistant/remove":
                self.contents.pop("Home Assistant")
            case "/api/show":
                kind = next((k for k in ("extension", "cameras", "image") if body and k in body), None)
                self.show = {"kind": kind, "name": body.get("extension"), "title": body.get("title")} if kind else None

    def state(self) -> Json:
        """A wall in one piece, made from what older hosts say piece by piece."""
        media, radio = self.media, self.media.get("isRadioPlaying")
        state = "idle" if not media["isRunning"] else "paused" if media.get("isPaused") else "playing"
        song = self.radio["streamTitle"] if radio else None
        length = media.get("videoDuration")
        return {
            "light": {**self.walls[0]["light"], "nightActive": False},
            "layout": "Evening",
            "contents": [{"canvas": c, "extension": e} for c, e in self.contents.items()],
            "show": self.show,
            "media": {
                "state": state,
                "audio": bool(media.get("isAudioPlayback")),
                "radio": bool(radio),
                "station": {"id": "s1", "name": "Jazz"} if radio else None,
                "title": (song or "Jazz") if radio else media.get("currentVideo"),
                "artist": "Jazz" if song else None,
                "album": None,
                "duration": length or None,
                "position": media.get("videoPosition") if length else None,
                "positionAt": "2026-12-13T10:00:00.1234567Z" if length else None,
                "seekable": bool(media.get("seekingSupported")),
                "volume": media["volume"],
                "muted": bool(media.get("isMuted")),
                "picture": "1",
                "shuffle": bool(media.get("shuffleMode")),
                "repeat": bool(media.get("repeatMode")),
                "queued": 2,
                "announces": self.announces,
            },
            "sleepUntil": self.sleep_until,
            "alarm": self.alarm,
            "spectrum": self.spectrum,
            "lists": self.lists,
        }

    def tell(self) -> None:
        """Send the state to everybody who listens."""
        for stream in self.events:
            stream.feed_data(b"data: " + json.dumps(self.state()).encode() + b"\n\n")

    def hang_up(self) -> None:
        """The connections break."""
        for stream in self.events:
            stream.feed_eof()
        self.events.clear()

    async def _answer(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        if self.down:
            raise TimeoutError
        path = re.sub("^/wall/[^/]+", "", url.raw_path_qs)

        def answer(**what: Any) -> AiohttpClientMockResponse:
            return AiohttpClientMockResponse(method, url, **what)

        if refusal := self.refuse.get(path.partition("?")[0]):
            if isinstance(refusal, int):
                return answer(status=refusal, json={})
            return answer(json={"success": False, "error": refusal})
        if path == "/api/homeassistant/card-preview":
            self.sent.append((path, data))
            if data["card"].get("type") == "custom:toaster":
                return answer(json={"success": False, "error": "This card cannot be drawn"})
            return answer(response=b"\x89PNG card", headers={"Content-Type": "image/png"})
        if method.lower() != "get":
            self.sent.append((path, data))
            self.change(path, data)
            if path == "/api/music/search":
                return answer(json={"success": True, "results": self.found})
            return answer(json=ok())
        if path == "/api/state/events" and self.api:
            stream = EventStream(method, url)
            stream.reader = asyncio.StreamReader()
            self.events.append(stream.reader)
            stream.reader.feed_data(b": hello\n\ndata: " + json.dumps(self.state()).encode() + b"\n\n")
            return stream
        if path in ("/api/preview/frame", "/cover.jpg"):
            return answer(response=b"picture", headers={"Content-Type": "image/jpeg"})
        found = self.read(path)
        return answer(json=found) if found else answer(status=404, json={})
