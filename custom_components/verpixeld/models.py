"""What the host says, as types. Nothing here knows Home Assistant or HTTP."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any

type Json = dict[str, Any]

# Canvas that older hosts need for an extension on top of the layout.
SHOW_CANVAS = "Home Assistant"


class Playback(StrEnum):
    """What a player does."""

    IDLE = "idle"
    PLAYING = "playing"
    PAUSED = "paused"


@dataclass(frozen=True, slots=True, kw_only=True)
class Light:
    """Switch, brightness in percent and the schedule for the night."""

    on: bool = False
    brightness: int = 100
    night_mode: bool = False

    @classmethod
    def parse(cls, data: Json) -> Light:
        """From the list of walls."""
        return cls(
            on=bool(data.get("on")),
            brightness=int(data.get("brightness", 100)),
            night_mode=bool(data.get("nightMode")),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Media:
    """What the player of a wall does."""

    state: Playback = Playback.IDLE
    audio: bool = False
    radio: bool = False
    station: str | None = None
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    duration: int | None = None
    position: int | None = None
    position_at: datetime | None = None
    seekable: bool = False
    volume: int = 0
    muted: bool = False

    @classmethod
    def parse(cls, media: Json, radio: Json, now: datetime) -> Media:
        """From the status of the player and the one of the radio."""
        volume, muted = int(media.get("volume", 0)), bool(media.get("isMuted"))
        if not media.get("isRunning"):
            return cls(volume=volume, muted=muted)
        state = Playback.PAUSED if media.get("isPaused") else Playback.PLAYING
        if media.get("isRadioPlaying"):
            station = (radio.get("station") or {}).get("name")
            song = radio.get("streamTitle")
            return cls(
                state=state,
                audio=True,
                radio=True,
                station=station,
                title=song or station or media.get("radioStationName"),
                artist=station if song else None,
                volume=volume,
                muted=muted,
            )
        tags = media.get("metadata") or {}
        name = tags.get("title") or media.get("currentAudio") or media.get("currentVideo")
        length = int(media.get("videoDuration") or 0)
        return cls(
            state=state,
            audio=bool(media.get("isAudioPlayback")),
            title=PurePosixPath(name).name if name else None,
            artist=tags.get("artist"),
            album=tags.get("album"),
            duration=length or None,
            position=int(media.get("videoPosition") or 0) if length else None,
            position_at=now if length else None,
            seekable=bool(length and media.get("seekingSupported")),
            volume=volume,
            muted=muted,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Wall:
    """One wall as last seen."""

    id: str
    name: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    memory_mb: float | None = None
    online: bool = False
    light: Light = field(default_factory=Light)
    media: Media = field(default_factory=Media)
    layout: str | None = None
    contents: Mapping[str, str] = field(default_factory=dict)
    sleep_minutes: int = 0

    @classmethod
    def parse(cls, info: Json) -> Wall:
        """From the list of walls, which does not say what is on it."""
        return cls(
            id=info["id"],
            name=info["name"],
            width=info.get("width"),
            height=info.get("height"),
            fps=info.get("fps"),
            memory_mb=info.get("memoryMb"),
            light=Light.parse(info.get("light") or {}),
        )

    @property
    def shown(self) -> str | None:
        """Extension that was put on top of the layout."""
        return self.contents.get(SHOW_CANVAS)


@dataclass(frozen=True, slots=True, kw_only=True)
class Choice:
    """Something that can be picked from a list: a station or a favorite."""

    id: str
    name: str
    audio: bool = True
    picture: str | None = None

    @classmethod
    def station(cls, data: Json) -> Choice:
        """A radio station."""
        return cls(id=data["id"], name=data["name"], picture=data.get("favicon"))

    @classmethod
    def favorite(cls, data: Json) -> Choice:
        """A film, a video or a song."""
        return cls(
            id=data["id"],
            name=data["name"],
            audio="audio" in str(data.get("type", "")).casefold(),
            picture=data.get("thumbnail"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Library:
    """What a wall has stored. Changes rarely."""

    layouts: tuple[str, ...] = ()
    favorites: tuple[Choice, ...] = ()
