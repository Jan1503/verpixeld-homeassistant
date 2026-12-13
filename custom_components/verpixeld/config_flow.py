"""Setting up a host in the user interface."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_URL, CONF_VERIFY_SSL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import BooleanSelector, TextSelector, TextSelectorConfig, TextSelectorType

from .api import VerpixeldClient, VerpixeldConnectionError, VerpixeldError
from .const import DOMAIN, LOGGER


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


class VerpixeldConfigFlow(ConfigFlow, domain=DOMAIN):
    """Asks for the address of the host."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A new host."""
        return await self._ask("user", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The host has another address now."""
        return await self._ask("reconfigure", user_input, dict(self._get_reconfigure_entry().data))

    async def _ask(self, step: str, user_input: dict[str, Any] | None, values: dict[str, Any]) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            values = user_input
            url, error = await self._check(user_input)
            if url is None:
                errors["base"] = error
            else:
                data = {**user_input, CONF_URL: url}
                key = URL(url).authority
                if step == "reconfigure":
                    entry = self._get_reconfigure_entry()
                    if any(e.unique_id == key and e.entry_id != entry.entry_id for e in self._async_current_entries()):
                        return self.async_abort(reason="already_configured")
                    return self.async_update_reload_and_abort(entry, unique_id=key, data=data)
                await self.async_set_unique_id(key)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=f"verpixeld ({URL(url).host})", data=data)
        return self.async_show_form(step_id=step, data_schema=_form(values), errors=errors)

    async def _check(self, user_input: dict[str, Any]) -> tuple[str | None, str]:
        """The address to keep, or what is wrong with it."""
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
        return client.url, ""
