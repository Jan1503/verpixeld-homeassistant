"""What all entities of a wall have in common."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from typing import Any

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import VerpixeldConnectionError, VerpixeldError, VerpixeldNotFoundError
from .const import DOMAIN
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator, device_key
from .models import Json, Wall


class WallEntity(CoordinatorEntity[VerpixeldCoordinator]):
    """Something of one wall."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str, key: str) -> None:
        super().__init__(coordinator)
        self.wall_id = wall_id
        self._last = wall = coordinator.data[wall_id]
        device = device_key(coordinator.config_entry, wall_id)
        self._attr_unique_id = f"{device}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device)},
            name=f"verpixeld {wall.name}",
            manufacturer="verpixeld",
            model=_model(coordinator.hass.config.language, wall.width, wall.height),
            sw_version=coordinator.client.host.version,
            configuration_url=coordinator.client.wall_url(wall_id),
        )

    @property
    def wall(self) -> Wall:
        """The wall as last seen, also when it was removed: Home Assistant asks unavailable entities too."""
        self._last = self.coordinator.data.get(self.wall_id, self._last)
        return self._last

    @property
    def available(self) -> bool:
        """The host answers and the wall runs."""
        wall = self.coordinator.data.get(self.wall_id)
        return super().available and wall is not None and wall.online

    def needs(self, api: int) -> None:
        """Refuse what this host cannot do yet."""
        if not self.coordinator.can(api):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="needs_update")

    @asynccontextmanager
    async def telling(self) -> AsyncIterator[None]:
        """Around requests that change something: refusals in the words of the user, then the result at once."""
        try:
            yield
        except VerpixeldError as err:
            raise refusal(err) from err
        finally:
            await self.coordinator.async_told(self.wall_id)

    async def tell(self, path: str, body: Json | None = None, **options: Any) -> None:
        """Change something on this wall."""
        async with self.telling():
            await self.coordinator.client.post(path, self.wall_id, body, **options)

    async def tell_host(self, path: str, body: Json | None = None) -> None:
        """Change something at the host."""
        async with self.telling():
            await self.coordinator.client.post(path, None, body)


def refusal(err: VerpixeldError) -> HomeAssistantError:
    """What went wrong at the host, for the user."""
    match err:
        case VerpixeldNotFoundError():
            key = "host_too_old"
        case VerpixeldConnectionError():
            key = "not_reached"
        case _:
            key = "refused"
    return HomeAssistantError(
        translation_domain=DOMAIN, translation_key=key, translation_placeholders={"reason": str(err)}
    )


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
        known.clear()
        known.update(coordinator.data)
        if new:
            async_add_entities(entity for wall in new for entity in make(coordinator, wall))

    update()
    entry.async_on_unload(coordinator.async_add_listener(update))


def _model(language: str, width: int | None, height: int | None) -> str:
    """The kind of device in the language of Home Assistant, which has no translations for models."""
    kind = "LED-Wand" if language.startswith("de") else "LED wall"
    return f"{kind} {width} x {height}" if width else kind
