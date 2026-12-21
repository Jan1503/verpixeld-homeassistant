"""The cards of the walls for dashboards of Home Assistant, and their pictures in the editor."""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path
from typing import Any

from aiohttp import web

from homeassistant.components.http import KEY_HASS, HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .coordinator import VerpixeldConfigEntry

CARDS_URL = "/verpixeld/verpixeld-cards.js"
CARDS_FILE = Path(__file__).parent / "frontend" / "verpixeld-cards.js"
# A picture larger than this would only be scaled down again.
MOST_PIXELS = 512


async def async_setup_cards(hass: HomeAssistant) -> None:
    """Serve the cards, load them in every browser, and answer for their pictures."""
    if getattr(hass, "http", None) is None:
        return
    await hass.http.async_register_static_paths([StaticPathConfig(CARDS_URL, str(CARDS_FILE), False)])
    hass.http.register_view(CardPictureView())
    if "frontend" in hass.config.components:
        from homeassistant.components.frontend import add_extra_js_url

        # The version makes browsers load the cards again after an update.
        version = (await async_get_integration(hass, DOMAIN)).version
        add_extra_js_url(hass, f"{CARDS_URL}?v={version}")


def _size(value: Any, otherwise: int) -> int:
    return max(8, min(MOST_PIXELS, value)) if isinstance(value, int) and not isinstance(value, bool) else otherwise


class CardPictureView(HomeAssistantView):
    """The picture of one card as a wall draws it; the card in the browser cannot reach the host itself."""

    url = "/api/verpixeld/card_picture"
    name = "api:verpixeld:card_picture"

    async def post(self, request: web.Request) -> web.Response:
        """A card, its size in pixels of the wall and optionally the wall: {card, width, height, wall}."""
        hass = request.app[KEY_HASS]
        try:
            asked = await request.json()
        except ValueError:
            return self.json_message("No JSON", HTTPStatus.BAD_REQUEST)
        if not isinstance(asked, dict) or not isinstance(card := asked.get("card"), dict):
            return self.json_message("A card is needed", HTTPStatus.BAD_REQUEST)
        entries: list[VerpixeldConfigEntry] = [
            e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED
        ]
        wanted = str(card.get("wall") or asked.get("wall") or "").casefold()
        found = [
            (entry.runtime_data, wall.id)
            for entry in entries
            for wall in (entry.runtime_data.data or {}).values()
            if not wanted or wanted in (wall.id.casefold(), wall.name.casefold())
        ]
        if not found:
            return self.json_message("No verpixeld wall is connected", HTTPStatus.SERVICE_UNAVAILABLE)
        coordinator, wall = found[0]
        picture = await coordinator.client.card_picture(
            wall, card, _size(asked.get("width"), 192), _size(asked.get("height"), 96)
        )
        if picture is None:
            return self.json_message("The wall cannot draw this card; is the host up to date?", HTTPStatus.BAD_GATEWAY)
        return web.Response(body=picture, content_type="image/png", headers={"Cache-Control": "no-store"})
