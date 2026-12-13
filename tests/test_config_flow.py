"""Setting up a host and moving it."""

import json
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.verpixeld.const import DOMAIN
from homeassistant.config_entries import SOURCE_MQTT, SOURCE_USER, ConfigEntryState, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo

from .host import ADDRESS, FakeHost


async def add(hass: HomeAssistant, url: str) -> ConfigFlowResult:
    """Fill in the form."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert flow["type"] is FlowResultType.FORM
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"url": url, "verify_ssl": False})
    await hass.async_block_till_done()
    return done


async def test_add(hass: HomeAssistant, host: FakeHost) -> None:
    """Address without https, then the same host again."""
    assert (await add(hass, "host.test:5001/"))["type"] is FlowResultType.CREATE_ENTRY
    again = await add(hass, ADDRESS)
    assert (again["type"], again["reason"]) == (FlowResultType.ABORT, "already_configured")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.data["url"] == ADDRESS
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("url", "refusal", "error"),
    [
        ("ftp://host.test", None, "invalid_url"),
        ("https://host.test:abc", None, "invalid_url"),
        ("host.test", "broken", "unknown"),
        ("host.test", "down", "cannot_connect"),
    ],
)
async def test_add_fails(hass: HomeAssistant, host: FakeHost, url: str, refusal: str | None, error: str) -> None:
    """The form says what is wrong and works afterwards."""
    if refusal == "down":
        host.down = True
    elif refusal:
        host.refuse["/api/walls"] = 500
    failed = await add(hass, url)
    assert failed["errors"] == {"base": error}
    host.down = False
    host.refuse.clear()
    done = await hass.config_entries.flow.async_configure(failed["flow_id"], {"url": ADDRESS, "verify_ssl": False})
    assert done["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(done["result"].entry_id)


async def test_move(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """The host has another address."""
    flow = await running.start_reconfigure_flow(hass)
    done = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"url": "https://moved.test:5001", "verify_ssl": False}
    )
    await hass.async_block_till_done()
    assert done["reason"] == "reconfigure_successful"
    assert running.data["url"] == "https://moved.test:5001"


async def test_move_to_known(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """Two entries for one host would fight."""
    other = MockConfigEntry(domain=DOMAIN, unique_id="moved.test:5001", data={"url": "https://moved.test:5001"})
    other.add_to_hass(hass)
    flow = await other.start_reconfigure_flow(hass)
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"url": ADDRESS, "verify_ssl": False})
    assert done["reason"] == "already_configured"


async def test_move_to_another(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """A known host does not turn into a different one."""
    host.id = "f" * 32
    flow = await running.start_reconfigure_flow(hass)
    done = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"url": "https://moved.test:5001", "verify_ssl": False}
    )
    assert done["reason"] == "another_host"


async def test_add_moved(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """Adding a known host at its new address moves the entry there."""
    done = await add(hass, "https://moved.test:5001")
    assert done["reason"] == "already_configured"
    assert running.data["url"] == "https://moved.test:5001"


async def test_old_host(hass: HomeAssistant, host: FakeHost) -> None:
    """Without an id it is known by its address."""
    host.api = 0
    done = await add(hass, ADDRESS)
    assert done["result"].unique_id == "host.test:5001"
    assert await hass.config_entries.async_unload(done["result"].entry_id)


async def tell(hass: HomeAssistant, **message: Any) -> ConfigFlowResult:
    """The host tells over MQTT where it is."""
    info = MqttServiceInfo(
        topic="verpixeld/host/x",
        payload=json.dumps(message) if message else "",
        qos=0,
        retain=True,
        subscribed_topic="verpixeld/host/+",
        timestamp=0,
    )
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_MQTT}, data=info)
    await hass.async_block_till_done()
    return flow


async def test_found(hass: HomeAssistant, host: FakeHost) -> None:
    """Offered, and set up when the user wants it."""
    flow = await tell(hass, id=host.id, url=ADDRESS + "/")
    assert (flow["type"], flow["step_id"]) == (FlowResultType.FORM, "confirm")
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    assert done["type"] is FlowResultType.CREATE_ENTRY
    entry = done["result"]
    assert (entry.unique_id, entry.data["url"]) == (host.id, ADDRESS)
    assert (await tell(hass, id=host.id, url="https://moved.test:5001"))["reason"] == "already_configured"
    assert entry.data["url"] == ADDRESS
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_found_at_another_address(hass: HomeAssistant, host: FakeHost) -> None:
    """An entry that does not get through takes the new address."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=host.id, data={"url": "https://old.test:5001"})
    entry.add_to_hass(hass)
    host.down = True
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert (await tell(hass, id=host.id, url=ADDRESS))["reason"] == "cannot_connect"
    host.down = False
    assert (await tell(hass, id=host.id, url=ADDRESS))["reason"] == "already_configured"
    assert (entry.data["url"], entry.state) == (ADDRESS, ConfigEntryState.LOADED)
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    "message", [{}, {"id": "x", "url": ADDRESS}, {"id": "a" * 32}, {"id": "f" * 32, "url": ADDRESS}]
)
async def test_found_nonsense(hass: HomeAssistant, host: FakeHost, message: dict[str, Any]) -> None:
    """Anybody can write to a topic."""
    assert (await tell(hass, **message))["reason"] == "cannot_connect"
