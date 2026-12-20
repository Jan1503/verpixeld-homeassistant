"""Presets: extensions with settings, under a name."""

from typing import Any

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant

from .common import EXTENSION, LIGHT, PLAYER, act, settle, state
from .host import FakeHost

DEFAULTS = {
    "Flame Speed": 50,
    "Warmth": 0.5,
    "Seed": 0,
    "Logs": True,
    "Scene": "Stove",
    "Glow": "#FF8000",
    "Smoke": "#203040",
    "Shadow": "#80000000",
    "LogSize": 1,
    "FlameSize": 1,
}


async def start(hass: HomeAssistant, entry: MockConfigEntry) -> Any:
    """Open the form for a new one."""
    return await hass.config_entries.subentries.async_init((entry.entry_id, "preset"), context={"source": SOURCE_USER})


async def add(hass: HomeAssistant, entry: MockConfigEntry, name: str, **options: Any) -> Any:
    """Add one for the fireplace."""
    configure = hass.config_entries.subentries.async_configure
    flow = await start(hass, entry)
    form = await configure(flow["flow_id"], {"name": name, "extension": "Fireplace"})
    assert form["step_id"] == "options"
    assert [str(key) for key in form["data_schema"].schema] == [*list(DEFAULTS)[:8], "Caption", "LogSize", "FlameSize"]
    done = await configure(flow["flow_id"], DEFAULTS | {k.replace("_", " "): v for k, v in options.items()})
    await settle(hass)
    return done


async def test_add_and_use(hass: HomeAssistant, running: MockConfigEntry, host: FakeHost) -> None:
    """It stands in the list, in the media browser and can be shown like an extension."""
    done = await add(hass, running, "Evening fire", Flame_Speed=20.0, Scene="Camp", Caption="Hi")
    assert done["data"] == {"extension": "Fireplace", "options": {"FlameSpeed": 20, "Scene": "Camp", "Caption": "Hi"}}
    assert state(hass, EXTENSION).attributes["options"] == [
        "off",
        "Evening fire",
        "Dashboard: Overview",
        "Dashboard: Wall",
        "Aquarium",
        "Fireplace",
    ]

    expected = {"extension": "Fireplace", "config": done["data"]["options"], "title": "Evening fire"}
    await act(hass, "select.select_option", EXTENSION, option="Evening fire")
    assert host.told("/api/show") == expected
    host.tell()
    await settle(hass)
    assert state(hass, EXTENSION).state == "Evening fire"

    preset = next(iter(running.subentries))
    media = {"media_content_id": f"verpixeld:preset:{preset}", "media_content_type": "app"}
    await act(hass, "media_player.play_media", PLAYER, **media)
    assert host.told("/api/show") == expected
    await act(hass, "verpixeld.show_extension", LIGHT, extension="evening FIRE", options={"FlameSpeed": 5})
    assert host.told("/api/show")["config"] == {"FlameSpeed": 5, "Scene": "Camp", "Caption": "Hi"}


async def test_change(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """The form has the values from before; what is back at its default is forgotten."""
    await add(hass, running, "Evening fire", Flame_Speed=20, Caption="Hi")
    preset = next(iter(running.subentries))
    flow = await running.start_subentry_reconfigure_flow(hass, preset)
    defaults = {str(key): key.default() for key in flow["data_schema"].schema if str(key) != "Caption"}
    assert defaults == DEFAULTS | {"name": "Evening fire", "Flame Speed": 20}
    configure = hass.config_entries.subentries.async_configure
    taken = await configure(flow["flow_id"], DEFAULTS | {"name": "Aquarium"})
    assert taken["errors"] == {"name": "name_taken"}
    done = await configure(flow["flow_id"], DEFAULTS | {"name": "Night fire", "Logs": False})
    assert done["reason"] == "reconfigure_successful"
    await settle(hass)
    assert running.subentries[preset].title == "Night fire"
    assert running.subentries[preset].data["options"] == {"Logs": False}
    assert "Night fire" in state(hass, EXTENSION).attributes["options"]

    hass.config_entries.async_remove_subentry(running, preset)
    await settle(hass)
    assert "Night fire" not in state(hass, EXTENSION).attributes["options"]


async def test_names(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """Every name only once. Without settings there is no second form."""
    configure = hass.config_entries.subentries.async_configure
    flow = await start(hass, running)
    for name in ("fireplace", "off", " "):
        answer = await configure(flow["flow_id"], {"name": name, "extension": "Aquarium"})
        assert answer["errors"] == {"name": "name_taken"}
    done = await configure(flow["flow_id"], {"name": "Fish", "extension": "Aquarium"})
    assert done["data"] == {"extension": "Aquarium", "options": {}}


async def test_not_possible(hass: HomeAssistant, running: MockConfigEntry) -> None:
    """Without the host nobody knows the settings, and extensions can go."""
    await add(hass, running, "Evening fire")
    preset = next(iter(running.subentries))
    coordinator = running.runtime_data
    coordinator.extensions = coordinator.extensions[:1]
    assert (await running.start_subentry_reconfigure_flow(hass, preset))["reason"] == "extension_gone"
    assert await hass.config_entries.async_unload(running.entry_id)
    assert (await start(hass, running))["reason"] == "not_loaded"
    assert (await running.start_subentry_reconfigure_flow(hass, preset))["reason"] == "not_loaded"
