"""A wall as a lamp, and the actions that belong to a wall."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .alarms import async_set_alarm
from .api import part
from .const import DASHBOARD_EXTENSION, DOMAIN
from .coordinator import VerpixeldConfigEntry, VerpixeldCoordinator
from .entity import WallEntity, add_walls
from .models import OLD_SHOW_CANVAS, SHOW_CANVAS, Json
from .presets import Preset
from .sources import camera_addresses, media_address

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant, entry: VerpixeldConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One lamp per wall."""
    add_walls(entry, async_add_entities, lambda c, wall: [WallLight(c, wall)])


class WallLight(WallEntity, LightEntity):
    """The wall itself."""

    _attr_name = None
    _attr_translation_key = "wall"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    def __init__(self, coordinator: VerpixeldCoordinator, wall_id: str) -> None:
        super().__init__(coordinator, wall_id, "light")

    @property
    def is_on(self) -> bool:
        """Dark means off; the host keeps running either way."""
        return self.wall.light.on

    @property
    def brightness(self) -> int:
        """1 to 100 at the host, 1 to 255 here."""
        return max(1, round(self.wall.light.brightness * 255 / 100))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on, with the last brightness unless one is given."""
        change: Json = {"on": True}
        if (level := kwargs.get(ATTR_BRIGHTNESS)) is not None:
            change["brightness"] = max(1, round(level * 100 / 255))
        await self._change(change)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self._change({"on": False})

    async def _change(self, change: Json) -> None:
        await self.tell_host(f"/api/walls/{part(self.wall_id)}/light", change)

    # Actions, see services.py

    async def async_show_extension(
        self, extension: str, duration: timedelta | None = None, options: Json | None = None
    ) -> None:
        """An extension over the layout, for a while or until further notice."""
        preset = self.coordinator.find_show(extension)
        async with self.telling():
            await self.coordinator.shows.extension(self.wall_id, preset, options, duration)

    async def async_show_dashboard(
        self, dashboard: str, view: str = "", interval: int | None = None, duration: timedelta | None = None
    ) -> None:
        """A dashboard of Home Assistant over the layout."""
        self.needs(3)
        async with self.telling():
            preset = self.coordinator.dashboard(dashboard, view)
            options = None if interval is None else {"SecondsPerPage": interval}
            await self.coordinator.shows.extension(self.wall_id, preset, options, duration)

    async def async_show_entities(
        self, entities: list[str], graphs: bool, title: str = "", duration: timedelta | None = None
    ) -> None:
        """States over the layout, arranged by the host."""
        self.needs(3)
        options: Json = {"Entities": ", ".join(entities), "Title": title, "ShowGraphs": graphs}
        preset = Preset(id="entities", name=title or "Home Assistant", extension=DASHBOARD_EXTENSION, options=options)
        async with self.telling():
            await self.coordinator.shows.extension(self.wall_id, preset, duration=duration)

    async def async_show_camera(self, camera: str, title: str | None = None, duration: timedelta | None = None) -> None:
        """A camera over the layout."""
        self.needs(1)
        addresses = await camera_addresses(self.hass, camera)
        if title is None and (state := self.hass.states.get(camera)):
            title = state.name
        async with self.telling():
            await self.coordinator.shows.camera(self.wall_id, addresses, title, duration)

    async def async_show_image(
        self, image: str | Json, title: str | None = None, duration: timedelta | None = None
    ) -> None:
        """A picture over the layout."""
        self.needs(1)
        address = await media_address(self.hass, image, self.entity_id)
        async with self.telling():
            await self.coordinator.shows.image(self.wall_id, address, title, duration)

    async def async_hide_extension(self) -> None:
        """Back to the layout."""
        async with self.telling():
            await self.coordinator.shows.hide(self.wall_id)

    async def async_call_method(
        self, method: str, extension: str | None = None, arguments: list[Any] | None = None
    ) -> None:
        """Something an extension offers to do, like the next picture."""
        canvas = self._canvas_of(extension)
        await self.tell(f"/api/layout/invoke/{part(canvas)}", {"methodName": method, "args": arguments or []})

    def _canvas_of(self, extension: str | None) -> str:
        """Where an extension runs: on top, or in the layout. Without a name there must be only one."""
        wall = self.wall
        running = [(canvas, name) for canvas, name in wall.contents.items()]
        if wall.show and wall.show.name:
            own = SHOW_CANVAS if self.coordinator.client.host.api else OLD_SHOW_CANVAS
            running.insert(0, (own, wall.show.name))
            if extension is None:
                return own
        wanted = (extension or "").strip().casefold()
        found = [canvas for canvas, name in running if not wanted or name.casefold() == wanted]
        if not found or (extension is None and len(found) > 1):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="not_running",
                translation_placeholders={"running": ", ".join(name for _, name in running) or "-"},
            )
        return found[0]

    async def async_set_alarm(self, **alarm: Any) -> None:
        """An alarm of the radio alarm clock."""
        self.needs(2)
        async with self.telling():
            await async_set_alarm(self.coordinator, self.wall_id, **alarm)

    async def async_show_message(
        self, message: str, title: str | None = None, severity: str = "info", duration: timedelta | None = None
    ) -> None:
        """A toast on the wall."""
        body: Json = {"message": message, "title": title or "Home Assistant", "severity": severity}
        if duration:
            self.needs(2)
            body["seconds"] = duration.total_seconds()
        await self.tell("/api/homeassistant/toast", body)
