"""Tests for the video info parser, using lines captured from the AV 20."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

_spec = importlib.util.spec_from_file_location(
    "video_status", ROOT / "custom_components" / "denonavr" / "video_status.py"
)
video_status = importlib.util.module_from_spec(_spec)
sys.modules["video_status"] = video_status
_spec.loader.exec_module(video_status)


def parse_capture(name: str) -> dict:
    """Last value of each key, over all '<< ' lines of a capture."""
    path = ROOT / "captures" / name
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("<< "):
            values.update(video_status.parse_line(line[3:]))
    return values


def test_sdr_capture():
    # Receiver's info screen: YCbCr 4:4:4, 8 bits (COS wasn't queried then).
    assert parse_capture("20261202-1955-video-info-ha-log.log") == {
        "video_input_resolution": "4K 24 Hz",
        "video_output_resolution": "4K 24 Hz",
        "video_input_hdr": "SDR",
        "video_output_hdr": "SDR",
        "video_input_hdmi_link": "TMDS",
        "video_output_hdmi_link": "TMDS",
        "video_input_pixel_depth": "8 bits",
        "video_output_pixel_depth": "8 bits",
    }


def test_hdr10_capture():
    assert parse_capture("20261202-2226-video-info-hdr10-ha-log.log") == {
        "video_input_resolution": "4K 50 Hz",
        "video_output_resolution": "4K 50 Hz",
        "video_input_hdr": "HDR10",
        "video_output_hdr": "HDR10",
        "video_input_hdmi_link": "TMDS",
        "video_output_hdmi_link": "TMDS",
        "video_input_pixel_depth": "Code 2",
        "video_output_pixel_depth": "Code 2",
    }


def test_dolby_vision_capture():
    # Receiver's info screen: Dolby Vision, RGB, 8 bits in and out.
    assert parse_capture("20261202-2228-video-info-dolby-vision-ha-log.log") == {
        "video_input_resolution": "4K 24 Hz",
        "video_output_resolution": "4K 24 Hz",
        "video_input_hdr": "Dolby Vision",
        "video_output_hdr": "Dolby Vision",
        "video_input_hdmi_link": "TMDS",
        "video_output_hdmi_link": "TMDS",
        "video_input_color_space": "RGB",
        "video_output_color_space": "RGB",
        "video_input_pixel_depth": "8 bits",
        "video_output_pixel_depth": "8 bits",
        "video_colorimetry": "00",
        "video_gaming_flags": "00000000",
    }


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("SSINFSIGRES I4K24", [("video_input_resolution", "4K 24 Hz")]),
        ("SSINFSIGRES O4K50", [("video_output_resolution", "4K 50 Hz")]),
        # Formats below are guesses until seen on the AV 20.
        ("SSINFSIGRES I1080P60", [("video_input_resolution", "1080p 60 Hz")]),
        ("SSINFSIGRES I---", [("video_input_resolution", None)]),
        ("SSINFSIGRES Isomething", [("video_input_resolution", "something")]),
        ("SSINFSIGHDR I---", [("video_input_hdr", "SDR")]),
        ("SSINFSIGHDR OHDR10", [("video_output_hdr", "HDR10")]),
        ("SSINFSIGHDR IDolby Vision", [("video_input_hdr", "Dolby Vision")]),
        ("SSINFSIGHDR IHLG", [("video_input_hdr", "HLG")]),
        ("SSINFSIGFRL O---", [("video_output_hdmi_link", "TMDS")]),
        ("SSINFSIGCOS 33", [("video_input_color_space", "RGB"), ("video_output_color_space", "RGB")]),
        ("SSINFSIGCOS 22", [("video_input_color_space", "YCbCr 4:4:4"), ("video_output_color_space", "YCbCr 4:4:4")]),
        ("SSINFSIGCOS 13", [("video_input_color_space", "Code 1"), ("video_output_color_space", "RGB")]),
        ("SSINFSIGPIX 11", [("video_input_pixel_depth", "8 bits"), ("video_output_pixel_depth", "8 bits")]),
        ("SSINFSIGPIX 00", [("video_input_pixel_depth", None), ("video_output_pixel_depth", None)]),
        ("SSINFSIGECI 00", [("video_colorimetry", "00")]),
        ("SSINFSIGGMS 00000000", [("video_gaming_flags", "00000000")]),
    ],
)
def test_parse_line(line, expected):
    assert video_status.parse_line(line) == expected


@pytest.mark.parametrize(
    "line",
    [
        "SSINFAISSIG 25",
        "SSINFAISFSV 48K",
        "SSINFSIGRES",
        "SSINFSIGRES X4K",
        "SSINFSIGPIX 1",
        "SSINFSIGCOS AB",
        "VSSCHAUTO",
        "SYSDA PCM",
    ],
)
def test_other_lines_ignored(line):
    assert video_status.parse_line(line) == []


def test_parse_video_one_key():
    assert video_status.parse_video("SS", "INFSIGCOS 33", "video_output_color_space") == (True, "RGB")
    assert video_status.parse_video("SS", "INFSIGCOS 33", "video_input_hdr") == (False, None)
