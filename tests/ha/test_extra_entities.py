"""Sound mode, M-DAX, sleep timer, tactile transducer and video setting entities."""

import pytest
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import restore_state as rs
from pytest_homeassistant_custom_component.common import mock_restore_cache

from ..test_sound_modes import ATMOS_BLOCK
from .test_audio_settings_entities import call, state
from .test_select import FakeReceiver, make_entry, setup

SOUND_MODE = "select.av_20_sound_mode"


async def test_sound_mode_from_list(hass: HomeAssistant, receiver: FakeReceiver):
    await setup(hass, receiver, make_entry())
    assert state(hass, SOUND_MODE).state == "unknown"
    for line in ATMOS_BLOCK:
        receiver.push(line)
    await hass.async_block_till_done()
    st = state(hass, SOUND_MODE)
    assert st.state == "Dolby Atmos"
    assert st.attributes["options"] == [
        "Stereo", "Dolby Atmos", "Multi Ch Stereo", "Direct", "Pure Direct"
    ]
    assert st.attributes["group"] == "Movie"
    assert st.attributes["not_selectable"] == []

    await call(hass, "select", "select_option", SOUND_MODE, option="Multi Ch Stereo")
    receiver.async_send_telnet_commands.assert_awaited_with("MSMCH STEREO")


async def test_sound_mode_unknown_command(hass: HomeAssistant, receiver: FakeReceiver):
    await setup(hass, receiver, make_entry())
    for line in [x.replace("Dolby Atmos", "Multi Ch In") for x in ATMOS_BLOCK]:
        receiver.push(line)
    await hass.async_block_till_done()
    assert state(hass, SOUND_MODE).attributes["not_selectable"] == ["Multi Ch In"]
    receiver.async_send_telnet_commands.reset_mock()
    with pytest.raises(HomeAssistantError):
        await call(hass, "select", "select_option", SOUND_MODE, option="Multi Ch In")
    receiver.async_send_telnet_commands.assert_not_awaited()


async def test_sound_mode_restored(hass: HomeAssistant, receiver: FakeReceiver):
    attrs = {
        "group": "Music",
        "modes": [
            {"group": "Music", "position": 4, "name": "Stereo", "selected": True},
            {"group": "Music", "position": 5, "name": "Dolby Surround", "selected": False},
        ],
    }
    entry = make_entry()
    entry.add_to_hass(hass)
    reg_entry = er.async_get(hass).async_get_or_create(
        "select", "denonavr", "123456789-sound_mode", config_entry=entry,
        suggested_object_id="av_20_sound_mode",
    )
    mock_restore_cache(hass, [State(SOUND_MODE, "Stereo", attrs)])
    # Same registry-id index workaround as the Dirac select test.
    data = hass.data[rs.DATA_RESTORE_STATE]
    if hasattr(data, "last_states_by_entity_registry_id"):
        data.last_states_by_entity_registry_id = {reg_entry.id: data.last_states[SOUND_MODE]}
    await setup(hass, receiver, entry)
    st = state(hass, SOUND_MODE)
    assert st.state == "Stereo"
    assert st.attributes["options"] == ["Stereo", "Dolby Surround"]


async def test_settings_follow_pushes(hass: HomeAssistant, receiver: FakeReceiver):
    await setup(hass, receiver, make_entry())
    for line in ("PSMDAX OFF", "SLPOFF", "CVTTR ON", "CVTTR 535", "VSMONI1",
                 "VSVPMAUTO", "VSSCHAUTO"):
        receiver.push(line)
    await hass.async_block_till_done()
    assert state(hass, "select.av_20_m_dax").state == "Off"
    assert state(hass, "select.av_20_sleep_timer").state == "Off"
    tactile = state(hass, "switch.av_20_tactile_transducer")
    assert tactile.state == "on"
    assert tactile.attributes["level_db"] == 3.5
    assert state(hass, "select.av_20_hdmi_monitor_output").state == "HDMI 1"
    assert state(hass, "select.av_20_video_processing_mode").state == "Auto"
    assert state(hass, "sensor.av_20_hdmi_output_resolution_setting").state == "Auto"

    receiver.push("SLP042")
    await hass.async_block_till_done()
    sleep = state(hass, "select.av_20_sleep_timer")
    assert sleep.state == "42 min"
    assert "42 min" in sleep.attributes["options"]


@pytest.mark.parametrize(
    ("domain", "service", "entity_id", "data", "command"),
    [
        ("select", "select_option", "select.av_20_m_dax", {"option": "Low"}, "PSMDAX LOW"),
        ("select", "select_option", "select.av_20_sleep_timer", {"option": "30 min"}, "SLP030"),
        ("select", "select_option", "select.av_20_sleep_timer", {"option": "Off"}, "SLPOFF"),
        ("select", "select_option", "select.av_20_hdmi_monitor_output", {"option": "Auto"}, "VSMONIAUTO"),
        ("select", "select_option", "select.av_20_video_processing_mode", {"option": "Game"}, "VSVPMGAME"),
        ("switch", "turn_off", "switch.av_20_tactile_transducer", {}, "CVTTR OFF"),
        ("switch", "turn_on", "switch.av_20_tactile_transducer", {}, "CVTTR ON"),
    ],
)
async def test_commands(hass: HomeAssistant, receiver: FakeReceiver, domain, service,
                        entity_id, data, command):
    await setup(hass, receiver, make_entry())
    await call(hass, domain, service, entity_id, **data)
    receiver.async_send_telnet_commands.assert_awaited_with(command)
