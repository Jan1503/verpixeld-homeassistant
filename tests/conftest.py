"""A host with one wall, as far as the integration asks it."""

import pytest

URL = "https://host.test:5001"
WALL = f"{URL}/wall/hallway"


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant find custom_components."""


@pytest.fixture
def host(aioclient_mock):
    """Answers like a real host."""

    def ok(data):
        return {"success": True, "data": data}

    light = {"on": True, "brightness": 40, "nightMode": False}
    wall = {"id": "hallway", "name": "Hallway", "default": True, "state": "running", "memoryMb": 200, "restarts": 0}
    wall |= {"width": 384, "height": 192, "fps": 60, "output": "network", "light": light, "hosts": []}
    media = {"isRunning": True, "isPaused": False, "isAudioPlayback": True, "isRadioPlaying": True, "volume": 40}
    media |= {"isMuted": False, "videoPosition": 0, "videoDuration": 0, "radioStationName": "Jazz"}
    station = {"id": "s1", "name": "Jazz", "favicon": "https://radio.test/logo.png"}

    get = aioclient_mock.get
    get(f"{URL}/api/walls", json=ok({"inContainer": True, "walls": [wall]}))
    get(f"{WALL}/api/media/status?lite=true", json=ok(media))
    get(f"{WALL}/api/radio/now", json={"success": True, "station": station, "streamTitle": "So What", "sleepMinutes": 0})
    get(f"{WALL}/api/layout/current", json=ok({"scene": "Evening"}))
    get(f"{WALL}/api/layout/content", json=ok({"contents": [{"canvasName": "Main", "extensionName": "Analog Clock"}]}))
    get(f"{WALL}/api/layout/saved", json=ok([{"name": "Morning"}, {"name": "Evening"}]))
    get(f"{WALL}/api/favorites", json={"success": True, "favorites": [{"id": "f1", "name": "Film", "type": "YouTube"}]})
    get(f"{WALL}/api/extensions/available", json=ok([{"displayName": "Fireplace"}, {"displayName": "Aquarium"}]))
    get(f"{WALL}/api/canvas/stack", json=ok([{"name": "Main", "zOrder": 1, "isSystem": False}]))
    get(f"{URL}/api/radio/stations", json={"success": True, "stations": [station]})
    for path in (
        "/api/canvas/create",
        "/api/layout/assign",
        "/api/homeassistant/toast",
        "/api/media/audio/volume?volume=25",
        "/api/radio/stations/s1/play",
        "/api/youtube/play",
    ):
        aioclient_mock.post(f"{WALL}{path}", json={"success": True})
    aioclient_mock.post(f"{URL}/api/walls/hallway/light", json=ok(light))
    return aioclient_mock
