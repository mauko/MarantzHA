"""Tests for the OPSMLALL sound mode list, using AV 20 captures."""

import importlib.util
import sys
from pathlib import Path

import pytest

from .test_dirac_slots import received_lines

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "sound_modes", ROOT / "custom_components" / "denonavr" / "sound_modes.py"
)
sound_modes = importlib.util.module_from_spec(_spec)
sys.modules["sound_modes"] = sound_modes
_spec.loader.exec_module(sound_modes)

CAPTURE = ROOT / "captures" / "20261122-2230-snd-probe.log"

# Verbatim from the capture (Dolby Atmos input, Movie group).
ATMOS_BLOCK = [
    "OPSMLALL MOV010Stereo",
    "OPSMLALL MOV021Dolby Atmos",
    "OPSMLALL MOV030Multi Ch Stereo",
    "OPSMLALL MUS040Stereo",
    "OPSMLALL MUS050Dolby Atmos",
    "OPSMLALL MUS060Multi Ch Stereo",
    "OPSMLALL GAM070Stereo",
    "OPSMLALL GAM080Dolby Atmos",
    "OPSMLALL GAM090Multi Ch Stereo",
    "OPSMLALL PUR100Direct",
    "OPSMLALL PUR110Pure Direct",
    "OPSMLALL END",
]


def feed(lines):
    modes = sound_modes.SoundModeList()
    ends = sum(modes.handle_op_parameter(line[2:]) for line in lines if line.startswith("OP"))
    return modes, ends


def test_atmos_block():
    modes, ends = feed(ATMOS_BLOCK)
    assert ends == 1
    assert modes.options == ["Stereo", "Dolby Atmos", "Multi Ch Stereo", "Direct", "Pure Direct"]
    assert modes.selected == sound_modes.SoundModeEntry("MOV", 2, True, "Dolby Atmos")
    attrs = modes.as_attributes()
    assert attrs["group"] == "Movie"
    assert len(attrs["modes"]) == 11


def test_nothing_before_end():
    modes, ends = feed(ATMOS_BLOCK[:-1])
    assert ends == 0
    assert modes.options == []


def test_new_block_replaces_half_one():
    modes, _ = feed(ATMOS_BLOCK[:4] + ATMOS_BLOCK)
    assert len(modes.entries) == 11


def test_whole_capture():
    """Every block in the probe log parses; the last one is the stereo (Music) list."""
    lines = [line.rstrip() for line in received_lines(CAPTURE)]
    modes, ends = feed(lines)
    assert ends >= 4
    assert modes.selected is not None
    for entry in modes.entries:
        assert entry.name


def test_stereo_block_from_capture():
    lines = [line.rstrip() for line in received_lines(CAPTURE)]
    start = lines.index("OPSMLALL MOV010Stereo", lines.index("MSSTEREO") - 30)
    block = lines[start: lines.index("OPSMLALL END", start) + 1]
    modes, ends = feed(block)
    assert ends == 1
    assert modes.selected.name == "Stereo"
    assert modes.selected.group == "MUS"
    assert "AURO-3D" in modes.options
    assert "DTS Neural:X" in modes.options


def test_restore_round_trip():
    modes, _ = feed(ATMOS_BLOCK)
    restored = sound_modes.SoundModeList()
    restored.restore_from_attributes(modes.as_attributes())
    assert restored.entries == modes.entries


def test_restore_ignores_junk():
    restored = sound_modes.SoundModeList()
    restored.restore_from_attributes({"modes": [{"group": "X"}]})
    assert restored.entries == []


@pytest.mark.parametrize(
    ("name", "command"),
    [
        ("Stereo", "MSSTEREO"),
        ("Pure Direct", "MSPURE DIRECT"),
        ("Dolby Atmos", "MSDOLBY DIGITAL"),
        ("Dolby Audio-DD+", "MSDOLBY DIGITAL"),
        ("AURO-3D", "MSAURO3D"),
        ("Multi Ch In", None),
    ],
)
def test_commands(name, command):
    assert sound_modes.command_for(name) == command


@pytest.mark.parametrize("line", ["OPSMLALL XYZ010Stereo", "OPSMLALL MOVx10Stereo", "OPINFASP 22", "OPSMLALL MOV01"])
def test_unrelated_lines(line):
    assert sound_modes.parse_entry(line[2:]) is None
