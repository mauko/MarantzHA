"""Select entities for Denon AVR receivers (Dirac filter, sound mode, settings)."""

from __future__ import annotations

import logging
from typing import Any, override

from homeassistant.components.select import SelectEntity
from homeassistant.const import CONF_HOST, CONF_MODEL, CONF_TYPE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from denonavr import DenonAVR
from denonavr.const import ALL_ZONES
from denonavr.exceptions import AvrCommandError, DenonAvrError

from . import DenonavrConfigEntry
from .audio_settings import DRC, DRC_CODES, DRC_OPTIONS
from .const import CONF_MANUFACTURER, CONF_USE_TELNET, DEFAULT_USE_TELNET, DOMAIN
from .dirac_slots import DiracSlotTracker
from .extra_settings import (
    HDMI_MONITOR,
    HDMI_MONITOR_CODES,
    HDMI_MONITOR_OPTIONS,
    MDAX,
    MDAX_CODES,
    MDAX_OPTIONS,
    SLEEP_CHOICES,
    SLEEP_TIMER,
    VIDEO_PROCESSING,
    VIDEO_PROCESSING_CODES,
    VIDEO_PROCESSING_OPTIONS,
    sleep_command,
    sleep_option,
)
from .sound_modes import SoundModeList, command_for
from .entity import DenonTelnetEntity
from .setting_entity import DenonSettingEntity, async_send

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: DenonavrConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up select entities.

    The Dirac filter is only reported over telnet, so the entity is only
    created when the integration uses telnet.
    """
    if not config_entry.options.get(CONF_USE_TELNET, DEFAULT_USE_TELNET):
        return
    receiver = config_entry.runtime_data
    async_add_entities(
        [
            DenonDiracFilterSelect(receiver, config_entry),
            DenonDimmerSelect(receiver, config_entry),
            DenonSpeakerPresetSelect(receiver, config_entry),
            DenonDrcSelect(receiver, config_entry),
            DenonSoundModeSelect(receiver, config_entry),
            DenonMdaxSelect(receiver, config_entry),
            DenonSleepTimerSelect(receiver, config_entry),
            DenonHdmiMonitorSelect(receiver, config_entry),
            DenonVideoProcessingSelect(receiver, config_entry),
        ]
    )


class DenonDiracFilterSelect(SelectEntity, RestoreEntity):
    """Active Dirac Live filter slot, labelled with the filter names."""

    _attr_has_entity_name = True
    _attr_translation_key = "dirac_filter"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_should_poll = False

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        device_id = config_entry.unique_id or config_entry.entry_id
        self._attr_unique_id = f"{device_id}-dirac_filter"
        # Same identifiers as the media player, so this lands on the same device.
        self._attr_device_info = DeviceInfo(
            configuration_url=f"http://{config_entry.data[CONF_HOST]}/",
            hw_version=config_entry.data[CONF_TYPE],
            identifiers={(DOMAIN, device_id)},
            manufacturer=config_entry.data[CONF_MANUFACTURER],
            model=config_entry.data[CONF_MODEL],
            name=receiver.name,
        )
        self._receiver = receiver
        self._slots = DiracSlotTracker()

    @property
    def _lib_value(self) -> str | None:
        return self._receiver.dirac.dirac_filter

    @property
    @override
    def available(self) -> bool:
        return self._receiver.telnet_connected and self._receiver.telnet_healthy

    @property
    @override
    def options(self) -> list[str]:
        return self._slots.options(self._lib_value)

    @property
    @override
    def current_option(self) -> str | None:
        return self._slots.option_for(self._lib_value)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {"active_slot": self._lib_value}
        attrs.update(self._slots.as_attributes())
        return attrs

    @override
    async def async_select_option(self, option: str) -> None:
        value = self._slots.lib_value_for(option)
        if value is None:
            raise HomeAssistantError(f"Unknown Dirac filter option: {option}")
        try:
            await self._receiver.dirac.async_dirac_filter(value)
        except (AvrCommandError, DenonAvrError) as err:
            raise HomeAssistantError(f"Could not set Dirac filter: {err}") from err
        # State is written when the receiver confirms with a PSDIRAC event.

    def _ps_callback(self, zone: str, event: str, parameter: str) -> None:
        """Write state when the active Dirac slot changes."""
        if zone not in (self._receiver.zone, ALL_ZONES):
            return
        if parameter.startswith("DIRAC"):
            self.async_write_ha_state()

    def _op_callback(self, zone: str, event: str, parameter: str) -> None:
        """Track slot names; write state at the end of each OPDLS block."""
        if self._slots.handle_op_parameter(parameter):
            self.async_write_ha_state()

    @override
    async def async_added_to_hass(self) -> None:
        """Restore known slot names and register telnet callbacks."""
        await super().async_added_to_hass()
        # The receiver has no known query for slot names, so keep the last ones
        # across HA restarts until the next OPDLS block arrives.
        if (last_state := await self.async_get_last_state()) is not None:
            self._slots.restore_from_attributes(dict(last_state.attributes))
        self._receiver.register_callback("PS", self._ps_callback)
        self._receiver.register_callback("OP", self._op_callback)

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Unregister telnet callbacks."""
        self._receiver.unregister_callback("PS", self._ps_callback)
        self._receiver.unregister_callback("OP", self._op_callback)


DIMMER_OPTIONS = ["Off", "Dark", "Dim", "Bright"]


class DenonDimmerSelect(DenonTelnetEntity, SelectEntity):
    """Front display brightness (DIM)."""

    _telnet_events = ("DIM",)
    _attr_entity_category = EntityCategory.CONFIG
    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, "dimmer")
        self._attr_options = list(DIMMER_OPTIONS)

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        return True

    @property
    @override
    def current_option(self) -> str | None:
        return self._receiver.dimmer

    @override
    async def async_select_option(self, option: str) -> None:
        try:
            await self._receiver.async_dimmer(option)
        except (AvrCommandError, DenonAvrError) as err:
            raise HomeAssistantError(f"Could not set dimmer: {err}") from err


class DenonSpeakerPresetSelect(DenonTelnetEntity, SelectEntity):
    """Speaker preset 1/2 (SPPR). Changes the active speaker setup."""

    _telnet_events = ("SP",)
    _attr_entity_category = EntityCategory.CONFIG
    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, "speaker_preset")
        self._attr_options = ["1", "2"]

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        return parameter.startswith("PR")

    @property
    @override
    def current_option(self) -> str | None:
        preset = self._receiver.speaker_preset
        return None if preset is None else str(preset)

    @override
    async def async_select_option(self, option: str) -> None:
        try:
            await self._receiver.async_speaker_preset(int(option))
        except (AvrCommandError, DenonAvrError, ValueError) as err:
            raise HomeAssistantError(f"Could not set speaker preset: {err}") from err


class DenonDrcSelect(DenonSettingEntity, SelectEntity):
    """Dynamic range compression (PSDRC)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, DRC, ("PS",))
        self._attr_options = list(DRC_OPTIONS.values())

    @property
    @override
    def current_option(self) -> str | None:
        return self._value

    @override
    async def async_select_option(self, option: str) -> None:
        await self._async_send(f"PSDRC {DRC_CODES[option]}")


class DenonSoundModeSelect(DenonTelnetEntity, SelectEntity, RestoreEntity):
    """Sound mode, limited to the modes the receiver offers for the current signal.

    The options come from the OPSMLALL list the receiver pushes after signal and
    input changes. Modes HA has no command for are shown but can't be selected.
    """

    _telnet_events = ("OP",)

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, "sound_mode")
        self._modes = SoundModeList()

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        return self._modes.handle_op_parameter(parameter)

    @property
    @override
    def options(self) -> list[str]:
        return self._modes.options

    @property
    @override
    def current_option(self) -> str | None:
        selected = self._modes.selected
        return selected.name if selected else None

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = self._modes.as_attributes()
        attrs["not_selectable"] = [
            name for name in self._modes.options if command_for(name) is None
        ]
        return attrs

    @override
    async def async_select_option(self, option: str) -> None:
        if (command := command_for(option)) is None:
            raise HomeAssistantError(
                f"Selecting {option} from Home Assistant isn't supported yet"
            )
        await async_send(self._receiver, command)
        # The receiver pushes a new OPSMLALL list with the new selection.

    @override
    async def async_added_to_hass(self) -> None:
        """Restore the last list; the receiver has no query for it."""
        await super().async_added_to_hass()
        if (last_state := await self.async_get_last_state()) is not None:
            self._modes.restore_from_attributes(dict(last_state.attributes))


class DenonMdaxSelect(DenonSettingEntity, SelectEntity):
    """M-DAX compressed audio restorer (PSMDAX)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, MDAX, ("PS",))
        self._attr_options = list(MDAX_OPTIONS.values())

    @property
    @override
    def current_option(self) -> str | None:
        return self._value

    @override
    async def async_select_option(self, option: str) -> None:
        await self._async_send(f"PSMDAX {MDAX_CODES[option]}")


class DenonSleepTimerSelect(DenonSettingEntity, SelectEntity):
    """Sleep timer (SLP). Shows the minutes left when the receiver reports them."""

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, SLEEP_TIMER, ("SLP",))

    @property
    @override
    def options(self) -> list[str]:
        options = [sleep_option(m) for m in SLEEP_CHOICES]
        if (current := self.current_option) is not None and current not in options:
            options.append(current)
        return options

    @property
    @override
    def current_option(self) -> str | None:
        return sleep_option(self._value)

    @override
    async def async_select_option(self, option: str) -> None:
        try:
            command = sleep_command(option)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        await self._async_send(command)


class DenonHdmiMonitorSelect(DenonSettingEntity, SelectEntity):
    """HDMI monitor output (VSMONI)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, HDMI_MONITOR, ("VS",))
        self._attr_options = list(HDMI_MONITOR_OPTIONS.values())

    @property
    @override
    def current_option(self) -> str | None:
        return self._value

    @override
    async def async_select_option(self, option: str) -> None:
        await self._async_send(f"VSMONI{HDMI_MONITOR_CODES[option]}")


class DenonVideoProcessingSelect(DenonSettingEntity, SelectEntity):
    """Video processing mode (VSVPM)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the entity."""
        super().__init__(receiver, config_entry, VIDEO_PROCESSING, ("VS",))
        self._attr_options = list(VIDEO_PROCESSING_OPTIONS.values())

    @property
    @override
    def current_option(self) -> str | None:
        return self._value

    @override
    async def async_select_option(self, option: str) -> None:
        await self._async_send(f"VSVPM{VIDEO_PROCESSING_CODES[option]}")
