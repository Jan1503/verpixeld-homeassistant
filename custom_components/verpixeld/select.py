"""Layout of a wall, and an extension on top of it."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import part
from .const import OPTION_OFF
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Two lists per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [LayoutSelect(c, wall), ExtensionSelect(c, wall)])


class LayoutSelect(WallEntity, SelectEntity):
    """The saved layout on display."""

    _attr_translation_key = "layout"

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "layout")

    @property
    def options(self) -> list[str]:
        """Saved layouts."""
        return list(self.coordinator.library(self.wall_id).layouts)

    @property
    def current_option(self) -> str | None:
        """Unknown when what is on display was never saved."""
        return self.wall.layout if self.wall.layout in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Load a layout."""
        await self.tell(f"/api/layout/load/{part(option)}")


class ExtensionSelect(WallEntity, SelectEntity):
    """An extension over the whole wall."""

    _attr_translation_key = "extension"

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "extension")

    @property
    def options(self) -> list[str]:
        """Presets and all extensions of the host."""
        return [OPTION_OFF, *self.coordinator.shows_by_name]

    @property
    def current_option(self) -> str | None:
        """What was put there. A preset has its name as the title."""
        show = self.wall.show
        known = self.coordinator.shows_by_name
        return next((n for n in (show.title, show.name) if n in known), OPTION_OFF) if show else OPTION_OFF

    async def async_select_option(self, option: str) -> None:
        """Show it, or go back to the layout."""
        async with self.telling():
            if option == OPTION_OFF:
                await self.coordinator.shows.hide(self.wall_id)
            else:
                await self.coordinator.shows.extension(self.wall_id, self.coordinator.find_show(option))
