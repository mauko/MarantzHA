"""Tests for the sleep timer, M-DAX, tactile transducer and video settings parser."""

import pytest

from .test_audio_settings import CAPTURES, audio, received_lines

extra = __import__("sys").modules["denonavr_pure.extra_settings"]


@pytest.mark.parametrize(
    ("event", "parameter", "key", "value"),
    [
        ("SLP", "OFF", "sleep_timer", 0),
        ("SLP", "030", "sleep_timer", 30),
        ("PS", "MDAX OFF", "mdax", "Off"),
        ("PS", "MDAX HI", "mdax", "High"),
        ("CV", "TTR ON", "tactile_transducer", True),
        ("CV", "TTR OFF", "tactile_transducer", False),
        ("CV", "TTR 50", "tactile_transducer_level", 0.0),
        ("CV", "TTR 535", "tactile_transducer_level", 3.5),
        ("VS", "MONI1", "hdmi_monitor", "HDMI 1"),
        ("VS", "MONIAUTO", "hdmi_monitor", "Auto"),
        ("VS", "VPMAUTO", "video_processing_mode", "Auto"),
        ("VS", "VPMBYP", "video_processing_mode", "Bypass"),
        ("VS", "SCHAUTO", "hdmi_output_resolution", "Auto"),
        ("VS", "SCHOFF", "hdmi_output_resolution", "Off"),
        ("VS", "SCH4KF", "hdmi_output_resolution", "4K 60/50 Hz"),
    ],
)
def test_parse(event, parameter, key, value):
    assert extra.parse_extra(event, parameter) == (key, value)
    # audio_settings hands these lines on, so the shared entity base sees them.
    assert audio.parse_setting(event, parameter) == (key, value)


@pytest.mark.parametrize(
    ("event", "parameter"),
    [("SLP", "X"), ("PS", "MDAX X"), ("VS", "MONI9"), ("VS", "VPMX"), ("CV", "FL 50"), ("VS", "SCH")],
)
def test_unrelated(event, parameter):
    assert extra.parse_extra(event, parameter) is None


def test_captured_lines():
    """Every SLP/PSMDAX/CVTTR/VS line in the AV 20 captures parses."""
    seen = set()
    for path in CAPTURES:
        for line in received_lines(path):
            line = line.strip()
            event = "SLP" if line.startswith("SLP") else line[:2]
            if line.startswith(("SLP", "PSMDAX", "CVTTR", "VSMONI", "VSVPM", "VSSCH")):
                parsed = extra.parse_extra(event, line[len(event):])
                assert parsed is not None, line
                seen.add(parsed[0])
    assert seen == {
        "sleep_timer", "mdax", "tactile_transducer", "tactile_transducer_level",
        "hdmi_monitor", "video_processing_mode", "hdmi_output_resolution",
    }


@pytest.mark.parametrize(
    ("option", "command"),
    [("Off", "SLPOFF"), ("15 min", "SLP015"), ("120 min", "SLP120")],
)
def test_sleep_command(option, command):
    assert extra.sleep_command(option) == command


def test_sleep_command_range():
    with pytest.raises(ValueError):
        extra.sleep_command("150 min")


def test_sleep_option():
    assert extra.sleep_option(0) == "Off"
    assert extra.sleep_option(42) == "42 min"
    assert extra.sleep_option(None) is None
