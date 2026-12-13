"""A host that only pretends: it answers like a real one and writes down what it is told."""

from __future__ import annotations

import re
from typing import Any

from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker, AiohttpClientMockResponse
from yarl import URL

ADDRESS = "https://host.test:5001"

type Json = dict[str, Any]


def ok(data: Any = None) -> Json:
    """Most answers look like this."""
    return {"success": True, "data": data}


class FakeHost:
    """Its attributes may be changed while a test runs."""

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        self.down = False
        self.sent: list[tuple[str, Any]] = []
        # Path without the wall -> message of the refusal, or a status.
        self.refuse: dict[str, str | int] = {}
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
                return ok({"inContainer": True, "walls": self.walls})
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
                return ok([{"displayName": "Fireplace"}, {"displayName": "Aquarium"}])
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
        if method.lower() != "get":
            self.sent.append((path, data))
            self.change(path, data)
            return answer(json=ok())
        if path in ("/api/preview/frame", "/cover.jpg"):
            return answer(response=b"picture", headers={"Content-Type": "image/jpeg"})
        found = self.read(path)
        return answer(json=found) if found else answer(status=404, json={})
