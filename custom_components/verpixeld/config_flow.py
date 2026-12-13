"""Setting up a host in the user interface."""

from __future__ import annotations

import json
import re
from typing import Any

import probatio as vol
from yarl import URL

from homeassistant.config_entries import (
    SOURCE_IGNORE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
)
from homeassistant.const import CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import BooleanSelector, TextSelector, TextSelectorConfig, TextSelectorType
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo

from .api import VerpixeldClient, VerpixeldConnectionError, VerpixeldError
from .const import DOMAIN, LOGGER, SUBENTRY_PRESET
from .presets import PresetFlow


def _form(values: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_URL, default=values.get(CONF_URL, vol.UNDEFINED)): TextSelector(
                TextSelectorConfig(type=TextSelectorType.URL)
            ),
            # The host makes its own certificate unless it is given one.
            vol.Required(CONF_VERIFY_SSL, default=values.get(CONF_VERIFY_SSL, False)): BooleanSelector(),
        }
    )


def _key(client: VerpixeldClient) -> str:
    """What the host is known by: its id, or its address if it is too old to have one."""
    return client.host.id or URL(client.url).authority


def _is_host_id(key: str | None) -> bool:
    return bool(key and re.fullmatch("[0-9a-f]{32}", key))


def _answers(entry: ConfigEntry) -> bool:
    """The host is reached under the address we have."""
    return entry.state is ConfigEntryState.LOADED and entry.runtime_data.last_update_success


class VerpixeldConfigFlow(ConfigFlow, domain=DOMAIN):
    """Asks for the address of the host."""

    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, Any] = {}

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        """What can be added to a host."""
        return {SUBENTRY_PRESET: PresetFlow}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A new host."""
        return await self._ask("user", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The host has another address now."""
        return await self._ask("reconfigure", user_input, dict(self._get_reconfigure_entry().data))

    async def async_step_mqtt(self, discovery_info: MqttServiceInfo) -> ConfigFlowResult:
        """A host that Home Assistant is connected to tells where it is."""
        try:
            told = json.loads(discovery_info.payload)
            key, address = str(told["id"]), str(told["url"])
        except (ValueError, KeyError, TypeError):
            return self.async_abort(reason="cannot_connect")
        if not _is_host_id(key):
            return self.async_abort(reason="cannot_connect")
        data = {CONF_URL: address, CONF_VERIFY_SSL: False}
        if (known := await self.async_set_unique_id(key)) and (known.source == SOURCE_IGNORE or _answers(known)):
            return self.async_abort(reason="already_configured")
        client, _ = await self._check(data)
        # What is told could be old, or about something else.
        if client is None or client.host.id != key:
            return self.async_abort(reason="cannot_connect")
        data[CONF_URL] = client.url
        self._abort_if_unique_id_configured(updates={CONF_URL: client.url})
        self._async_abort_entries_match({CONF_URL: client.url})
        self._found = data
        self.context["title_placeholders"] = {"name": URL(client.url).host or ""}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Nothing is set up without being asked for."""
        url = self._found[CONF_URL]
        if user_input is not None:
            return self.async_create_entry(title=f"verpixeld ({URL(url).host})", data=self._found)
        self._set_confirm_only()
        return self.async_show_form(step_id="confirm", description_placeholders={"url": url})

    async def _ask(self, step: str, user_input: dict[str, Any] | None, values: dict[str, Any]) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            values = user_input
            client, error = await self._check(user_input)
            if client is None:
                errors["base"] = error
            else:
                data = {**user_input, CONF_URL: client.url}
                if step == "reconfigure":
                    return await self._move(client, data)
                await self.async_set_unique_id(_key(client))
                self._abort_if_unique_id_configured(updates=data)
                # Set up before hosts had an id, and not asked since.
                self._async_abort_entries_match({CONF_URL: client.url})
                return self.async_create_entry(title=f"verpixeld ({URL(client.url).host})", data=data)
        return self.async_show_form(step_id=step, data_schema=_form(values), errors=errors)

    async def _move(self, client: VerpixeldClient, data: dict[str, Any]) -> ConfigFlowResult:
        entry, key = self._get_reconfigure_entry(), _key(client)
        if any(e.unique_id == key and e.entry_id != entry.entry_id for e in self._async_current_entries()):
            return self.async_abort(reason="already_configured")
        if _is_host_id(entry.unique_id) and entry.unique_id != key:
            return self.async_abort(reason="another_host")
        return self.async_update_reload_and_abort(entry, unique_id=key, data=data)

    async def _check(self, user_input: dict[str, Any]) -> tuple[VerpixeldClient | None, str]:
        """The host with the address to keep, or what is wrong with it."""
        text = user_input[CONF_URL].strip()
        try:
            url = URL(text if "://" in text else f"https://{text}")
            if url.scheme not in ("http", "https") or not url.host:
                return None, "invalid_url"
            client = VerpixeldClient(
                async_get_clientsession(self.hass, verify_ssl=user_input[CONF_VERIFY_SSL]), str(url.origin())
            )
            await client.find()
        except ValueError:
            return None, "invalid_url"
        except VerpixeldConnectionError as err:
            LOGGER.debug("%s: %s", text, err)
            return None, "cannot_connect"
        except VerpixeldError as err:
            LOGGER.debug("%s: %s", text, err)
            return None, "unknown"
        return client, ""
