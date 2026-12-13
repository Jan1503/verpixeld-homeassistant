"""A report for bug reports. It is put together from what is safe to share: no addresses, names or titles."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import VerpixeldConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: VerpixeldConfigEntry) -> dict[str, Any]:
    """State of the host and its walls."""
    coordinator = entry.runtime_data
    return {
        "host": {"version": coordinator.client.host.version, "api": coordinator.client.host.api},
        "last_update_success": coordinator.last_update_success,
        "stations": len(coordinator.stations),
        "extensions": len(coordinator.extensions),
        "presets": len(coordinator.presets),
        "walls": [
            {
                "online": wall.online,
                "size": [wall.width, wall.height],
                "fps": wall.fps,
                "memory_mb": wall.memory_mb,
                "light": {
                    "on": wall.light.on,
                    "brightness": wall.light.brightness,
                    "night_mode": wall.light.night_mode,
                },
                "player": {
                    "state": wall.media.state,
                    "audio": wall.media.audio,
                    "radio": wall.media.radio,
                    "seekable": wall.media.seekable,
                    "volume": wall.media.volume,
                },
                "events": coordinator.gets_events(wall.id),
                "extensions": sorted(wall.contents.values()),
                "show": wall.show.kind if wall.show else None,
                "layouts": len(coordinator.library(wall.id).layouts),
                "favorites": len(coordinator.library(wall.id).favorites),
            }
            for wall in coordinator.data.values()
        ],
    }
