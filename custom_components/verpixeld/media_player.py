"""The media player of a wall: video on the wall, music and radio on its audio panel."""

from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from homeassistant.components import media_source
from homeassistant.components.media_player import (
    BrowseMedia,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature as Feature,
    MediaPlayerState,
    MediaType,
    async_process_play_media_url,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import browse
from .api import PLAY_TIMEOUT, part
from .const import DOMAIN
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls
from .models import Json, Media, Playback

PARALLEL_UPDATES = 1

AUDIO_ENDINGS = {".mp3", ".flac", ".ogg", ".opus", ".wav", ".m4a", ".aac"}

STATES = {
    Playback.IDLE: MediaPlayerState.IDLE,
    Playback.PLAYING: MediaPlayerState.PLAYING,
    Playback.PAUSED: MediaPlayerState.PAUSED,
}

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
    def _media(self) -> Media:
        return self.wall.media

    @property
    def supported_features(self) -> Feature:
        """Only what has a length can be wound."""
        return FEATURES | Feature.SEEK if self._media.seekable else FEATURES

    @property
    def state(self) -> MediaPlayerState:
        """Playing, paused or nothing to do."""
        return STATES[self._media.state]

    @property
    def volume_level(self) -> float:
        """0 to 1."""
        return self._media.volume / 100

    @property
    def is_volume_muted(self) -> bool:
        """Muted at the panel or in the player."""
        return self._media.muted

    @property
    def source_list(self) -> list[str]:
        """Saved stations."""
        return list(dict.fromkeys(s.name for s in self.coordinator.stations))

    @property
    def source(self) -> str | None:
        """Station that plays."""
        return self._media.station

    @property
    def media_content_type(self) -> MediaType | None:
        """Decides how the card looks."""
        if self._media.state is Playback.IDLE:
            return None
        return MediaType.MUSIC if self._media.audio else MediaType.VIDEO

    @property
    def media_title(self) -> str | None:
        """Song or film."""
        return self._media.title

    @property
    def media_artist(self) -> str | None:
        """Artist, or the station while a song is named."""
        return self._media.artist

    @property
    def media_album_name(self) -> str | None:
        """Album."""
        return self._media.album

    @property
    def media_duration(self) -> int | None:
        """Seconds."""
        return self._media.duration

    @property
    def media_position(self) -> int | None:
        """Seconds."""
        return self._media.position

    @property
    def media_position_updated_at(self) -> datetime | None:
        """When the position was read."""
        return self._media.position_at

    @property
    def media_image_hash(self) -> str | None:
        """Says when to fetch the picture again."""
        if self._media.state is Playback.IDLE:
            return None
        return self._media.picture or f"{self.media_title}|{self.source}"

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        """Cover, station logo or a picture from the film."""
        cover = await self.coordinator.client.cover(self.wall_id)
        if isinstance(cover, str):
            return await self._async_fetch_image_from_cache(cover)
        return cover or (None, None)

    # What it can be told

    async def async_media_play(self) -> None:
        """Go on, or play the last thing again."""
        if self._media.state is Playback.PAUSED:
            await self.tell("/api/media/pause")  # a toggle
        elif self._media.state is Playback.IDLE:
            await self.tell("/api/media/replay", timeout=PLAY_TIMEOUT)

    async def async_media_pause(self) -> None:
        """Pause."""
        if self._media.state is Playback.PLAYING:
            await self.tell("/api/media/pause")

    async def async_media_stop(self) -> None:
        """Stop."""
        await self._radio_or_media("stop")

    async def async_media_next_track(self) -> None:
        """Next station or track."""
        await self._radio_or_media("next")

    async def async_media_previous_track(self) -> None:
        """Previous station or track."""
        await self._radio_or_media("previous")

    async def _radio_or_media(self, what: str) -> None:
        await self.tell(f"/api/{'radio' if self._media.radio else 'media'}/{what}")

    async def async_media_seek(self, position: float) -> None:
        """Wind to a second."""
        await self.tell(f"/api/media/seek?position={position:.1f}")

    async def async_set_volume_level(self, volume: float) -> None:
        """0 to 1."""
        await self.tell(f"/api/media/audio/volume?volume={round(volume * 100)}")

    async def async_mute_volume(self, mute: bool) -> None:
        """The host only toggles, so look first; somebody may have muted it at the panel."""
        async with self.telling():
            media = await self.coordinator.client.get("/api/media/status?lite=true", self.wall_id)
            if bool(media.get("isMuted")) != mute:
                await self.coordinator.client.post("/api/media/audio/mute", self.wall_id)

    async def async_select_source(self, source: str) -> None:
        """Play a station by its name."""
        station = next((s for s in self.coordinator.stations if s.name == source), None)
        if station is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_station",
                translation_placeholders={"name": source},
            )
        await self._play_station(station.id)

    async def _play_station(self, station: str) -> None:
        await self.tell(f"/api/radio/stations/{part(station)}/play")

    async def async_play_media(self, media_type: MediaType | str, media_id: str, **kwargs: Any) -> None:
        """A station, a favorite, something from Home Assistant, an address, or words to search music for."""
        if media_id.startswith("verpixeld:"):
            await self._play_own(media_id)
            return
        mime = str(media_type)
        if media_source.is_media_source_id(media_id):
            item = await media_source.async_resolve_media(self.hass, media_id, self.entity_id)
            media_id, mime = item.url, item.mime_type
        if not media_id.startswith("/") and "://" not in media_id:
            await self.tell("/api/music/play", {"query": media_id}, timeout=PLAY_TIMEOUT)
            return
        # Relative addresses are Home Assistant's own and get a signature the host can use.
        url = async_process_play_media_url(self.hass, media_id)
        body: Json = {"url": url, "audioOnly": _is_audio(mime, url)}
        extra = kwargs.get("extra") or {}
        if title := extra.get("title") or (extra.get("metadata") or {}).get("title"):
            body["title"] = str(title)
        await self.tell("/api/youtube/play", body, timeout=PLAY_TIMEOUT)

    async def _play_own(self, media_id: str) -> None:
        """Something from a folder of browse.py."""
        kind, key = media_id[: (end := media_id.index(":", len("verpixeld:")) + 1)], media_id[end:]
        match kind:
            case browse.STATION:
                await self._play_station(key)
            case browse.FAVORITE:
                await self.tell(f"/api/favorites/{part(key)}/play", timeout=PLAY_TIMEOUT)
            case browse.SONG:
                await self.tell("/api/music/play", {"query": key}, timeout=PLAY_TIMEOUT)
            case browse.LAYOUT:
                await self.tell(f"/api/layout/load/{part(key)}")
            case _:
                preset = next((p for p in self.coordinator.presets if p.id == key), None)
                async with self.telling():
                    await self.coordinator.shows.extension(self.wall_id, preset or self.coordinator.find_show(key))

    async def async_browse_media(
        self, media_content_type: MediaType | str | None = None, media_content_id: str | None = None
    ) -> BrowseMedia:
        """What the wall has, and everything Home Assistant has to offer."""
        return await browse.async_browse(self.hass, self.coordinator, self.wall_id, media_content_id)


def _is_audio(mime: str, url: str) -> bool:
    if mime.startswith("audio/") or mime in (MediaType.MUSIC, MediaType.TRACK, MediaType.PODCAST):
        return True
    return PurePosixPath(urlsplit(url).path).suffix.lower() in AUDIO_ENDINGS
