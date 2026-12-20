"""What the media browser of a wall offers."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from urllib.parse import parse_qsl, urlencode

from homeassistant.components import media_source
from homeassistant.components.media_player import (
    BrowseError,
    BrowseMedia,
    MediaClass,
    MediaType,
    SearchMedia,
    SearchMediaQuery,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN
from .coordinator import VerpixeldCoordinator
from .models import Choice, Json, Song

STATION = "verpixeld:station:"
FAVORITE = "verpixeld:favorite:"
SONG = "verpixeld:song:"
PRESET = "verpixeld:preset:"
EXTENSION = "verpixeld:extension:"
LAYOUT = "verpixeld:layout:"
# Followed by address, title and artist.
FOUND = "verpixeld:found:"

SEARCH_LIMIT = 20

FOLDER = "verpixeld:folder:"

type Contents = Callable[[VerpixeldCoordinator, str], Iterable[BrowseMedia]]

# Key, also of its name in the translations -> what it holds.
FOLDERS: dict[str, tuple[MediaClass, Contents]] = {
    "radio": (MediaClass.MUSIC, lambda c, wall: (choice_item(STATION, s) for s in c.stations)),
    "favorites": (MediaClass.VIDEO, lambda c, wall: (choice_item(FAVORITE, f) for f in c.library(wall).favorites)),
    "songs": (MediaClass.MUSIC, lambda c, wall: (_item(SONG, s, s, MediaClass.TRACK) for s in c.library(wall).songs)),
    "dashboards": (
        MediaClass.APP,
        lambda c, wall: (
            _item(EXTENSION, p.name, d.title, MediaClass.APP)
            for d in c.dashboards
            for p in [c.dashboard(d.path, d.title)]
        ),
    ),
    "presets": (MediaClass.APP, lambda c, wall: (_item(PRESET, p.id, p.name, MediaClass.APP) for p in c.presets)),
    "extensions": (
        MediaClass.APP,
        lambda c, wall: (_item(EXTENSION, e.name, e.name, MediaClass.APP, e.icon) for e in c.extensions),
    ),
    "layouts": (
        MediaClass.APP,
        lambda c, wall: (_item(LAYOUT, name, name, MediaClass.APP) for name in c.library(wall).layouts),
    ),
}


async def async_browse(
    hass: HomeAssistant, coordinator: VerpixeldCoordinator, wall_id: str, content_id: str | None
) -> BrowseMedia:
    """What the wall has, and everything Home Assistant has to offer."""
    names = await async_get_translations(hass, hass.config.language, "selector", {DOMAIN})

    def folder(key: str, *, full: bool) -> BrowseMedia:
        children_class, contents = FOLDERS[key]
        title = names.get(f"component.{DOMAIN}.selector.folder.options.{key}", key.capitalize())
        return _folder(title, FOLDER + key, children_class, list(contents(coordinator, wall_id)) if full else None)

    if content_id and content_id.startswith(FOLDER):
        if (key := content_id.removeprefix(FOLDER)) not in FOLDERS:
            raise BrowseError(f"There is no folder {key}")
        return folder(key, full=True)
    if content_id:
        return await media_source.async_browse_media(hass, content_id, content_filter=_playable)
    # No folder for what there is none of.
    own = [folder(key, full=False) for key, (_, contents) in FOLDERS.items() if any(contents(coordinator, wall_id))]
    return _folder(
        f"verpixeld {coordinator.data[wall_id].name}", "", MediaClass.DIRECTORY, [*own, *await _home_assistant(hass)]
    )


async def async_search(coordinator: VerpixeldCoordinator, wall_id: str, query: SearchMediaQuery) -> SearchMedia:
    """What the wall has under these words, then songs from the music search of the host."""
    words = query.search_query.strip().casefold()
    result: list[BrowseMedia] = []
    if words:
        own = [item for _, contents in FOLDERS.values() for item in contents(coordinator, wall_id)]
        result += [item for item in own if words in item.title.casefold()]
        songs = await coordinator.client.search(wall_id, query.search_query.strip(), SEARCH_LIMIT)
        result += [_song(s) for s in songs]
    if wanted := query.media_filter_classes:
        # A song is music, whatever the asker calls it.
        music = bool({MediaClass.MUSIC, MediaClass.TRACK} & set(wanted))
        result = [
            item
            for item in result
            if item.media_class in wanted or (music and item.media_class in (MediaClass.MUSIC, MediaClass.TRACK))
        ]
    return SearchMedia(result=result)


def found_song(key: str) -> Json:
    """Address, title and artist of a song from the search."""
    return dict(parse_qsl(key))


def _song(song: Song) -> BrowseMedia:
    title = f"{song.artist} - {song.title}" if song.artist else song.title
    key = urlencode({"url": song.url, "title": song.title, "artist": song.artist})
    picture = f"https://i.ytimg.com/vi/{song.id}/mqdefault.jpg" if song.id else None
    return _item(FOUND, key, title, MediaClass.TRACK, picture)


async def _home_assistant(hass: HomeAssistant) -> list[BrowseMedia]:
    try:
        own = await media_source.async_browse_media(hass, None, content_filter=_playable)
    except BrowseError:
        return []
    # With a single source Home Assistant hands out that one instead of a list.
    return list(own.children or []) if own.domain is None else [own]


def _playable(item: BrowseMedia) -> bool:
    return item.media_content_type.startswith(("audio/", "video/"))


def choice_item(prefix: str, choice: Choice) -> BrowseMedia:
    """A station or a favorite."""
    media_class = MediaClass.MUSIC if choice.audio else MediaClass.VIDEO
    return _item(prefix, choice.id, choice.name, media_class, choice.picture)


def _item(prefix: str, key: str, title: str, media_class: MediaClass, picture: str | None = None) -> BrowseMedia:
    kinds = {MediaClass.VIDEO: MediaType.VIDEO, MediaClass.APP: MediaType.APP}
    return BrowseMedia(
        media_class=media_class,
        media_content_id=prefix + key,
        media_content_type=kinds.get(media_class, MediaType.MUSIC),
        title=title,
        can_play=True,
        can_expand=False,
        # Only addresses a browser can open.
        thumbnail=picture if picture and picture.startswith(("http://", "https://", "data:")) else None,
    )


def _folder(title: str, key: str, children_class: MediaClass, children: list[BrowseMedia] | None = None) -> BrowseMedia:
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
