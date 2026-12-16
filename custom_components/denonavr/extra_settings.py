"""Parse telnet lines for sleep timer, M-DAX, tactile transducer and video settings.

Lines seen on a Marantz AV 20 (captures/20261122-*.log):

    SLPOFF              sleep timer off (SLP030 = 30 minutes left)
    PSMDAX OFF          M-DAX compressed audio restorer: OFF/LOW/MID/HI
    CVTTR ON            tactile transducer on/off
    CVTTR 50            tactile transducer level, 50 = 0 dB like channel levels
    VSMONI1             HDMI monitor output: 1 / 2 / AUTO
    VSVPMAUTO           video processing mode: AUTO/GAME/MOVI/BYP
    VSSCHAUTO           HDMI output resolution (scaler) setting: AUTO/OFF/4K/...

No Home Assistant imports.
"""

from __future__ import annotations

from .speakers import parse_level

SLEEP_TIMER = "sleep_timer"
MDAX = "mdax"
TACTILE_TRANSDUCER = "tactile_transducer"
TACTILE_TRANSDUCER_LEVEL = "tactile_transducer_level"
HDMI_MONITOR = "hdmi_monitor"
VIDEO_PROCESSING = "video_processing_mode"
HDMI_RESOLUTION = "hdmi_output_resolution"

MDAX_OPTIONS = {"OFF": "Off", "LOW": "Low", "MID": "Medium", "HI": "High"}
MDAX_CODES = {name: code for code, name in MDAX_OPTIONS.items()}

HDMI_MONITOR_OPTIONS = {"AUTO": "Auto", "1": "HDMI 1", "2": "HDMI 2"}
HDMI_MONITOR_CODES = {name: code for code, name in HDMI_MONITOR_OPTIONS.items()}

VIDEO_PROCESSING_OPTIONS = {"AUTO": "Auto", "GAME": "Game", "MOVI": "Movie", "BYP": "Bypass"}
VIDEO_PROCESSING_CODES = {name: code for code, name in VIDEO_PROCESSING_OPTIONS.items()}

# Only AUTO and OFF seen on the AV 20; the rest are from the Denon protocol.
HDMI_RESOLUTION_NAMES = {
    "AUTO": "Auto",
    "OFF": "Off",
    "48P": "480p/576p",
    "10I": "1080i",
    "72P": "720p",
    "10P": "1080p",
    "10P24": "1080p 24 Hz",
    "4K": "4K",
    "4KF": "4K 60/50 Hz",
    "8K": "8K",
}

# Sleep timer choices in minutes. 0 = off. The receiver accepts 1-120.
SLEEP_CHOICES = (0, 15, 30, 45, 60, 90, 120)

EXTRA_QUERIES = ("SLP?", "PSMDAX ?", "VSMONI ?", "VSVPM ?", "VSSCH ?")


def parse_extra(event: str, parameter: str) -> tuple[str, object] | None:
    """Parse one telnet event into (key, value), or None."""
    param = parameter.strip()
    if event == "SLP":
        if param == "OFF":
            return SLEEP_TIMER, 0
        if param.isdigit():
            return SLEEP_TIMER, int(param)
        return None
    if event == "PS":
        name, _, value = param.partition(" ")
        if name == "MDAX" and value in MDAX_OPTIONS:
            return MDAX, MDAX_OPTIONS[value]
        return None
    if event == "CV":
        if param in ("TTR ON", "TTR OFF"):
            return TACTILE_TRANSDUCER, param.endswith("ON")
        if param.startswith("TTR ") and (level := parse_level(param[4:])) is not None:
            return TACTILE_TRANSDUCER_LEVEL, level
        return None
    if event == "VS":
        if param.startswith("MONI"):
            code = param[4:]
            if code in HDMI_MONITOR_OPTIONS:
                return HDMI_MONITOR, HDMI_MONITOR_OPTIONS[code]
            return None
        if param.startswith("VPM"):
            code = param[3:]
            if code in VIDEO_PROCESSING_OPTIONS:
                return VIDEO_PROCESSING, VIDEO_PROCESSING_OPTIONS[code]
            return None
        if param.startswith("SCH") and param[3:]:
            code = param[3:]
            return HDMI_RESOLUTION, HDMI_RESOLUTION_NAMES.get(code, code)
    return None


def sleep_option(minutes: int | None) -> str | None:
    """0 -> "Off", 30 -> "30 min"."""
    if minutes is None:
        return None
    return "Off" if minutes == 0 else f"{minutes} min"


def sleep_command(option: str) -> str:
    """"Off" -> "SLPOFF", "30 min" -> "SLP030"."""
    if option == "Off":
        return "SLPOFF"
    minutes = int(option.split()[0])
    if not 1 <= minutes <= 120:
        raise ValueError(f"Sleep timer out of range: {minutes}")
    return f"SLP{minutes:03d}"
