"""Per-speaker level, delay and distance sensors, created as the receiver reports them."""

from typing import Any, override

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfLength, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.restore_state import RestoreEntity

from denonavr import DenonAVR

from . import DenonavrConfigEntry
from .audio_settings import ACTIVE_SPEAKERS, parse_setting
from .entity import DenonTelnetEntity
from .layout import POSITIONS, layout_name, set_up_channels, speaker_list
from .speakers import (
    DELAY,
    DISTANCE,
    DISTANCE_END,
    DISTANCE_STEP,
    LEVEL,
    SUB_COUNT,
    channel_name,
    delay_ms,
    distance_m,
    is_delay_step,
    is_subwoofer,
    parse_speaker,
    relative_distances,
    sub_index,
)

UNIQUE_ID_MARK = "-speaker_"
KINDS = (LEVEL, DELAY, DISTANCE)
ATTR_RAW = "raw_value"
ATTR_STEP = "distance_step"
# Defaults the receiver reports for channels that aren't set up. 2026.11.2.6
# created sensors for them from a query answer; these are removed again.
UNCONFIGURED_DEFAULTS = {300, 360}
QUERY_TIMEOUT = 15  # seconds


def _unique_suffix(kind: str, channel: str) -> str:
    return f"speaker_{kind}_{channel.lower()}"


class SpeakerHub:
    """Keep the latest speaker values and add sensors for new speakers.

    A speaker gets sensors once the receiver reports a distance/delay line for
    it, since those are only sent for configured speakers. Whether the
    numbers are distances (Dirac Off) or delays (Dirac filter) is only known
    from the SSSDESTP line that ends the block.

    A dump can also list every channel the receiver knows, so once OPINFASP
    has told which outputs are set up, the others get no sensors.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        receiver: DenonAVR,
        config_entry: DenonavrConfigEntry,
        async_add_entities: AddConfigEntryEntitiesCallback,
    ) -> None:
        """Initialize the hub."""
        self._hass = hass
        self._receiver = receiver
        self._entry = config_entry
        self._add = async_add_entities
        self.levels: dict[str, float] = {}
        self.raw_distances: dict[str, int] = {}
        self.distance_step: str | None = None
        # Number of subwoofers from the speaker config (SSSPCSWF). The
        # SSSDE answers include every sub output, set up or not.
        self.sub_count: int | None = None
        # Channels that are set up according to OPINFASP, None until known.
        self.set_up: set[str] | None = None
        # Values of channels ignored because OPINFASP says they aren't set up.
        self._ignored: dict[str, int] = {}
        self._query_pending = False
        self._entities: dict[tuple[str, str], SpeakerSensor] = {}
        self.layout = SpeakerLayoutSensor(self, receiver, config_entry)

    @callback
    def async_start(self) -> None:
        """Recreate sensors known from earlier runs and start listening."""
        channels = set(self._registered().values())
        self._add([self.layout])
        for channel in sorted(channels):
            self._add_speaker(channel)
        self._receiver.register_callback("SS", self._callback)
        self._entry.async_on_unload(
            lambda: self._receiver.unregister_callback("SS", self._callback)
        )

    def _registered(self) -> dict[str, str]:
        """Entity id -> channel of the speaker sensors in the registry."""
        registry = er.async_get(self._hass)
        found = {}
        for entry in er.async_entries_for_config_entry(registry, self._entry.entry_id):
            if entry.domain != "sensor" or UNIQUE_ID_MARK not in (entry.unique_id or ""):
                continue
            suffix = entry.unique_id.rsplit(UNIQUE_ID_MARK, 1)[1]
            kind, _, channel = suffix.partition("_")
            if kind in KINDS and channel:
                found[entry.entity_id] = channel.upper()
        return found

    def delay(self, channel: str) -> float | None:
        """Delay in ms for a channel, if the receiver reports delays."""
        return delay_ms(self.raw_distances.get(channel), self.distance_step)

    def distance(self, channel: str) -> float | None:
        """Distance in m for a channel, if the receiver reports distances."""
        return distance_m(self.raw_distances.get(channel), self.distance_step)

    def relative_distances(self) -> dict[str, float]:
        """Extra acoustic distance vs the closest speaker, from the delays."""
        delays = {ch: d for ch in self.raw_distances if (d := self.delay(ch)) is not None}
        return relative_distances(delays)

    @callback
    def expect_query(self) -> None:
        """The next SSSDE block answers a query: don't add speakers from it."""
        self._query_pending = True

        @callback
        def _give_up(_now: Any) -> None:
            self._query_pending = False

        # In case the answer never comes.
        self._entry.async_on_unload(async_call_later(self._hass, QUERY_TIMEOUT, _give_up))

    def seed(self, channel: str, raw: int, step: str) -> None:
        """Use values saved before a restart until the receiver sends new ones."""
        if step.endswith("S") and raw in UNCONFIGURED_DEFAULTS:
            # A channel that isn't set up (see UNCONFIGURED_DEFAULTS). Remove
            # its sensors once they have finished being added.
            @callback
            def _remove(_now: Any) -> None:
                self._remove_speaker(channel)

            self._entry.async_on_unload(async_call_later(self._hass, 5, _remove))
            return
        if self.distance_step is None:
            self.distance_step = step
        if step == self.distance_step and channel not in self.raw_distances:
            self.raw_distances[channel] = raw
            # Relative distances depend on every speaker: refresh them all.
            self._write((DELAY, DISTANCE))

    def _extra_sub(self, channel: str) -> bool:
        """A sub output beyond the configured number of subwoofers."""
        return self.sub_count is not None and sub_index(channel) > self.sub_count

    @callback
    def set_sub_count(self, count: int) -> None:
        """Number of subwoofers is known: drop the sensors for unused outputs."""
        if count == self.sub_count:
            return
        self.sub_count = count
        for channel in {ch for _, ch in self._entities}:
            if self._extra_sub(channel):
                self._remove_speaker(channel)
        self._write((DELAY, DISTANCE))

    def _not_set_up(self, channel: str) -> bool:
        """A channel the receiver knows but that has no speaker."""
        if self._extra_sub(channel):
            return True
        return self.set_up is not None and channel in POSITIONS and channel not in self.set_up

    @callback
    def set_active_pattern(self, pattern: str | None) -> None:
        """OPINFASP is known: keep only the speakers that are set up."""
        set_up = set_up_channels(pattern)
        if set_up is None or set_up == self.set_up:
            return
        self.set_up = set_up
        self._drop_not_set_up()
        # Speakers set up since their distance was reported.
        for channel in sorted(set_up & self._ignored.keys()):
            self.raw_distances[channel] = self._ignored.pop(channel)
            self._add_speaker(channel)
        self._write((DELAY, DISTANCE))

    @callback
    def restore_active_pattern(self, pattern: str | None) -> None:
        """Use the pattern saved before a restart until the receiver sends one."""
        if self.set_up is not None or (set_up := set_up_channels(pattern)) is None:
            return
        self.set_up = set_up

        # The sensors may still be on their way in; remove them after that.
        @callback
        def _drop(_now: Any) -> None:
            self._drop_not_set_up()

        self._entry.async_on_unload(async_call_later(self._hass, 5, _drop))

    @callback
    def _drop_not_set_up(self) -> None:
        for channel in {ch for _, ch in self._entities}:
            if self._not_set_up(channel):
                self._remove_speaker(channel)
        # Left from an earlier run, for channels that got no sensors this time.
        registry = er.async_get(self._hass)
        for entity_id, channel in self._registered().items():
            if self._not_set_up(channel):
                registry.async_remove(entity_id)

    def _add_speaker(self, channel: str) -> None:
        if self._not_set_up(channel):
            return
        new = []
        for kind in KINDS:
            if (kind, channel) not in self._entities:
                entity = SpeakerSensor(self, self._receiver, self._entry, kind, channel)
                self._entities[(kind, channel)] = entity
                new.append(entity)
        if new:
            self._add(new)
            if self.layout.hass is not None:
                self.layout.async_write_ha_state()

    @callback
    def _remove_speaker(self, channel: str) -> None:
        registry = er.async_get(self._hass)
        for kind in KINDS:
            if (entity := self._entities.pop((kind, channel), None)) is None:
                continue
            if entity.entity_id and registry.async_get(entity.entity_id):
                registry.async_remove(entity.entity_id)
        self.raw_distances.pop(channel, None)
        self.levels.pop(channel, None)
        if self.layout.hass is not None:
            self.layout.async_write_ha_state()

    def applies(self, kind: str) -> bool:
        """Whether delay/distance sensors mean anything in the current mode.

        With a Dirac filter the receiver reports delays, with Dirac Off
        distances. Until the mode is known, both apply.
        """
        delays = is_delay_step(self.distance_step)
        if delays is None or kind == LEVEL:
            return True
        return delays is (kind == DELAY)

    def _sync_hidden(self, kind: str, entity: "SpeakerSensor") -> None:
        """Hide the sensors that don't apply in this mode, show them again later."""
        if kind == LEVEL or is_delay_step(self.distance_step) is None:
            return
        registry = er.async_get(self._hass)
        if (entry := registry.async_get(entity.entity_id)) is None:
            return
        if not self.applies(kind):
            if entry.hidden_by is None:
                registry.async_update_entity(
                    entity.entity_id, hidden_by=er.RegistryEntryHider.INTEGRATION
                )
        elif entry.hidden_by is er.RegistryEntryHider.INTEGRATION:
            registry.async_update_entity(entity.entity_id, hidden_by=None)

    def channels(self) -> set[str]:
        """Configured speakers (the ones with sensors)."""
        return {
            ch for kind, ch in self._entities if kind == DELAY and not self._not_set_up(ch)
        }

    def _write(self, kinds: tuple[str, ...], channel: str | None = None) -> None:
        for (kind, ch), entity in list(self._entities.items()):
            if kind in kinds and (channel is None or ch == channel) and entity.hass is not None:
                self._sync_hidden(kind, entity)
                entity.async_write_ha_state()
        if self.layout.hass is not None:
            self.layout.async_write_ha_state()

    def _callback(self, zone: str, event: str, parameter: str) -> None:
        if zone != self._receiver.zone:
            return
        parsed = parse_speaker(event, parameter)
        if parsed is None:
            return
        if parsed.kind == SUB_COUNT:
            self.set_sub_count(int(parsed.value))
            return
        if parsed.kind == DISTANCE_END:
            self._query_pending = False
            return
        if parsed.kind == DISTANCE_STEP:
            # End of the block: units are known now, and relative distances
            # depend on every speaker, so refresh all of them.
            self._query_pending = False
            self.distance_step = str(parsed.value)
            self._write((DELAY, DISTANCE))
            return
        channel = parsed.channel
        assert channel is not None
        if parsed.kind == LEVEL:
            self.levels[channel] = parsed.value
            self._write((LEVEL,), channel)
            return
        if (DISTANCE, channel) not in self._entities:
            if self._query_pending:
                return  # query answers include speakers that aren't set up
            if self._not_set_up(channel):
                self._ignored[channel] = parsed.value
                return
            self.raw_distances[channel] = parsed.value
            self._add_speaker(channel)
        else:
            self.raw_distances[channel] = parsed.value
            self._write((DELAY, DISTANCE), channel)


class SpeakerSensor(DenonTelnetEntity, RestoreSensor):
    """Channel level (dB), delay (ms) or distance (m) for one speaker."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self,
        hub: SpeakerHub,
        receiver: DenonAVR,
        config_entry: DenonavrConfigEntry,
        kind: str,
        channel: str,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, _unique_suffix(kind, channel))
        # One translation per kind, with the channel name as a placeholder.
        self._attr_translation_key = f"speaker_{kind}"
        self._attr_translation_placeholders = {"channel": channel_name(channel)}
        self._hub = hub
        self._kind = kind
        self._channel = channel
        self._restored: float | None = None
        if kind == LEVEL:
            self._attr_native_unit_of_measurement = "dB"
            self._attr_suggested_display_precision = 1
        elif kind == DELAY:
            self._attr_device_class = SensorDeviceClass.DURATION
            self._attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
            self._attr_suggested_display_precision = 1
        else:
            self._attr_device_class = SensorDeviceClass.DISTANCE
            self._attr_native_unit_of_measurement = UnitOfLength.METERS
            self._attr_suggested_display_precision = 2

    @override
    async def async_added_to_hass(self) -> None:
        # The hub owns the telnet callback; only restore the last values here.
        await super().async_added_to_hass()
        if self._kind == LEVEL:
            if (last := await self.async_get_last_sensor_data()) is not None:
                value = last.native_value
                self._restored = float(value) if isinstance(value, (int, float)) else None
            return
        # Delay/distance: restore the raw number and its unit, so the value is
        # never shown in the wrong unit. States saved by older versions lack
        # them and are dropped.
        if (state := await self.async_get_last_state()) is None:
            return
        raw = state.attributes.get(ATTR_RAW)
        step = state.attributes.get(ATTR_STEP)
        if isinstance(raw, int) and isinstance(step, str):
            self._hub.seed(self._channel, raw, step)

    @property
    @override
    def available(self) -> bool:
        # Delays only mean something with a Dirac filter, distances without.
        return super().available and self._hub.applies(self._kind)

    def _live_value(self) -> float | None:
        if self._kind == LEVEL:
            return self._hub.levels.get(self._channel)
        if self._kind == DELAY:
            return self._hub.delay(self._channel)
        return self._hub.distance(self._channel)

    @property
    @override
    def native_value(self) -> float | None:
        # Until the receiver sends this speaker's level, show the last one.
        if self._kind == LEVEL and self._channel not in self._hub.levels:
            return self._restored
        return self._live_value()

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {"channel": self._channel}
        if self._kind == LEVEL:
            return attrs
        if (raw := self._hub.raw_distances.get(self._channel)) is not None and (
            step := self._hub.distance_step
        ) is not None:
            attrs[ATTR_RAW] = raw
            attrs[ATTR_STEP] = step
        if self._kind == DELAY and not is_subwoofer(self._channel):
            relative = self._hub.relative_distances().get(self._channel)
            if relative is not None:
                attrs["relative_acoustic_distance_m"] = relative
        return attrs


class SpeakerLayoutSensor(DenonTelnetEntity, RestoreEntity, SensorEntity):
    """Speaker layout like "7.1.4", with every configured speaker as attributes.

    Meant for dashboards: each speaker has its role, a nominal position
    (azimuth/elevation and x/y), whether it plays right now (OPINFASP) and
    its level and delay.
    """

    _telnet_events = ("OP",)
    # Keep the recorder database small; the list changes with every level.
    _unrecorded_attributes = frozenset({"speakers"})

    def __init__(
        self, hub: SpeakerHub, receiver: DenonAVR, config_entry: DenonavrConfigEntry
    ) -> None:
        """Initialize the sensor."""
        super().__init__(receiver, config_entry, "speaker_layout")
        self._hub = hub
        self._pattern: str | None = None

    @override
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            pattern = last.attributes.get("active_pattern")
            self._pattern = pattern if isinstance(pattern, str) else None
            self._hub.restore_active_pattern(self._pattern)

    @override
    def _handle_event(self, event: str, parameter: str) -> bool:
        parsed = parse_setting(event, parameter)
        if parsed is None or parsed[0] != ACTIVE_SPEAKERS or parsed[1] == self._pattern:
            return False
        self._pattern = str(parsed[1])
        self._hub.set_active_pattern(self._pattern)
        return True

    @property
    @override
    def native_value(self) -> str | None:
        return layout_name(self._hub.channels())

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        hub = self._hub
        channels = hub.channels()
        delays = {ch: d for ch in channels if (d := hub.delay(ch)) is not None}
        distances = {ch: d for ch in channels if (d := hub.distance(ch)) is not None}
        speakers = speaker_list(
            channels, hub.levels, delays, hub.relative_distances(), distances, self._pattern
        )
        return {
            "speakers": speakers,
            "speaker_count": len(speakers),
            "playing_count": sum(1 for s in speakers if s["playing"]),
            "subwoofers": hub.sub_count,
            "active_pattern": self._pattern,
        }
