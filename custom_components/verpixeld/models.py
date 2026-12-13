"""What the host says, as types. Nothing here knows Home Assistant or HTTP."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from math import ceil
from pathlib import PurePosixPath
from typing import Any

type Json = dict[str, Any]

# Canvas that hosts without /api/show need for an extension on top of the layout.
SHOW_CANVAS = "Home Assistant"


@dataclass(frozen=True, slots=True, kw_only=True)
class Host:
    """The installation behind the address."""

    # None and 0: from before hosts said who they are.
    id: str | None = None
    version: str | None = None
    api: int = 0

    @classmethod
    def parse(cls, data: Json) -> Host:
        """From the list of walls."""
        return cls(id=data.get("id"), version=data.get("version"), api=int(data.get("api") or 0))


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
    night_active: bool | None = None

    @classmethod
    def parse(cls, data: Json) -> Light:
        """From the list of walls or the state of one."""
        return cls(
            on=bool(data.get("on")),
            brightness=int(data.get("brightness", 100)),
            night_mode=bool(data.get("nightMode")),
            night_active=data.get("nightActive"),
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
    # Changes when the picture does.
    picture: str | None = None

    @classmethod
    def parse(cls, data: Json, at: datetime) -> Media:
        """From the state of a wall that was read at a time."""
        position = data.get("position")
        return cls(
            state=Playback(data["state"]),
            audio=bool(data.get("audio")),
            radio=bool(data.get("radio")),
            station=(data.get("station") or {}).get("name"),
            title=data.get("title"),
            artist=data.get("artist"),
            album=data.get("album"),
            duration=int(data["duration"]) if data.get("duration") else None,
            position=int(position) if position is not None else None,
            position_at=at if position is not None else None,
            seekable=bool(data.get("seekable")),
            volume=int(data.get("volume", 0)),
            muted=bool(data.get("muted")),
            picture=data.get("picture"),
        )

    @classmethod
    def parse_old(cls, media: Json, radio: Json, now: datetime) -> Media:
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
class Show:
    """What lies over the layout for a while."""

    kind: str = "extension"
    name: str | None = None
    title: str | None = None
    until: datetime | None = None

    @classmethod
    def parse(cls, data: Json | None) -> Show | None:
        """From the state of a wall."""
        if not data:
            return None
        return cls(kind=data["kind"], name=data.get("name"), title=data.get("title"), until=_time(data.get("until")))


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
    show: Show | None = None
    sleep_minutes: int = 0
    # Changes when something in the library does.
    lists: str | None = None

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

    def with_state(self, state: Json, at: datetime, now: datetime) -> Wall:
        """The same wall with its state, which was read at a time."""
        until = _time(state.get("sleepUntil"))
        return replace(
            self,
            online=True,
            light=Light.parse(state["light"]),
            media=Media.parse(state["media"], at),
            layout=state.get("layout"),
            contents={c["canvas"]: c["extension"] for c in state["contents"] if c.get("extension")},
            show=Show.parse(state.get("show")),
            sleep_minutes=max(0, ceil((until - now).total_seconds() / 60)) if until else 0,
            lists=state.get("lists"),
        )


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


def _time(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None
