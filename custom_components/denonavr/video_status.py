"""Parse the video signal info lines (SSINFSIG...) of Denon/Marantz receivers.

Read-only queries answered by a Marantz AV 20 (verified 2026-12-02 through
HA, Apple TV playing 4K 24 Hz SDR; captures/20261202-1955-video-info-ha-log.log):

    SSINFSIGRES ?  -> SSINFSIGRES I4K24   input resolution + refresh rate
                      SSINFSIGRES O4K24   output (to the TV/projector)
    SSINFSIGHDR ?  -> SSINFSIGHDR I---    input HDR format, "---" = none (SDR)
                      SSINFSIGHDR O---    output HDR format
    SSINFSIGFRL ?  -> SSINFSIGFRL I---    HDMI 2.1 FRL link rate, "---" = none (TMDS)
                      SSINFSIGFRL O---
    SSINFSIGCOS ?  -> SSINFSIGCOS 33      colour space, one digit for input, one for output
    SSINFSIGPIX ?  -> SSINFSIGPIX 11      pixel depth, one digit for input, one for output
    SSINFSIGECI ?  -> SSINFSIGECI 00      extended colorimetry (BT.2020?), not decoded
    SSINFSIGGMS ?  -> SSINFSIGGMS 00000000  gaming flags (ALLM/QMS/QFT?), not decoded

Decoded from the receiver's on-screen Video info at the same time:
    SDR 4K24 (Apple TV):    YCbCr 4:4:4, 8 bits in and out   -> PIX 11 (COS not read)
    SDR 4K50 (Apple TV):    YCbCr 4:4:4 in and out           -> COS 22, PIX 11
    Dolby Vision 4K24:      RGB, 8 bits in and out           -> COS 33, PIX 11
    HDR10 4K50 (YouTube):   (screen not read)                -> PIX 22
Codes not yet matched to the screen are shown as "Code n".
The I/O order of the two digits is assumed (input first): so far both were equal.
The receiver pushes these lines itself on signal changes (seen 2026-12-02 22:28).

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
INPUT_COLOR_SPACE = "video_input_color_space"
OUTPUT_COLOR_SPACE = "video_output_color_space"
INPUT_PIXEL_DEPTH = "video_input_pixel_depth"
OUTPUT_PIXEL_DEPTH = "video_output_pixel_depth"
COLORIMETRY = "video_colorimetry"
GAMING_FLAGS = "video_gaming_flags"

KEYS = (
    INPUT_RESOLUTION,
    OUTPUT_RESOLUTION,
    INPUT_HDR,
    OUTPUT_HDR,
    INPUT_FRL,
    OUTPUT_FRL,
    INPUT_COLOR_SPACE,
    OUTPUT_COLOR_SPACE,
    INPUT_PIXEL_DEPTH,
    OUTPUT_PIXEL_DEPTH,
    COLORIMETRY,
    GAMING_FLAGS,
)

# name in the line -> (key for "I", key for "O")
_IN_OUT = {
    "RES": (INPUT_RESOLUTION, OUTPUT_RESOLUTION),
    "HDR": (INPUT_HDR, OUTPUT_HDR),
    "FRL": (INPUT_FRL, OUTPUT_FRL),
}

# Two-digit codes: name -> (input key, output key, digit -> text).
_DIGITS = {
    "COS": (INPUT_COLOR_SPACE, OUTPUT_COLOR_SPACE, {"2": "YCbCr 4:4:4", "3": "RGB"}),
    "PIX": (INPUT_PIXEL_DEPTH, OUTPUT_PIXEL_DEPTH, {"1": "8 bits"}),
}

# Codes kept as sent (diagnostic).
_RAW = {"ECI": COLORIMETRY, "GMS": GAMING_FLAGS}

# Read-only queries with a verified reply. Sent after setup and again after
# input/signal changes, in case the change came without a full push.
VIDEO_QUERIES = (
    "SSINFSIGRES ?",
    "SSINFSIGHDR ?",
    "SSINFSIGCOS ?",
    "SSINFSIGPIX ?",
    "SSINFSIGFRL ?",
    "SSINFSIGECI ?",
    "SSINFSIGGMS ?",
)

NONE_VALUE = "---"

# "---" means "nothing" here; what to show for it.
_NONE_TEXT = {"HDR": "SDR", "FRL": "TMDS"}

# HDR names as the receiver sends them ("HDR10" and "Dolby Vision" verified).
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


def _digit_text(names: dict[str, str], digit: str) -> str | None:
    if digit == "0":
        return None  # assumed: no signal
    return names.get(digit, f"Code {digit}")


def parse_video_lines(event: str, parameter: str) -> list[tuple[str, str | None]]:
    """Return the (key, value) pairs in a video info line (empty if not one).

    The two-digit lines (COS, PIX) give an input and an output value.
    """
    if event != "SS":
        return []
    param = parameter.strip()
    if not param.startswith("INFSIG"):
        return []
    name, _, value = param[6:].partition(" ")
    value = value.strip()
    if name in _DIGITS:
        in_key, out_key, names = _DIGITS[name]
        if len(value) != 2 or not value.isdigit():
            return []
        return [
            (in_key, _digit_text(names, value[0])),
            (out_key, _digit_text(names, value[1])),
        ]
    if name in _RAW:
        return [(_RAW[name], value or None)]
    if name not in _IN_OUT or not value or value[0] not in "IO":
        return []
    key = _IN_OUT[name][0 if value[0] == "I" else 1]
    return [(key, _format(name, value[1:]))]


def parse_video(event: str, parameter: str, key: str) -> tuple[bool, str | None]:
    """Return (found, value) for one key in a video info line."""
    for found_key, value in parse_video_lines(event, parameter):
        if found_key == key:
            return True, value
    return False, None


def parse_line(line: str) -> list[tuple[str, str | None]]:
    """Parse a full telnet line. For tests and tools."""
    return parse_video_lines(line[:2], line[2:])
