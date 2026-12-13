"""The actions of the integration. They are aimed at the light of a wall."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_platform_entity_service
from homeassistant.helpers.typing import VolDictType

from .const import DOMAIN

SEVERITIES = ["info", "success", "warning", "error"]

ACTIONS: dict[str, VolDictType | None] = {
    "show_extension": {
        vol.Required("extension"): cv.string,
        vol.Optional("duration"): cv.positive_time_period,
        vol.Optional("options"): dict,
    },
    "hide_extension": None,
    "show_message": {
        vol.Required("message"): cv.string,
        vol.Optional("title"): cv.string,
        vol.Optional("severity", default="info"): vol.In(SEVERITIES),
    },
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Every action is the method of the light with the same name."""
    for name, schema in ACTIONS.items():
        async_register_platform_entity_service(
            hass, DOMAIN, name, entity_domain=LIGHT_DOMAIN, schema=schema, func=f"async_{name}"
        )
