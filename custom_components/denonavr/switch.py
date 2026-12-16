"""Switch entities for audio settings (tone control, tactile transducer)."""

from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from denonavr import DenonAVR

from . import DenonavrConfigEntry
from .audio_settings import TONE_CONTROL
from .const import CONF_USE_TELNET, DEFAULT_USE_TELNET
from .extra_settings import TACTILE_TRANSDUCER, TACTILE_TRANSDUCER_LEVEL, parse_extra
from .setting_entity import DenonSettingEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: DenonavrConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up switches."""
    if not config_entry.options.get(CONF_USE_TELNET, DEFAULT_USE_TELNET):
        return
    receiver = config_entry.runtime_data
    async_add_entities(
        [
            DenonToneControlSwitch(receiver, config_entry),
            DenonTactileTransducerSwitch(receiver, config_entry),
        ]
    )


class DenonToneControlSwitch(DenonSettingEntity, SwitchEntity):
    """Tone control: bass and treble only apply while it is on."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the switch."""
        super().__init__(receiver, config_entry, TONE_CONTROL, ("PS",))

    @property
    @override
    def is_on(self) -> bool | None:
        return self._value

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_send("PSTONE CTRL ON")

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send("PSTONE CTRL OFF")


class DenonTactileTransducerSwitch(DenonSettingEntity, SwitchEntity):
    """Tactile transducer on/off (CVTTR). The level is an attribute."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the switch."""
        super().__init__(receiver, config_entry, TACTILE_TRANSDUCER, ("CV",))
        self._level: float | None = None

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        parsed = parse_extra(event, parameter)
        if parsed is not None and parsed[0] == TACTILE_TRANSDUCER_LEVEL:
            if parsed[1] == self._level:
                return False
            self._level = parsed[1]
            return True
        return super()._handle_event(event, parameter)

    @property
    @override
    def is_on(self) -> bool | None:
        return self._value

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"level_db": self._level}

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_send("CVTTR ON")

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send("CVTTR OFF")
