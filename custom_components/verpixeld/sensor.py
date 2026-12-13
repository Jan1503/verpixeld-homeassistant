"""How a wall is doing."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls
from .models import Wall


@dataclass(frozen=True, kw_only=True)
class WallSensorDescription(SensorEntityDescription):
    """A sensor and where its value comes from."""

    value: Callable[[Wall], str | float | datetime | None]
    # What the host has to know.
    api: int = 0


def _content(wall: Wall) -> str | None:
    """What is on display, each extension once."""
    if show := wall.show:
        return show.title or show.name or show.kind
    return ", ".join(dict.fromkeys(wall.contents.values()))[:255] or None


SENSORS = (
    WallSensorDescription(key="content", translation_key="content", value=_content),
    WallSensorDescription(
        key="next_alarm",
        translation_key="next_alarm",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda wall: wall.alarm.next,
        api=2,
    ),
    WallSensorDescription(
        key="frame_rate",
        translation_key="frame_rate",
        native_unit_of_measurement="fps",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        suggested_display_precision=0,
        value=lambda wall: wall.fps,
    ),
    WallSensorDescription(
        key="memory",
        translation_key="memory",
        native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        suggested_display_precision=0,
        value=lambda wall: wall.memory_mb,
    ),
)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Sensors of every wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [WallSensor(c, wall, d) for d in SENSORS if c.can(d.api)])


class WallSensor(WallEntity, SensorEntity):
    """One value of a wall."""

    entity_description: WallSensorDescription

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str, description: WallSensorDescription) -> None:
        super().__init__(coordinator, wall_id, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | float | datetime | None:
        """Value as last read."""
        return self.entity_description.value(self.wall)
