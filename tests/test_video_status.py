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

CAPTURE = ROOT / "captures" / "20261202-1955-video-info-ha-log.log"


def captured_lines() -> list[str]:
    return [
        line[3:] for line in CAPTURE.read_text(encoding="utf-8").splitlines()
        if line.startswith("<< ")
    ]


def test_capture_parses():
    parsed = dict(p for line in captured_lines() if (p := video_status.parse_line(line)))
    assert parsed == {
        "video_input_resolution": "4K 24 Hz",
        "video_output_resolution": "4K 24 Hz",
        "video_input_hdr": "SDR",
        "video_output_hdr": "SDR",
        "video_input_hdmi_link": "TMDS",
        "video_output_hdmi_link": "TMDS",
        "video_pixel_format": "11",
    }


def test_hdr10_capture_parses():
    path = ROOT / "captures" / "20261202-2226-video-info-hdr10-ha-log.log"
    lines = [l[3:] for l in path.read_text(encoding="utf-8").splitlines() if l.startswith("<< ")]
    parsed = dict(p for line in lines if (p := video_status.parse_line(line)))
    assert parsed == {
        "video_input_resolution": "4K 50 Hz",
        "video_output_resolution": "4K 50 Hz",
        "video_input_hdr": "HDR10",
        "video_output_hdr": "HDR10",
        "video_input_hdmi_link": "TMDS",
        "video_output_hdmi_link": "TMDS",
        "video_pixel_format": "22",
    }


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("SSINFSIGRES I4K24", ("video_input_resolution", "4K 24 Hz")),
        ("SSINFSIGRES O4K24", ("video_output_resolution", "4K 24 Hz")),
        # Formats below are guesses until seen on the AV 20.
        ("SSINFSIGRES I1080P60", ("video_input_resolution", "1080p 60 Hz")),
        ("SSINFSIGRES I8K60", ("video_input_resolution", "8K 60 Hz")),
        ("SSINFSIGRES I---", ("video_input_resolution", None)),
        ("SSINFSIGRES Isomething", ("video_input_resolution", "something")),
        ("SSINFSIGHDR I---", ("video_input_hdr", "SDR")),
        ("SSINFSIGHDR OHDR10", ("video_output_hdr", "HDR10")),
        ("SSINFSIGHDR IDV", ("video_input_hdr", "Dolby Vision")),
        ("SSINFSIGFRL O---", ("video_output_hdmi_link", "TMDS")),
        ("SSINFSIGPIX 11", ("video_pixel_format", "11")),
    ],
)
def test_parse_line(line, expected):
    assert video_status.parse_line(line) == expected


@pytest.mark.parametrize(
    "line",
    ["SSINFAISSIG 25", "SSINFAISFSV 48K", "SSINFSIGRES", "SSINFSIGRES X4K", "VSSCHAUTO", "SYSDA PCM"],
)
def test_other_lines_ignored(line):
    assert video_status.parse_line(line) is None
