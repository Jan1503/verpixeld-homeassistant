"""What the media browser of a wall offers."""

from __future__ import annotations

from homeassistant.components import media_source
from homeassistant.components.media_player import BrowseError, BrowseMedia, MediaClass, MediaType
from homeassistant.core import HomeAssistant

from .coordinator import VerpixeldCoordinator
from .models import Choice

STATIONS = "verpixeld:stations"
FAVORITES = "verpixeld:favorites"
STATION = "verpixeld:station:"
FAVORITE = "verpixeld:favorite:"


async def async_browse(
    hass: HomeAssistant, coordinator: VerpixeldCoordinator, wall_id: str, content_id: str | None
) -> BrowseMedia:
    """Stations, favorites and everything Home Assistant has to offer."""
    if content_id == STATIONS:
        return _folder("Radio", STATIONS, MediaClass.MUSIC, [_item(STATION, s) for s in coordinator.stations])
    if content_id == FAVORITES:
        favorites = coordinator.library(wall_id).favorites
        return _folder("Favorites", FAVORITES, MediaClass.VIDEO, [_item(FAVORITE, f) for f in favorites])
    if content_id:
        return await media_source.async_browse_media(hass, content_id, content_filter=_playable)

    children = [
        _folder("Radio", STATIONS, MediaClass.MUSIC),
        _folder("Favorites", FAVORITES, MediaClass.VIDEO),
        *await _home_assistant(hass),
    ]
    return _folder(f"verpixeld {coordinator.data[wall_id].name}", "", MediaClass.DIRECTORY, children)


async def _home_assistant(hass: HomeAssistant) -> list[BrowseMedia]:
    try:
        own = await media_source.async_browse_media(hass, None, content_filter=_playable)
    except BrowseError:
        return []
    # With a single source Home Assistant hands out that one instead of a list.
    return list(own.children or []) if own.domain is None else [own]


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


def _item(prefix: str, choice: Choice) -> BrowseMedia:
    picture = choice.picture
    return BrowseMedia(
        media_class=MediaClass.MUSIC if choice.audio else MediaClass.VIDEO,
        media_content_id=prefix + choice.id,
        media_content_type=MediaType.MUSIC if choice.audio else MediaType.VIDEO,
        title=choice.name,
        can_play=True,
        can_expand=False,
        # Only addresses a browser can open.
        thumbnail=picture if picture and picture.startswith(("http://", "https://", "data:")) else None,
    )
