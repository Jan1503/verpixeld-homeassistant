"""The media player of a wall: video on the wall, music and radio on its audio panel."""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from homeassistant.components import media_source
from homeassistant.components.media_player import (
    BrowseError,
    BrowseMedia,
    MediaClass,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature as Feature,
    MediaPlayerState,
    MediaType,
    async_process_play_media_url,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import PLAY_TIMEOUT, VerpixeldError, part
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls

STATIONS = "verpixeld:stations"
FAVORITES = "verpixeld:favorites"
STATION = "verpixeld:station:"
FAVORITE = "verpixeld:favorite:"
AUDIO_ENDINGS = {".mp3", ".flac", ".ogg", ".opus", ".wav", ".m4a", ".aac"}

FEATURES = (
    Feature.PLAY
    | Feature.PAUSE
    | Feature.STOP
    | Feature.NEXT_TRACK
    | Feature.PREVIOUS_TRACK
    | Feature.VOLUME_SET
    | Feature.VOLUME_STEP
    | Feature.VOLUME_MUTE
    | Feature.SELECT_SOURCE
    | Feature.PLAY_MEDIA
    | Feature.BROWSE_MEDIA
)


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One player per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [WallPlayer(c, wall)])


class WallPlayer(WallEntity, MediaPlayerEntity):
    """Player of one wall. The sources are the saved radio stations."""

    _attr_translation_key = "player"
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_volume_step = 0.05

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "player")

    # What it does

    @property
    def _media(self) -> dict[str, Any]:
        return self.wall.media

    @property
    def _station(self) -> dict[str, Any] | None:
        return self.wall.radio.get("station") if self._media.get("isRadioPlaying") else None

    @property
    def _tags(self) -> dict[str, Any]:
        return self._media.get("metadata") or {}

    @property
    def _has_length(self) -> bool:
        return (
            bool(self._media.get("isRunning"))
            and not self._media.get("isRadioPlaying")
            and self._media.get("videoDuration", 0) > 0
        )

    @property
    def supported_features(self) -> Feature:
        """Only what has a length can be wound."""
        return FEATURES | Feature.SEEK if self._has_length and self._media.get("seekingSupported") else FEATURES

    @property
    def state(self) -> MediaPlayerState:
        """Playing, paused or nothing to do."""
        if not self._media.get("isRunning"):
            return MediaPlayerState.IDLE
        return MediaPlayerState.PAUSED if self._media.get("isPaused") else MediaPlayerState.PLAYING

    @property
    def volume_level(self) -> float:
        """0 to 1."""
        return self._media.get("volume", 0) / 100

    @property
    def is_volume_muted(self) -> bool:
        """Muted at the panel or in the player."""
        return bool(self._media.get("isMuted"))

    @property
    def source_list(self) -> list[str]:
        """Saved stations."""
        return list(dict.fromkeys(s["name"] for s in self.coordinator.stations))

    @property
    def source(self) -> str | None:
        """Station that plays."""
        return self._station["name"] if self._station else None

    @property
    def media_content_type(self) -> MediaType | None:
        """Decides how the card looks."""
        if not self._media.get("isRunning"):
            return None
        return MediaType.MUSIC if self._media.get("isAudioPlayback") else MediaType.VIDEO

    @property
    def media_title(self) -> str | None:
        """Song or film."""
        if not self._media.get("isRunning"):
            return None
        if self._media.get("isRadioPlaying"):
            return self.wall.radio.get("streamTitle") or self.source or self._media.get("radioStationName")
        name = self._tags.get("title") or self._media.get("currentAudio") or self._media.get("currentVideo")
        return PurePosixPath(name).name if name else None

    @property
    def media_artist(self) -> str | None:
        """Artist, or the station while a song is named."""
        if self._media.get("isRadioPlaying"):
            return self.source if self.wall.radio.get("streamTitle") else None
        return self._tags.get("artist")

    @property
    def media_album_name(self) -> str | None:
        """Album."""
        return self._tags.get("album")

    @property
    def media_duration(self) -> int | None:
        """Seconds."""
        return int(self._media["videoDuration"]) if self._has_length else None

    @property
    def media_position(self) -> int | None:
        """Seconds."""
        return int(self._media.get("videoPosition", 0)) if self._has_length else None

    @property
    def media_position_updated_at(self) -> datetime | None:
        """When the position was read."""
        return self.wall.read_at if self._has_length else None

    @property
    def media_image_hash(self) -> str | None:
        """A new title means a new picture."""
        return f"{self.media_title}|{self.source}" if self._media.get("isRunning") else None

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        """Cover, station logo or a picture from the film."""
        try:
            found = (await self.coordinator.client.get("/api/media/current-thumbnail", self.wall_id)).get("thumbnail")
        except VerpixeldError:
            return None, None
        if not found:
            return None, None
        if found.startswith("data:"):
            head, _, data = found.partition(",")
            try:
                return base64.b64decode(data), head[5:].partition(";")[0]
            except binascii.Error:
                return None, None
        if found.startswith("/"):
            return await self.coordinator.client.picture(found, self.wall_id)
        return await self._async_fetch_image_from_cache(found)

    # What it can be told

    async def _tell(self, path: str, body: dict[str, Any] | None = None, **options: Any) -> None:
        await self.coordinator.command(path, self.wall_id, body, **options)

    async def async_media_play(self) -> None:
        """Go on, or play the last thing again."""
        if self.state is MediaPlayerState.PAUSED:
            await self._tell("/api/media/pause")  # a toggle
        elif self.state is MediaPlayerState.IDLE:
            await self._tell("/api/media/replay", timeout=PLAY_TIMEOUT)

    async def async_media_pause(self) -> None:
        """Pause."""
        if self.state is MediaPlayerState.PLAYING:
            await self._tell("/api/media/pause")

    async def async_media_stop(self) -> None:
        """Stop."""
        await self._tell("/api/radio/stop" if self._media.get("isRadioPlaying") else "/api/media/stop")

    async def async_media_next_track(self) -> None:
        """Next station or track."""
        await self._tell("/api/radio/next" if self._media.get("isRadioPlaying") else "/api/media/next")

    async def async_media_previous_track(self) -> None:
        """Previous station or track."""
        await self._tell("/api/radio/previous" if self._media.get("isRadioPlaying") else "/api/media/previous")

    async def async_media_seek(self, position: float) -> None:
        """Wind to a second."""
        await self._tell(f"/api/media/seek?position={position:.1f}")

    async def async_set_volume_level(self, volume: float) -> None:
        """0 to 1."""
        await self._tell(f"/api/media/audio/volume?volume={round(volume * 100)}")

    async def async_mute_volume(self, mute: bool) -> None:
        """The host only toggles, so look first; somebody may have muted it at the panel."""
        try:
            media = await self.coordinator.client.get("/api/media/status?lite=true", self.wall_id)
        except VerpixeldError as err:
            raise HomeAssistantError(f"verpixeld: {err}") from err
        if bool(media.get("isMuted")) != mute:
            await self._tell("/api/media/audio/mute")

    async def async_select_source(self, source: str) -> None:
        """Play a station by its name."""
        station = next((s for s in self.coordinator.stations if s["name"] == source), None)
        if station is None:
            raise HomeAssistantError(f"There is no station '{source}'")
        await self._tell(f"/api/radio/stations/{part(station['id'])}/play")

    async def async_play_media(self, media_type: MediaType | str, media_id: str, **kwargs: Any) -> None:
        """A station, a favorite, something from Home Assistant, an address, or words to search music for."""
        if media_id.startswith(STATION):
            await self._tell(f"/api/radio/stations/{part(media_id.removeprefix(STATION))}/play")
            return
        if media_id.startswith(FAVORITE):
            await self._tell(f"/api/favorites/{part(media_id.removeprefix(FAVORITE))}/play", timeout=PLAY_TIMEOUT)
            return

        mime = str(media_type)
        if media_source.is_media_source_id(media_id):
            item = await media_source.async_resolve_media(self.hass, media_id, self.entity_id)
            media_id, mime = item.url, item.mime_type
        if media_id.startswith("/") or "://" in media_id:
            # Relative addresses are Home Assistant's own and get a signature the host can use.
            url = async_process_play_media_url(self.hass, media_id)
            extra = kwargs.get("extra") or {}
            title = extra.get("title") or (extra.get("metadata") or {}).get("title")
            body: dict[str, Any] = {"url": url, "audioOnly": _is_audio(mime, url)}
            if title:
                body["title"] = str(title)
            await self._tell("/api/youtube/play", body, timeout=PLAY_TIMEOUT)
            return
        await self._tell("/api/music/play", {"query": media_id}, timeout=PLAY_TIMEOUT)

    async def async_browse_media(
        self, media_content_type: MediaType | str | None = None, media_content_id: str | None = None
    ) -> BrowseMedia:
        """Stations, favorites and everything Home Assistant has to offer."""
        if media_content_id == STATIONS:
            return _folder(
                "Radio",
                STATIONS,
                MediaClass.MUSIC,
                [_item(s["name"], STATION + s["id"], True, s.get("favicon")) for s in self.coordinator.stations],
            )
        if media_content_id == FAVORITES:
            return _folder(
                "Favorites",
                FAVORITES,
                MediaClass.VIDEO,
                [
                    _item(f["name"], FAVORITE + f["id"], "Audio" in f.get("type", ""), f.get("thumbnail"))
                    for f in self.coordinator.library(self.wall_id).favorites
                ],
            )
        if media_content_id:
            return await media_source.async_browse_media(self.hass, media_content_id, content_filter=_playable)

        children = [
            _folder("Radio", STATIONS, MediaClass.MUSIC),
            _folder("Favorites", FAVORITES, MediaClass.VIDEO),
        ]
        try:
            own = await media_source.async_browse_media(self.hass, None, content_filter=_playable)
        except BrowseError:
            own = None
        if own:
            # With a single source Home Assistant hands out that one instead of a list.
            children.extend((own.children or []) if own.domain is None else [own])
        return _folder(f"verpixeld {self.wall.name}", "", MediaClass.DIRECTORY, children)


def _is_audio(mime: str, url: str) -> bool:
    if mime.startswith("audio/") or mime in (MediaType.MUSIC, MediaType.TRACK, MediaType.PODCAST):
        return True
    return PurePosixPath(urlsplit(url).path).suffix.lower() in AUDIO_ENDINGS


def _playable(item: BrowseMedia) -> bool:
    return item.media_content_type.startswith(("audio/", "video/"))


def _folder(
    title: str, key: str, children_class: MediaClass, children: list[BrowseMedia] | None = None
) -> BrowseMedia:
    return BrowseMedia(
        media_class=MediaClass.DIRECTORY,
        media_content_id=key,
        media_content_type="",
        title=title,
        can_play=False,
        can_expand=True,
        children=children,
        children_media_class=children_class,
    )


def _item(title: str, key: str, audio: bool, thumbnail: str | None) -> BrowseMedia:
    return BrowseMedia(
        media_class=MediaClass.MUSIC if audio else MediaClass.VIDEO,
        media_content_id=key,
        media_content_type=MediaType.MUSIC if audio else MediaType.VIDEO,
        title=title,
        can_play=True,
        can_expand=False,
        # Only addresses a browser can open.
        thumbnail=thumbnail if thumbnail and thumbnail.startswith(("http://", "https://", "data:")) else None,
    )
