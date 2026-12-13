"""What the tests share."""

from collections.abc import AsyncGenerator

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.verpixeld.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .host import ADDRESS, FakeHost


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant find custom_components."""


@pytest.fixture
def host(aioclient_mock: AiohttpClientMocker) -> FakeHost:
    """A host with one wall on which a radio station plays."""
    return FakeHost(aioclient_mock)


@pytest.fixture
def entry(hass: HomeAssistant, host: FakeHost) -> MockConfigEntry:
    """The host as it is remembered, not set up yet."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="host.test:5001", data={"url": ADDRESS, "verify_ssl": False}, title="verpixeld"
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def running(hass: HomeAssistant, entry: MockConfigEntry) -> AsyncGenerator[MockConfigEntry]:
    """The host set up, and taken down at the end."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    if entry.state is ConfigEntryState.LOADED:
        assert await hass.config_entries.async_unload(entry.entry_id)
