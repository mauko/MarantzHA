"""Parse the video signal info lines (SSINFSIG...) of Denon/Marantz receivers.

Read-only queries answered by a Marantz AV 20 (verified 2026-12-02 through
HA, Apple TV playing 4K 24 Hz SDR; captures/20261202-1955-video-info-ha-log.log):

    SSINFSIGRES ?  -> SSINFSIGRES I4K24   input resolution + refresh rate
                      SSINFSIGRES O4K24   output (to the TV/projector)
    SSINFSIGHDR ?  -> SSINFSIGHDR I---    input HDR format, "---" = none (SDR)
                      SSINFSIGHDR O---    output HDR format
    SSINFSIGFRL ?  -> SSINFSIGFRL I---    HDMI 2.1 FRL link rate, "---" = none (TMDS)
                      SSINFSIGFRL O---
    SSINFSIGPIX ?  -> SSINFSIGPIX 11      pixel format/colour code; meaning not decoded yet

No reply to: SSINFSIG ?, SSINF ?, SSINFSIG{CLS,CSP,COL,CLR,CLM,DEP,BIT,BTD,
CDP,DPT,CPS,CSC,COD,VRR,ALM,QMS,FMT,CON,SPC,ENC,HDC,DSC,ASP,HDM} ?

No Home Assistant imports, so this can be unit tested on its own.
"""

from __future__ import annotations

import re

INPUT_RESOLUTION = "video_input_resolution"
OUTPUT_RESOLUTION = "video_output_resolution"
INPUT_HDR = "video_input_hdr"
OUTPUT_HDR = "video_output_hdr"
INPUT_FRL = "video_input_hdmi_link"
OUTPUT_FRL = "video_output_hdmi_link"
PIXEL_FORMAT = "video_pixel_format"

KEYS = (
    INPUT_RESOLUTION,
    OUTPUT_RESOLUTION,
    INPUT_HDR,
    OUTPUT_HDR,
    INPUT_FRL,
    OUTPUT_FRL,
    PIXEL_FORMAT,
)

# name in the line -> (key for "I", key for "O")
_IN_OUT = {
    "RES": (INPUT_RESOLUTION, OUTPUT_RESOLUTION),
    "HDR": (INPUT_HDR, OUTPUT_HDR),
    "FRL": (INPUT_FRL, OUTPUT_FRL),
}

# Read-only queries with a verified reply. Sent after setup and again after
# input/signal changes (it isn't known yet whether the receiver pushes these).
VIDEO_QUERIES = ("SSINFSIGRES ?", "SSINFSIGHDR ?", "SSINFSIGFRL ?", "SSINFSIGPIX ?")

NONE_VALUE = "---"

# "---" means "nothing" here; what to show for it.
_NONE_TEXT = {"HDR": "SDR", "FRL": "TMDS"}

# HDR names as the receiver may send them (only "---" verified so far).
HDR_NAMES = {
    "HDR10": "HDR10",
    "HDR10+": "HDR10+",
    "HLG": "HLG",
    "DV": "Dolby Vision",
    "DOLBYVISION": "Dolby Vision",
}

_RES = re.compile(r"^(?P<res>\d+K|\d+[PI])(?P<hz>\d+(?:\.\d+)?)$")


def format_resolution(value: str) -> str | None:
    """Make a resolution code readable.

    "4K24" -> "4K 24 Hz", "1080P60" -> "1080p 60 Hz", "---" -> None
    (no signal). Anything else is returned as sent.
    """
    value = value.strip()
    if not value or value == NONE_VALUE:
        return None
    if (m := _RES.match(value.upper())) is None:
        return value
    res = m["res"]
    if res[-1] in "PI":
        res = res[:-1] + res[-1].lower()
    return f"{res} {m['hz']} Hz"


def _format(name: str, value: str) -> str | None:
    if name == "RES":
        return format_resolution(value)
    value = value.strip()
    if not value:
        return None
    if value == NONE_VALUE:
        return _NONE_TEXT[name]
    if name == "HDR":
        return HDR_NAMES.get(value.upper().replace(" ", ""), value)
    return value


def parse_video(event: str, parameter: str) -> tuple[str, str | None] | None:
    """Return (key, value) for a video info line, or None if it isn't one."""
    if event != "SS":
        return None
    param = parameter.strip()
    if not param.startswith("INFSIG"):
        return None
    name, _, value = param[6:].partition(" ")
    if name == "PIX":
        return PIXEL_FORMAT, value.strip() or None
    if name not in _IN_OUT or not value or value[0] not in "IO":
        return None
    key = _IN_OUT[name][0 if value[0] == "I" else 1]
    return key, _format(name, value[1:])


def parse_line(line: str) -> tuple[str, str | None] | None:
    """Parse a full telnet line. For tests and tools."""
    return parse_video(line[:2], line[2:])
