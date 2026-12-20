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

# Canvas for what lies on top of the layout, made by the host, or by us if it is too old for that.
SHOW_CANVAS = "Show"
OLD_SHOW_CANVAS = "Home Assistant"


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
    # For the files of a folder.
    shuffle: bool = False
    repeat: bool = False
    # Songs that wait.
    queued: int = 0
    # Messages can be heard over what plays.
    announces: bool = False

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
            shuffle=bool(data.get("shuffle")),
            repeat=bool(data.get("repeat")),
            queued=int(data.get("queued") or 0),
            announces=bool(data.get("announces")),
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
class Alarm:
    """The radio alarm clock of a wall, all its alarms together."""

    on: bool = False
    next: datetime | None = None
    # When one rang last, and its name.
    rang_at: datetime | None = None
    rang: str | None = None

    @classmethod
    def parse(cls, data: Json) -> Alarm:
        """From the state of a wall."""
        return cls(
            on=bool(data.get("on")),
            next=_time(data.get("next")),
            rang_at=_time(data.get("rangAt")),
            rang=data.get("rangLabel"),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Spectrum:
    """Levels of the music on the wall. They come from an audio panel."""

    available: bool = False
    on: bool = False

    @classmethod
    def parse(cls, data: Json) -> Spectrum:
        """From the state of a wall."""
        return cls(available=bool(data.get("available")), on=bool(data.get("on")))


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
    alarm: Alarm = field(default_factory=Alarm)
    spectrum: Spectrum = field(default_factory=Spectrum)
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
            alarm=Alarm.parse(state.get("alarm") or {}),
            spectrum=Spectrum.parse(state.get("spectrum") or {}),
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
class Song:
    """Something the music search found."""

    title: str
    artist: str
    url: str
    id: str = ""

    @classmethod
    def parse(cls, data: Json) -> Song:
        """From the results of the search."""
        return cls(
            title=data.get("title") or "?", artist=data.get("artist") or "", url=data["url"], id=data.get("id") or ""
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Dashboard:
    """A dashboard of the Home Assistant the host is connected to."""

    # Empty for the default one.
    path: str
    title: str
    # Views to pick from, each with what the host finds it by.
    views: tuple[Choice, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Library:
    """What a wall has stored. Changes rarely."""

    layouts: tuple[str, ...] = ()
    favorites: tuple[Choice, ...] = ()
    # Titles of remembered songs.
    songs: tuple[str, ...] = ()


class ParameterKind(StrEnum):
    """How a setting of an extension is asked for."""

    SWITCH = "switch"
    INTEGER = "integer"
    NUMBER = "number"
    CHOICE = "choice"
    COLOR = "color"
    TEXT = "text"


PARAMETER_KINDS = {
    "Boolean": ParameterKind.SWITCH,
    "Int32": ParameterKind.INTEGER,
    "Int64": ParameterKind.INTEGER,
    "Single": ParameterKind.NUMBER,
    "Double": ParameterKind.NUMBER,
    "SKColor": ParameterKind.COLOR,
    "String": ParameterKind.TEXT,
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Parameter:
    """A setting of an extension."""

    name: str
    label: str
    kind: ParameterKind
    default: Any = None
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()

    @classmethod
    def parse(cls, data: Json) -> Parameter | None:
        """None for what cannot be asked in a form: lists, and what is only shown."""
        choices = tuple(data.get("enumValues") or ()) if data.get("isEnum") else ()
        kind = ParameterKind.CHOICE if choices else PARAMETER_KINDS.get(data.get("parameterType", ""))
        if kind is None or data.get("isReadOnly"):
            return None
        default = data.get("defaultValue")
        if choices and isinstance(default, int):
            default = choices[default] if 0 <= default < len(choices) else None
        if kind is ParameterKind.COLOR and isinstance(default, str) and len(default) == 9 and default[1:3] == "FF":
            # Opaque, which the form takes for granted.
            default = f"#{default[3:]}"
        return cls(
            name=data["name"],
            label=data.get("displayName") or data["name"],
            kind=kind,
            default=default,
            minimum=data.get("minValue"),
            maximum=data.get("maxValue"),
            choices=choices,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Extension:
    """Something the host can show."""

    name: str
    icon: str | None = None
    parameters: tuple[Parameter, ...] = ()

    @classmethod
    def parse(cls, data: Json) -> Extension:
        """From the list of extensions."""
        found = [p for p in map(Parameter.parse, data.get("parameters") or ()) if p]
        labels = [p.label for p in found]
        # Two with one label cannot stand in a form.
        unique = tuple(p if labels.count(p.label) == 1 else replace(p, label=p.name) for p in found)
        icon = data.get("iconData")
        return cls(
            name=data["displayName"], icon=f"data:image/svg+xml;base64,{icon}" if icon else None, parameters=unique
        )


def _time(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None
