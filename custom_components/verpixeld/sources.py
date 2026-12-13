"""Addresses under which the host gets what Home Assistant has."""

from __future__ import annotations

from typing import Any

from homeassistant.components import media_source
from homeassistant.components.camera import async_get_stream_source
from homeassistant.components.media_player import async_process_play_media_url
from homeassistant.const import ATTR_ENTITY_PICTURE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import NoURLAvailableError, get_url

from .const import DOMAIN, LOGGER


async def camera_addresses(hass: HomeAssistant, entity_id: str) -> list[str]:
    """The stream of a camera itself, and the pictures Home Assistant hands on in case that one fails."""
    found: list[str] = []
    if source := await async_get_stream_source(hass, entity_id):
        found.append(source)
    state = hass.states.get(entity_id)
    if state and (picture := state.attributes.get(ATTR_ENTITY_PICTURE)):
        try:
            found.append(get_url(hass) + picture.replace("/api/camera_proxy/", "/api/camera_proxy_stream/", 1))
        except NoURLAvailableError:
            LOGGER.debug("Home Assistant does not know its own address")
    if not found:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="no_stream", translation_placeholders={"camera": entity_id}
        )
    return found


async def media_address(hass: HomeAssistant, media: str | dict[str, Any], entity_id: str) -> str:
    """The address of something from the media browser, or one that was typed in."""
    media_id = media if isinstance(media, str) else media["media_content_id"]
    if media_source.is_media_source_id(media_id):
        media_id = (await media_source.async_resolve_media(hass, media_id, entity_id)).url
    # Relative addresses are Home Assistant's own and get a signature the host can use.
    return async_process_play_media_url(hass, media_id)
