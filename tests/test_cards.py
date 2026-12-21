"""The cards of the walls in the browser, and their pictures."""

from collections.abc import AsyncGenerator
import sys
from types import ModuleType
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.verpixeld.cards import CARDS_URL, async_setup_cards
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from .common import settle
from .host import FakeHost

PICTURE = "/api/verpixeld/card_picture"
ROOM = {"type": "custom:verpixeld-room", "area": "kitchen", "demo": True}


@pytest.fixture
async def web(hass: HomeAssistant) -> None:
    """Home Assistant can be asked over HTTP, before the integration is set up."""
    assert await async_setup_component(hass, "http", {})


@pytest.fixture
async def connected(hass: HomeAssistant, web: None, entry: MockConfigEntry) -> AsyncGenerator[MockConfigEntry]:
    """The host set up after the web server."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    yield entry
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_cards_are_served(connected: MockConfigEntry, hass_client: ClientSessionGenerator) -> None:
    """The browser gets the cards from the integration."""
    client = await hass_client()
    answer = await client.get(CARDS_URL)
    assert answer.status == 200
    text = await answer.text()
    assert "/api/verpixeld/card_picture" in text
    assert "customCards" in text


async def test_picture_of_a_card(
    connected: MockConfigEntry, host: FakeHost, hass_client: ClientSessionGenerator
) -> None:
    """The picture comes from the host, at the size asked for, within what a wall can have."""
    client = await hass_client()
    answer = await client.post(PICTURE, json={"card": ROOM, "width": 4000, "height": 64})
    assert answer.status == 200
    assert answer.content_type == "image/png"
    assert await answer.read() == b"\x89PNG card"
    assert host.told("/api/homeassistant/card-preview") == {"card": ROOM, "width": 512, "height": 64}
    # Without a size, and on the wall that is named.
    answer = await client.post(PICTURE, json={"card": {**ROOM, "wall": "Hallway"}, "width": True})
    assert answer.status == 200
    assert host.told("/api/homeassistant/card-preview")["width"] == 192


@pytest.mark.parametrize(
    ("asked", "status"),
    [
        ("no json", 400),
        ([1, 2], 400),
        ({"width": 64}, 400),
        ({"card": {"type": "custom:toaster"}}, 502),
        ({"card": ROOM, "wall": "attic"}, 503),
    ],
)
async def test_pictures_that_cannot_be(
    connected: MockConfigEntry, hass_client: ClientSessionGenerator, asked: Any, status: int
) -> None:
    """Every refusal says why."""
    client = await hass_client()
    if isinstance(asked, str):
        answer = await client.post(PICTURE, data=asked)
    else:
        answer = await client.post(PICTURE, json=asked)
    assert answer.status == status
    assert (await answer.json())["message"]


async def test_no_wall_without_a_host(
    hass: HomeAssistant, web: None, entry: MockConfigEntry, host: FakeHost, hass_client: ClientSessionGenerator
) -> None:
    """While no host is connected there is nobody to draw."""
    host.down = True
    await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    client = await hass_client()
    answer = await client.post(PICTURE, json={"card": ROOM})
    assert answer.status == 503


async def test_host_away(connected: MockConfigEntry, host: FakeHost, hass_client: ClientSessionGenerator) -> None:
    """A host that does not answer gives no picture."""
    host.down = True
    client = await hass_client()
    answer = await client.post(PICTURE, json={"card": ROOM})
    assert answer.status == 502


async def test_browsers_load_the_cards(hass: HomeAssistant, web: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """With a frontend every browser loads the cards, with the version so an update is loaded again."""
    loaded: list[str] = []
    frontend = ModuleType("homeassistant.components.frontend")
    frontend.add_extra_js_url = lambda _hass, url: loaded.append(url)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "homeassistant.components.frontend", frontend)
    hass.config.components.add("frontend")
    await async_setup_cards(hass)
    assert len(loaded) == 1
    assert loaded[0].startswith(CARDS_URL + "?v=")


async def test_no_web_server(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without HTTP there is nothing to serve."""
    monkeypatch.setattr(hass, "http", None, raising=False)
    await async_setup_cards(hass)
