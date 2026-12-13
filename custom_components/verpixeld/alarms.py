"""Setting an alarm of the radio alarm clock."""

from __future__ import annotations

from datetime import time, timedelta
from typing import Any

from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN
from .coordinator import VerpixeldCoordinator
from .models import Json

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DEFAULT_NAME = "Home Assistant"


async def async_set_alarm(
    coordinator: VerpixeldCoordinator,
    wall: str,
    *,
    time: time,  # noqa: A002 - the field of the action
    name: str = DEFAULT_NAME,
    enabled: bool = True,
    days: list[str] | None = None,
    station: str | None = None,
    volume: int | None = None,
    fade: timedelta | None = None,
) -> None:
    """Change the alarm with this name, or add it. What is left out stays as it is."""
    alarms: list[Json] = (await coordinator.client.get("/api/alarms", wall)).get("alarms") or []
    # A new one rings once: the host takes no days for that.
    alarm: Json = {"days": 0}
    alarm |= next((a for a in alarms if str(a.get("label") or "").casefold() == name.casefold()), {})
    change: dict[str, Any] = {"label": name, "enabled": enabled, "hour": time.hour, "minute": time.minute}
    if days is not None:
        change["days"] = sum(1 << DAYS.index(day) for day in set(days))
    if station is not None:
        change["stationId"] = _station(coordinator, station)
    if volume is not None:
        change["volume"] = volume
    if fade is not None:
        change["fadeMinutes"] = round(fade.total_seconds() / 60)
    await coordinator.client.post("/api/alarms", wall, {k: v for k, v in (alarm | change).items() if k != "next"})


def _station(coordinator: VerpixeldCoordinator, name: str) -> str:
    for station in coordinator.stations:
        if station.name.casefold() == name.strip().casefold():
            return station.id
    raise ServiceValidationError(
        translation_domain=DOMAIN, translation_key="unknown_station", translation_placeholders={"name": name}
    )
