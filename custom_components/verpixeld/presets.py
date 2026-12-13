"""Presets: an extension with settings under a name of its own. They are subentries of the host."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import probatio as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigSubentryFlow, SubentryFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import OPTION_OFF, SUBENTRY_PRESET
from .models import Extension, Json, Parameter, ParameterKind

if TYPE_CHECKING:
    from .coordinator import VerpixeldCoordinator

CONF_EXTENSION = "extension"
CONF_OPTIONS = "options"

# A slider with more steps than this cannot be set exactly.
SLIDER_STEPS = 200


@dataclass(frozen=True, slots=True, kw_only=True)
class Preset:
    """What to show, and how."""

    name: str
    extension: str
    options: Json = field(default_factory=dict)
    # Empty for an extension as it comes.
    id: str = ""


def presets_of(entry: ConfigEntry) -> tuple[Preset, ...]:
    """Presets of a host by their names."""
    found = [
        Preset(id=s.subentry_id, name=s.title, extension=s.data[CONF_EXTENSION], options=dict(s.data[CONF_OPTIONS]))
        for s in entry.subentries.values()
        if s.subentry_type == SUBENTRY_PRESET
    ]
    return tuple(sorted(found, key=lambda p: p.name.casefold()))


class PresetFlow(ConfigSubentryFlow):
    """Asks for a name and an extension, then for its settings in a form made from what the host says about it."""

    def __init__(self) -> None:
        self._name = ""
        self._extension = Extension(name="")

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """A new preset."""
        if (coordinator := self._coordinator()) is None:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        if user_input is not None:
            self._name = user_input[CONF_NAME].strip()
            if self._is_taken(coordinator):
                errors[CONF_NAME] = "name_taken"
            else:
                self._extension = next(e for e in coordinator.extensions if e.name == user_input[CONF_EXTENSION])
                return await self.async_step_options()
        names = [e.name for e in coordinator.extensions]
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME): TextSelector(),
                vol.Required(CONF_EXTENSION): SelectSelector(
                    SelectSelectorConfig(options=names, mode=SelectSelectorMode.DROPDOWN)
                ),
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors
        )

    async def async_step_options(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """The settings of the extension."""
        if user_input is None and self._extension.parameters:
            return self.async_show_form(
                step_id="options",
                data_schema=vol.Schema(options_form(self._extension, {})),
                description_placeholders={"extension": self._extension.name},
            )
        data = {CONF_EXTENSION: self._extension.name, CONF_OPTIONS: options_from(self._extension, user_input or {})}
        return self.async_create_entry(title=self._name, data=data)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Another name or other settings. The extension stays."""
        if (coordinator := self._coordinator()) is None:
            return self.async_abort(reason="not_loaded")
        preset = self._get_reconfigure_subentry()
        extension = next((e for e in coordinator.extensions if e.name == preset.data[CONF_EXTENSION]), None)
        if extension is None:
            return self.async_abort(reason="extension_gone")
        errors: dict[str, str] = {}
        self._name = preset.title
        if user_input is not None:
            self._name = user_input.pop(CONF_NAME).strip()
            if self._is_taken(coordinator, preset.subentry_id):
                errors[CONF_NAME] = "name_taken"
            else:
                # Settings the form does not offer stay.
                offered = {p.name for p in extension.parameters}
                kept = {k: v for k, v in preset.data[CONF_OPTIONS].items() if k not in offered}
                options = kept | options_from(extension, user_input)
                return self.async_update_and_abort(
                    self._get_entry(), preset, title=self._name, data_updates={CONF_OPTIONS: options}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=self._name): TextSelector(),
                    **options_form(extension, dict(preset.data[CONF_OPTIONS])),
                }
            ),
            description_placeholders={"extension": extension.name},
            errors=errors,
        )

    def _coordinator(self) -> VerpixeldCoordinator | None:
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return None
        coordinator: VerpixeldCoordinator = entry.runtime_data
        return coordinator if coordinator.extensions else None

    def _is_taken(self, coordinator: VerpixeldCoordinator, own: str = "") -> bool:
        """Presets and extensions stand in one list."""
        taken = {OPTION_OFF, *(e.name.casefold() for e in coordinator.extensions)}
        taken |= {p.name.casefold() for p in coordinator.presets if p.id != own}
        return not self._name or self._name.casefold() in taken


def options_form(extension: Extension, values: Json) -> dict[Any, Any]:
    """One field for every parameter. Their names come from the host, so there are no translations."""
    form: dict[Any, Any] = {}
    for p in extension.parameters:
        value = values.get(p.name, p.default)
        if p.kind is ParameterKind.TEXT:
            # An empty text is left out by the form.
            form[vol.Optional(p.label, description={"suggested_value": value})] = _selector(p)
        else:
            form[vol.Required(p.label, default=vol.UNDEFINED if value is None else value)] = _selector(p)
    return form


def options_from(extension: Extension, form: dict[str, Any]) -> Json:
    """Only what differs from the default, so a preset follows when the extension gets better ones."""
    options: Json = {}
    for p in extension.parameters:
        value = form.get(p.label, "" if p.kind is ParameterKind.TEXT else p.default)
        if p.kind is ParameterKind.INTEGER and value is not None:
            value = int(value)
        if value != p.default and not (value == "" and p.default is None):
            options[p.name] = value
    return options


def _selector(p: Parameter) -> Any:
    match p.kind:
        case ParameterKind.SWITCH:
            return BooleanSelector()
        case ParameterKind.CHOICE:
            return SelectSelector(SelectSelectorConfig(options=list(p.choices), mode=SelectSelectorMode.DROPDOWN))
        case ParameterKind.COLOR:
            # A picker has no transparency (#AARRGGBB), so such a color is typed.
            plain = p.default is None or len(p.default) == 7
            return TextSelector(TextSelectorConfig(type=TextSelectorType.COLOR if plain else TextSelectorType.TEXT))
        case ParameterKind.TEXT:
            return TextSelector()
    whole = p.kind is ParameterKind.INTEGER
    config = NumberSelectorConfig(step=1 if whole else "any", mode=NumberSelectorMode.BOX)
    if p.minimum is not None:
        config["min"] = p.minimum
    if p.maximum is not None:
        config["max"] = p.maximum
    if whole and p.minimum is not None and p.maximum is not None and p.maximum - p.minimum <= SLIDER_STEPS:
        config["mode"] = NumberSelectorMode.SLIDER
    return NumberSelector(config)
