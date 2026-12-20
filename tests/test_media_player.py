"""The player."""

from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from homeassistant.components.media_player import BrowseError
from homeassistant.components.media_source import PlayMedia
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.setup import async_setup_component

from .common import PLAYER, act, settle, state
from .host import FakeHost

pytestmark = pytest.mark.usefixtures("running")

FILM = {
    "isRunning": True,
    "isPaused": False,
    "isAudioPlayback": False,
    "isRadioPlaying": False,
    "currentVideo": "Metropolis.mkv",
    "videoDuration": 9000.4,
    "videoPosition": 60.9,
    "seekingSupported": True,
    "volume": 40,
    "isMuted": False,
}


async def play(hass: HomeAssistant, media_id: str, kind: str = "music", **extra: Any) -> None:
    """Give the player something."""
    await act(hass, "media_player.play_media", PLAYER, media_content_id=media_id, media_content_type=kind, **extra)


async def test_radio(hass: HomeAssistant, host: FakeHost) -> None:
    """The song, with the station as its artist; the station alone while no song is named."""
    player = state(hass, PLAYER)
    assert player.state == "playing"
    assert player.attributes["media_title"] == "So What"
    assert player.attributes["media_artist"] == "Jazz"
    assert player.attributes["source"] == "Jazz"
    assert player.attributes["source_list"] == ["Jazz"]
    host.radio["streamTitle"] = None
    host.tell()
    await settle(hass)
    assert state(hass, PLAYER).attributes["media_title"] == "Jazz"
    for action, path in (
        ("media_next_track", "/api/radio/next"),
        ("media_previous_track", "/api/radio/previous"),
        ("media_pause", "/api/media/pause"),
        ("media_stop", "/api/radio/stop"),
    ):
        await act(hass, f"media_player.{action}", PLAYER)
        assert host.paths()[-1] == path


async def test_film(hass: HomeAssistant, host: FakeHost) -> None:
    """Has a length and can be wound."""
    host.media = FILM
    host.tell()
    await settle(hass)
    player = state(hass, PLAYER)
    assert player.attributes["media_title"] == "Metropolis.mkv"
    assert player.attributes["media_content_type"] == "video"
    assert (player.attributes["media_duration"], player.attributes["media_position"]) == (9000, 60)
    await act(hass, "media_player.media_seek", PLAYER, seek_position=90)
    await act(hass, "media_player.media_stop", PLAYER)
    assert host.paths() == ["/api/media/seek?position=90.0", "/api/media/stop"]


async def test_play(hass: HomeAssistant, host: FakeHost) -> None:
    """Goes on when paused, starts again when idle, does nothing when it plays."""
    await act(hass, "media_player.media_play", PLAYER)
    assert host.paths() == []
    host.media = FILM | {"isPaused": True}
    host.tell()
    await settle(hass)
    assert state(hass, PLAYER).state == "paused"
    await act(hass, "media_player.media_play", PLAYER)
    await act(hass, "media_player.media_pause", PLAYER)
    host.media = {"isRunning": False, "volume": 40}
    host.tell()
    await settle(hass)
    assert state(hass, PLAYER).state == "idle"
    await act(hass, "media_player.media_play", PLAYER)
    assert host.paths() == ["/api/media/pause", "/api/media/replay"]


async def test_volume(hass: HomeAssistant, host: FakeHost) -> None:
    """Percent at the host, and muting only toggles there."""
    await act(hass, "media_player.volume_set", PLAYER, volume_level=0.25)
    await act(hass, "media_player.volume_mute", PLAYER, is_volume_muted=False)
    await act(hass, "media_player.volume_mute", PLAYER, is_volume_muted=True)
    assert host.paths() == ["/api/media/audio/volume?volume=25", "/api/media/audio/mute"]


async def test_source(hass: HomeAssistant, host: FakeHost) -> None:
    """A station by its name."""
    await act(hass, "media_player.select_source", PLAYER, source="Jazz")
    assert host.paths() == ["/api/radio/stations/s1/play"]
    with pytest.raises(ServiceValidationError):
        await act(hass, "media_player.select_source", PLAYER, source="Nothing")


async def test_play_media(hass: HomeAssistant, host: FakeHost) -> None:
    """Everything that can be given to it."""
    await play(hass, "verpixeld:station:s1")
    await play(hass, "verpixeld:favorite:f1")
    await play(hass, "Miles Davis")
    assert host.paths() == ["/api/radio/stations/s1/play", "/api/favorites/f1/play", "/api/music/play"]
    assert host.told("/api/music/play") == {"query": "Miles Davis", "audioOnly": True}
    await play(hass, "verpixeld:song:Jazz: Live")
    assert host.told("/api/music/play") == {"query": "Jazz: Live", "audioOnly": True}
    await play(hass, "verpixeld:layout:Evening", "app")
    await play(hass, "verpixeld:extension:Fireplace", "app")
    assert host.paths()[-2:] == ["/api/layout/load/Evening", "/api/show"]
    assert host.told("/api/show") == {"extension": "Fireplace"}
    await play(hass, "https://files.test/a.mp3", "url", extra={"title": "A"})
    assert host.told("/api/youtube/play") == {"url": "https://files.test/a.mp3", "audioOnly": True, "title": "A"}
    await play(hass, "https://files.test/b.mp4", "video")
    assert host.told("/api/youtube/play") == {"url": "https://files.test/b.mp4", "audioOnly": False}
    found = PlayMedia("https://files.test/speech", "audio/mpeg")
    with patch("homeassistant.components.media_source.async_resolve_media", return_value=found):
        await play(hass, "media-source://tts/x")
    assert host.told("/api/youtube/play") == {"url": "https://files.test/speech", "audioOnly": True}


async def test_queue(hass: HomeAssistant, host: FakeHost) -> None:
    """Songs and files can wait, the rest cannot."""
    await play(hass, "https://files.test/a.mp3", "music", enqueue="add", extra={"title": "A"})
    assert host.told("/api/music/queue") == {
        "url": "https://files.test/a.mp3",
        "title": "A",
        "where": "last",
        "sound": True,
    }
    await play(hass, "Miles Davis", "video", enqueue="next")
    assert host.told("/api/music/queue") == {"query": "Miles Davis", "where": "next", "sound": False}
    await play(hass, "verpixeld:song:So What", enqueue="replace")
    assert host.paths()[-2:] == ["/api/music/queue/clear", "/api/music/queue"]
    assert host.told("/api/music/queue")["where"] == "now"
    await play(hass, "verpixeld:station:s1", enqueue="play")
    assert host.paths()[-1] == "/api/radio/stations/s1/play"
    with pytest.raises(ServiceValidationError):
        await play(hass, "verpixeld:station:s1", enqueue="add")
    assert state(hass, PLAYER).attributes["queued"] == 2


async def test_shuffle_and_repeat(hass: HomeAssistant, host: FakeHost) -> None:
    """For the files of a folder."""
    assert (state(hass, PLAYER).attributes["shuffle"], state(hass, PLAYER).attributes["repeat"]) == (False, "off")
    await act(hass, "media_player.shuffle_set", PLAYER, shuffle=True)
    await act(hass, "media_player.repeat_set", PLAYER, repeat="all")
    assert host.paths() == ["/api/media/playlist/shuffle?enabled=true", "/api/media/playlist/repeat?enabled=true"]


async def test_announce(hass: HomeAssistant, host: FakeHost) -> None:
    """Over what plays, or instead of it where no audio panel is."""
    url = "https://files.test/speech.mp3"
    await play(hass, url, announce=True, extra={"volume": 60})
    assert host.told("/api/announce") == {"url": url, "volume": 60}
    await play(hass, url, announce=True)
    assert host.told("/api/announce") == {"url": url}
    with pytest.raises(ServiceValidationError):
        await play(hass, url, announce=True, extra={"volume": "loud"})
    host.announces = False
    host.tell()
    await settle(hass)
    await play(hass, url, announce=True)
    assert host.told("/api/youtube/play") == {"url": url, "audioOnly": True}


async def test_search(hass: HomeAssistant, host: FakeHost) -> None:
    """Own things first, then songs that can be played as found."""

    async def search(words: str, **more: Any) -> list[Any]:
        answer = await hass.services.async_call(
            "media_player",
            "search_media",
            {"entity_id": PLAYER, "search_query": words, **more},
            blocking=True,
            return_response=True,
        )
        assert answer
        found: Any = answer[PLAYER]
        return list(found.result)

    found = await search("so what")
    assert [x.title for x in found] == ["Miles Davis - So What", "Miles Davis - So What"]
    assert found[1].thumbnail == "https://i.ytimg.com/vi/y1/mqdefault.jpg"
    await play(hass, found[1].media_content_id)
    song = {"url": "https://y.test/1", "title": "So What", "artist": "Miles Davis"}
    assert host.told("/api/music/play") == {**song, "audioOnly": True}
    await play(hass, found[1].media_content_id, enqueue="add")
    assert host.told("/api/music/queue") == {**song, "where": "last", "sound": True}

    assert (await search("FIRE"))[0].title == "Fireplace"
    assert [x.title for x in await search("fire", media_filter_classes=["music"])] == ["Miles Davis - So What"]
    assert await search(" ") == []
    host.refuse["/api/music/search"] = "broken"
    with pytest.raises(HomeAssistantError):
        await search("jazz")


async def test_browse(hass: HomeAssistant, host: FakeHost, hass_ws_client: WebSocketGenerator) -> None:
    """Folders, and what is in them."""
    assert await async_setup_component(hass, "media_source", {})
    client = await hass_ws_client()

    async def browse(content_id: str | None = None) -> list[dict[str, Any]]:
        where = {"media_content_id": content_id, "media_content_type": ""} if content_id else {}
        await client.send_json_auto_id({"type": "media_player/browse_media", "entity_id": PLAYER, **where})
        answer = await client.receive_json()
        assert answer["success"], answer
        return list(answer["result"]["children"])

    own = ["Radio", "Favorites", "Remembered songs", "Dashboards", "Extensions", "Layouts"]
    assert [x["title"] for x in await browse()][:6] == own
    station = (await browse("verpixeld:folder:radio"))[0]
    assert (station["title"], station["thumbnail"]) == ("Jazz", "https://radio.test/logo.png")
    favorites = await browse("verpixeld:folder:favorites")
    assert [(x["title"], x["media_class"]) for x in favorites] == [("Film", "video"), ("Song", "music")]
    with patch("custom_components.verpixeld.browse.media_source.async_browse_media", side_effect=BrowseError):
        assert len(await browse()) == 6
    assert [x["title"] for x in await browse("verpixeld:folder:songs")] == ["Miles Davis - So What"]
    boards = await browse("verpixeld:folder:dashboards")
    assert [x["title"] for x in boards] == ["Overview", "Wall"]
    wall = boards[1]["media_content_id"]
    await act(hass, "media_player.play_media", PLAYER, media_content_type="app", media_content_id=wall)
    assert host.told("/api/show")["config"] == {"Dashboard": "dashboard-wall"}
    assert [x["title"] for x in await browse("verpixeld:folder:layouts")] == ["Evening", "Morning"]
    extension = (await browse("verpixeld:folder:extensions"))[1]
    assert (extension["title"], extension["thumbnail"]) == ("Fireplace", "data:image/svg+xml;base64,PHN2Zy8+")
    await client.send_json_auto_id(
        {
            "type": "media_player/browse_media",
            "entity_id": PLAYER,
            "media_content_id": "verpixeld:folder:x",
            "media_content_type": "",
        }
    )
    assert not (await client.receive_json())["success"]


async def test_picture(hass: HomeAssistant, host: FakeHost) -> None:
    """From the host, inside the answer, or from somewhere else."""
    player: Any = hass.data[DATA_INSTANCES]["media_player"].get_entity(PLAYER)
    for thumbnail, expected in (
        (None, None),
        ("data:image/png;base64,cGljdHVyZQ==", b"picture"),
        ("data:image/png;base64,x", None),
        ("/cover.jpg", b"picture"),
        ("/missing.jpg", None),
        ("https://moved.test/cover.jpg", b"picture"),
    ):
        host.thumbnail = thumbnail
        assert (await player.async_get_media_image())[0] == expected
    host.refuse["/api/media/current-thumbnail"] = "broken"
    assert await player.async_get_media_image() == (None, None)
