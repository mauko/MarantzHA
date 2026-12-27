"""Sensors for Denon AVR receivers: input signal and sound status (telnet)."""

import logging
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfFrequency, UnitOfTime
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from denonavr import DenonAVR
from denonavr.const import ALL_ZONES
from denonavr.exceptions import DenonAvrError

from . import DenonavrConfigEntry
from .audio_settings import (
    ACTIVE_SPEAKERS,
    AUTO_LIP_SYNC_VALUE,
    CHANNEL_QUERIES,
    INPUT_CHANNELS,
    count_playing,
    count_set_up,
)
from .av_status import (
    DECODED_MODE,
    INITIAL_QUERIES,
    INPUT_FORMAT,
    INPUT_SIGNAL,
    SAMPLE_RATE,
    SIGNAL_CODES,
    SMART_SELECT_GROUP,
    parse_status,
    signal_name,
)
from .const import CONF_USE_TELNET, DEFAULT_USE_TELNET
from .entity import DenonTelnetEntity
from .extra_settings import HDMI_RESOLUTION
from .firmware import DenonFirmwareSensor
from .setting_entity import DenonSettingEntity
from .speaker_sensor import SpeakerHub
from .speakers import SPEAKER_CONFIG_QUERY, SPEAKER_QUERY
from .video_status import (
    COLORIMETRY,
    GAMING_FLAGS,
    INPUT_COLOR_SPACE,
    INPUT_FRL,
    INPUT_HDR,
    INPUT_PIXEL_DEPTH,
    INPUT_RESOLUTION,
    OUTPUT_COLOR_SPACE,
    OUTPUT_FRL,
    OUTPUT_HDR,
    OUTPUT_PIXEL_DEPTH,
    OUTPUT_RESOLUTION,
    VIDEO_QUERIES,
    parse_video,
)

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: DenonavrConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors (telnet only: the values are pushed as events)."""
    receiver = config_entry.runtime_data
    # The firmware version comes from the HEOS device, not telnet.
    async_add_entities([DenonFirmwareSensor(receiver, config_entry)])
    if not config_entry.options.get(CONF_USE_TELNET, DEFAULT_USE_TELNET):
        return
    async_add_entities(
        [
            DenonStatusSensor(receiver, config_entry, INPUT_FORMAT),
            DenonStatusSensor(receiver, config_entry, DECODED_MODE),
            DenonSignalSensor(receiver, config_entry),
            DenonSampleRateSensor(receiver, config_entry),
            DenonStatusSensor(receiver, config_entry, SMART_SELECT_GROUP),
            DenonSoundModeRawSensor(receiver, config_entry),
            DenonAudioDelaySensor(receiver, config_entry),
            DenonInputSourceSensor(receiver, config_entry),
            DenonChannelMapSensor(receiver, config_entry, ACTIVE_SPEAKERS),
            DenonChannelMapSensor(receiver, config_entry, INPUT_CHANNELS),
            DenonLipSyncValueSensor(receiver, config_entry),
            DenonVideoSensor(receiver, config_entry, INPUT_RESOLUTION),
            DenonVideoSensor(receiver, config_entry, OUTPUT_RESOLUTION),
            DenonVideoSensor(receiver, config_entry, INPUT_HDR),
            DenonVideoSensor(receiver, config_entry, OUTPUT_HDR),
            DenonVideoSensor(receiver, config_entry, INPUT_FRL, diagnostic=True),
            DenonVideoSensor(receiver, config_entry, OUTPUT_FRL, diagnostic=True),
            DenonVideoSensor(receiver, config_entry, INPUT_COLOR_SPACE),
            DenonVideoSensor(receiver, config_entry, OUTPUT_COLOR_SPACE),
            DenonVideoSensor(receiver, config_entry, INPUT_PIXEL_DEPTH),
            DenonVideoSensor(receiver, config_entry, OUTPUT_PIXEL_DEPTH),
            DenonVideoSensor(receiver, config_entry, COLORIMETRY, diagnostic=True),
            DenonVideoSensor(receiver, config_entry, GAMING_FLAGS, diagnostic=True),
            DenonHdmiResolutionSettingSensor(receiver, config_entry),
        ]
    )

    video = VideoInfoRefresher(hass, receiver)
    video.async_start()
    config_entry.async_on_unload(video.async_stop)

    hub = SpeakerHub(hass, receiver, config_entry, async_add_entities)
    hub.async_start()

    async def _initial_queries() -> None:
        # Read-only "?" queries over the integration's own telnet connection.
        if not receiver.telnet_connected:
            return
        try:
            await receiver.async_send_telnet_commands(*INITIAL_QUERIES)
            await receiver.async_send_telnet_commands(*VIDEO_QUERIES)
            await receiver.async_send_telnet_commands(*CHANNEL_QUERIES)
            # Speaker delays/distances are only pushed when they change, so
            # ask once. The answer lists every channel, configured or not.
            # The speaker config tells how many subwoofers there are (the
            # SSSDE answer lists all four sub outputs).
            await receiver.async_send_telnet_commands(SPEAKER_CONFIG_QUERY)
            hub.expect_query()
            await receiver.async_send_telnet_commands(SPEAKER_QUERY)
        except DenonAvrError as err:
            _LOGGER.debug("Initial signal queries failed: %s", err)

    config_entry.async_create_background_task(
        hass, _initial_queries(), "denonavr signal queries"
    )


class DenonStatusSensor(DenonTelnetEntity, SensorEntity):
    """Text sensor fed by one kind of status line (SYSDA, SYSMI, SSSMG ...)."""

    _telnet_events = ("SY", "SS")

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry, key: str) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, key)
        self._key = key
        self._value: Any = None

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        parsed = parse_status(event, parameter)
        if parsed is None or parsed[0] != self._key:
            return False
        if parsed[1] == self._value:
            return False
        self._value = parsed[1]
        return True

    @property
    @override
    def native_value(self) -> Any:
        return self._value


class DenonSignalSensor(DenonStatusSensor):
    """Incoming signal type, from the SSINFAISSIG code."""

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, INPUT_SIGNAL)
        self._input_format: str | None = None

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        parsed = parse_status(event, parameter)
        if parsed is not None and parsed[0] == INPUT_FORMAT:
            # Fallback name for codes that aren't mapped yet.
            if parsed[1] == self._input_format:
                return False
            self._input_format = parsed[1]
            return self._value is not None and self._value not in SIGNAL_CODES
        return super()._handle_event(event, parameter)

    @property
    @override
    def native_value(self) -> str | None:
        return signal_name(self._value, self._input_format)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"code": self._value}


class DenonSampleRateSensor(DenonStatusSensor):
    """Input sample rate in kHz (unknown when there is no signal)."""

    _attr_device_class = SensorDeviceClass.FREQUENCY
    _attr_native_unit_of_measurement = UnitOfFrequency.KILOHERTZ
    _attr_suggested_display_precision = 1

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, SAMPLE_RATE)


class DenonSoundModeRawSensor(DenonTelnetEntity, SensorEntity):
    """Sound mode as the receiver reports it (MS...)."""

    _telnet_events = ("MS",)

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, "sound_mode_raw")

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        return True

    @property
    @override
    def native_value(self) -> str | None:
        return self._receiver.sound_mode_raw


class DenonAudioDelaySensor(DenonTelnetEntity, SensorEntity):
    """Audio delay (lip sync) in ms. Stored per input on the receiver."""

    _telnet_events = ("PS",)
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, "audio_delay")

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        return parameter.startswith("DELAY")

    @property
    @override
    def native_value(self) -> int | None:
        return self._receiver.delay


class DenonInputSourceSensor(DenonTelnetEntity, SensorEntity):
    """Selected input, e.g. "APPLE TV" (same as the media player's source).

    A sensor of its own so it shows in history, logbook and the device page
    and is easy to use in automations.
    """

    _telnet_events = ("SI",)

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, "input_source")

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        return True

    @property
    @override
    def native_value(self) -> str | None:
        return self._receiver.input_func


class DenonChannelMapSensor(DenonSettingEntity, SensorEntity):
    """How many speakers play (OPINFASP) or input channels are present (OPINFINS).

    The receiver sends one digit per channel (0 = none, 1 = idle, 2 = active);
    the raw pattern is kept as an attribute.
    """

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, receiver: DenonAVR, config_entry: DenonavrConfigEntry, key: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, key, ("OP",))

    @property
    @override
    def native_value(self) -> int | None:
        return None if self._value is None else count_playing(self._value)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        if self._value is None:
            return {}
        return {"pattern": self._value, "channels_available": count_set_up(self._value)}


class DenonLipSyncValueSensor(DenonSettingEntity, SensorEntity):
    """Auto lip sync value the receiver reports (OPALSVAL)."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, AUTO_LIP_SYNC_VALUE, ("OP",))

    @property
    @override
    def native_value(self) -> int | None:
        return self._value


class DenonHdmiResolutionSettingSensor(DenonSettingEntity, SensorEntity):
    """HDMI output resolution setting for the current input (VSSCH)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, receiver: DenonAVR, config_entry: DenonavrConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, HDMI_RESOLUTION, ("VS",))

    @property
    @override
    def native_value(self) -> str | None:
        return self._value


class DenonVideoSensor(DenonTelnetEntity, SensorEntity):
    """Video signal info: resolution, HDR, colour space, pixel depth, HDMI link."""

    _telnet_events = ("SS",)

    def __init__(
        self,
        receiver: DenonAVR,
        config_entry: DenonavrConfigEntry,
        key: str,
        diagnostic: bool = False,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, key)
        self._key = key
        self._value: str | None = None
        if diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        found, value = parse_video(event, parameter, self._key)
        if not found or value == self._value:
            return False
        self._value = value
        return True

    @property
    @override
    def native_value(self) -> str | None:
        return self._value


class VideoInfoRefresher:
    """Re-asks the video info and channel maps after an input or signal change.

    The receiver pushes SSINFSIG lines on signal changes, but not always all
    of them (the resolution was missing from a push), so after a change of
    input, power or audio signal the read-only queries are sent again, once
    the burst of lines has settled. The same goes for the channel maps
    (OPINFASP/OPINFINS): after switching to NET they were pushed while the
    stream hadn't started (all idle) and not again when it began playing,
    which only showed up as a new sample rate (SSINFAISFSV).
    """

    DELAY = 3.0

    def __init__(self, hass: HomeAssistant, receiver: DenonAVR) -> None:
        """Initialize."""
        self._hass = hass
        self._receiver = receiver
        self._cancel: CALLBACK_TYPE | None = None

    @callback
    def async_start(self) -> None:
        """Listen for the changes."""
        for event in ("SI", "PW", "SS"):
            self._receiver.register_callback(event, self._telnet_callback)

    @callback
    def async_stop(self) -> None:
        """Stop listening."""
        for event in ("SI", "PW", "SS"):
            self._receiver.unregister_callback(event, self._telnet_callback)
        if self._cancel:
            self._cancel()
            self._cancel = None

    @callback
    def _telnet_callback(self, zone: str, event: str, parameter: str) -> None:
        if zone not in (self._receiver.zone, ALL_ZONES):
            return
        if event == "PW" and parameter.strip() != "ON":
            return
        if event == "SS" and not parameter.startswith(("INFAISSIG", "INFAISFSV")):
            return
        if self._cancel:
            self._cancel()
        self._cancel = async_call_later(self._hass, self.DELAY, self._async_query)

    async def _async_query(self, _now: object) -> None:
        self._cancel = None
        if not self._receiver.telnet_connected:
            return
        try:
            await self._receiver.async_send_telnet_commands(
                *VIDEO_QUERIES, *CHANNEL_QUERIES
            )
        except DenonAvrError as err:
            _LOGGER.debug("Video info queries failed: %s", err)
