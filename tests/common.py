"""Short ways to do what most tests do."""

from datetime import timedelta
from typing import Any

from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util

LIGHT = "light.verpixeld_hallway"
PLAYER = "media_player.verpixeld_hallway_player"
LAYOUT = "select.verpixeld_hallway_layout"
EXTENSION = "select.verpixeld_hallway_extension"


def state(hass: HomeAssistant, entity_id: str) -> State:
    """State of an entity that has to be there."""
    found = hass.states.get(entity_id)
    assert found, f"{entity_id} is missing; there are {sorted(hass.states.async_entity_ids())}"
    return found


async def act(hass: HomeAssistant, action: str, entity_id: str, **data: Any) -> None:
    """Run an action on an entity."""
    domain, _, name = action.partition(".")
    await hass.services.async_call(domain, name, {"entity_id": entity_id, **data}, blocking=True)
    await hass.async_block_till_done()


async def later(hass: HomeAssistant, **time: float) -> None:
    """Let time pass, counted from the start of the test."""
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(**time))
    await hass.async_block_till_done(wait_background_tasks=True)
