"""What all entities of a wall have in common."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator, Wall


class WallEntity(CoordinatorEntity[VerpixeldCoordinator]):
    """Something of one wall."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str, key: str) -> None:
        super().__init__(coordinator)
        self.wall_id = wall_id
        self._last = wall = coordinator.data[wall_id]
        device = f"{coordinator.config_entry.entry_id}_{wall_id}"
        self._attr_unique_id = f"{device}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device)},
            name=f"verpixeld {wall.name}",
            manufacturer="verpixeld",
            model=f"LED wall {wall.info['width']} x {wall.info['height']}" if wall.info.get("width") else "LED wall",
            configuration_url=coordinator.client.wall_url(wall_id),
        )

    @property
    def wall(self) -> Wall:
        """The wall as last seen, also when it was removed: Home Assistant asks unavailable entities too."""
        self._last = (self.coordinator.data or {}).get(self.wall_id, self._last)
        return self._last

    @property
    def available(self) -> bool:
        """The host answers and the wall runs."""
        wall = (self.coordinator.data or {}).get(self.wall_id)
        return super().available and wall is not None and wall.online


@callback
def add_walls(
    entry: VerpixeldConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    make: Callable[[VerpixeldCoordinator, str], Iterable[Entity]],
) -> None:
    """Entities for every wall, and for those that are added later."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def update() -> None:
        new = [wall for wall in coordinator.data if wall not in known]
        # A wall that was removed stays known: its entities are still there and wait for it.
        known.update(new)
        if new:
            async_add_entities(entity for wall in new for entity in make(coordinator, wall))

    update()
    entry.async_on_unload(coordinator.async_add_listener(update))
