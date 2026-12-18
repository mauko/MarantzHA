"""Video info sensors (SSINFSIG...), with a fake receiver."""

from datetime import timedelta

from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .test_select import FakeReceiver, make_entry, setup

VIDEO_QUERIES = (
    "SSINFSIGRES ?",
    "SSINFSIGHDR ?",
    "SSINFSIGCOS ?",
    "SSINFSIGPIX ?",
    "SSINFSIGFRL ?",
    "SSINFSIGECI ?",
    "SSINFSIGGMS ?",
)


def state(hass: HomeAssistant, entity_id: str) -> str:
    return hass.states.get(entity_id).state


async def test_video_sensors_follow_answers(hass: HomeAssistant, receiver: FakeReceiver):
    await setup(hass, receiver, make_entry())
    receiver.async_send_telnet_commands.assert_any_await(*VIDEO_QUERIES)
    assert state(hass, "sensor.av_20_video_input_resolution") == STATE_UNKNOWN

    for line in [
        "SSINFSIGRES I4K24",
        "SSINFSIGRES O4K24",
        "SSINFSIGHDR I---",
        "SSINFSIGHDR O---",
        "SSINFSIGFRL I---",
        "SSINFSIGFRL O---",
        "SSINFSIGPIX 11",
        "SSINFSIGCOS 33",
        "SSINFSIGGMS 00000000",
    ]:
        receiver.push(line)
    assert state(hass, "sensor.av_20_video_input_resolution") == "4K 24 Hz"
    assert state(hass, "sensor.av_20_video_output_resolution") == "4K 24 Hz"
    assert state(hass, "sensor.av_20_video_input_hdr") == "SDR"
    assert state(hass, "sensor.av_20_video_output_hdr") == "SDR"
    assert state(hass, "sensor.av_20_video_input_hdmi_link") == "TMDS"
    assert state(hass, "sensor.av_20_video_input_pixel_depth") == "8 bits"
    assert state(hass, "sensor.av_20_video_output_colour_space") == "RGB"
    assert state(hass, "sensor.av_20_video_gaming_flags") == "00000000"

    registry = er.async_get(hass)
    assert registry.async_get("sensor.av_20_video_input_hdmi_link").entity_category == "diagnostic"
    assert registry.async_get("sensor.av_20_video_input_resolution").entity_category is None

    receiver.push("SSINFSIGRES I---")
    assert state(hass, "sensor.av_20_video_input_resolution") == STATE_UNKNOWN


async def test_video_requeried_after_input_change(hass: HomeAssistant, receiver: FakeReceiver):
    await setup(hass, receiver, make_entry())
    receiver.async_send_telnet_commands.reset_mock()

    receiver.push("SIBD")
    receiver.push("SSINFAISSIG 02")  # same burst: one query round only
    receiver.push("SSLEVFL 50")  # unrelated SS line, no query
    receiver.async_send_telnet_commands.assert_not_awaited()

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    receiver.async_send_telnet_commands.assert_awaited_once_with(
        *VIDEO_QUERIES, "OPINFASP ?", "OPINFINS ?"
    )


async def test_channels_requeried_when_stream_starts(
    hass: HomeAssistant, receiver: FakeReceiver
):
    """Switching to NET pushed idle channel maps; playback only sent a sample rate."""
    await setup(hass, receiver, make_entry())
    assert any(
        call.args == ("OPINFASP ?", "OPINFINS ?")
        for call in receiver.async_send_telnet_commands.await_args_list
    )
    receiver.async_send_telnet_commands.reset_mock()

    receiver.push("SSINFAISFSV 441")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    receiver.async_send_telnet_commands.assert_awaited_once_with(
        *VIDEO_QUERIES, "OPINFASP ?", "OPINFINS ?"
    )
