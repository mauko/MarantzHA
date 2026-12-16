"""Track the receiver's list of sound modes that are valid right now (OPSMLALL).

After a signal or input change the AV 20 pushes the sound modes it offers for
the current signal, grouped by the remote's Movie/Music/Game/Pure buttons
(captures/20261122-2230-snd-probe.log):

    OPSMLALL MOV010Stereo
    OPSMLALL MOV021Dolby Atmos       <- last digit 1 = currently selected
    OPSMLALL MOV030Multi Ch Stereo
    OPSMLALL MUS040Stereo
    ...
    OPSMLALL PUR110Pure Direct
    OPSMLALL END

Layout after "SMLALL ": group (3 letters), position (2 digits), selected (1 digit), name.
No query command is known, so the last list is restored after an HA restart.

No Home Assistant imports.
"""

from __future__ import annotations

from dataclasses import dataclass

GROUP_NAMES = {"MOV": "Movie", "MUS": "Music", "GAM": "Game", "PUR": "Pure"}

# Display name -> MS command. From the Denon/Marantz protocol, NOT yet tried
# on the AV 20. Modes missing here are listed but can't be selected from HA.
MODE_COMMANDS = {
    "Stereo": "MSSTEREO",
    "Direct": "MSDIRECT",
    "Pure Direct": "MSPURE DIRECT",
    "Multi Ch Stereo": "MSMCH STEREO",
    "Dolby Atmos": "MSDOLBY DIGITAL",
    "Dolby Surround": "MSDOLBY DIGITAL",
    "Dolby Audio": "MSDOLBY DIGITAL",
    "DTS:X": "MSDTS SURROUND",
    "DTS Surround": "MSDTS SURROUND",
    "DTS Neural:X": "MSNEURAL:X",
    "AURO-3D": "MSAURO3D",
    "AURO Surround": "MSAURO2DSURR",
}

_PREFIX = "SMLALL "


@dataclass(frozen=True)
class SoundModeEntry:
    """One line of the list."""

    group: str
    position: int
    selected: bool
    name: str


def parse_entry(parameter: str) -> SoundModeEntry | None | bool:
    """Parse the part after "OP".

    Returns an entry, True for the END line, or None for unrelated lines.
    """
    if not parameter.startswith(_PREFIX):
        return None
    body = parameter[len(_PREFIX) :].rstrip()
    if body == "END":
        return True
    if len(body) < 7 or body[:3] not in GROUP_NAMES:
        return None
    pos, sel = body[3:5], body[5]
    if not pos.isdigit() or sel not in "01":
        return None
    return SoundModeEntry(body[:3], int(pos), sel == "1", body[6:].strip())


class SoundModeList:
    """Collects OPSMLALL blocks; exposes the finished list."""

    def __init__(self) -> None:
        """Start empty."""
        self.entries: list[SoundModeEntry] = []
        self._pending: list[SoundModeEntry] = []

    def handle_op_parameter(self, parameter: str) -> bool:
        """Feed one OP parameter. Returns True when a block has finished."""
        parsed = parse_entry(parameter)
        if parsed is None:
            return False
        if parsed is True:
            if not self._pending:
                return False
            self.entries = self._pending
            self._pending = []
            return True
        # A new block starts at position 1; drop a half-received one.
        if parsed.position == 1:
            self._pending = []
        self._pending.append(parsed)
        return False

    @property
    def selected(self) -> SoundModeEntry | None:
        """The entry marked selected, if any."""
        return next((e for e in self.entries if e.selected), None)

    @property
    def options(self) -> list[str]:
        """Unique mode names in list order."""
        seen: list[str] = []
        for entry in self.entries:
            if entry.name not in seen:
                seen.append(entry.name)
        return seen

    def selectable(self, name: str) -> bool:
        """Whether HA knows the command for this mode."""
        return command_for(name) is not None

    def as_attributes(self) -> dict[str, object]:
        """State attributes (also used to restore after a restart)."""
        sel = self.selected
        return {
            "group": GROUP_NAMES.get(sel.group) if sel else None,
            "modes": [
                {
                    "group": GROUP_NAMES[e.group],
                    "position": e.position,
                    "name": e.name,
                    "selected": e.selected,
                }
                for e in self.entries
            ],
        }

    def restore_from_attributes(self, attrs: dict[str, object]) -> None:
        """Rebuild the list from restored state attributes."""
        codes = {v: k for k, v in GROUP_NAMES.items()}
        entries = []
        for item in attrs.get("modes") or []:
            try:
                entries.append(
                    SoundModeEntry(
                        codes[item["group"]],
                        int(item["position"]),
                        bool(item["selected"]),
                        str(item["name"]),
                    )
                )
            except (KeyError, TypeError, ValueError):
                return
        self.entries = entries


def command_for(name: str) -> str | None:
    """MS command for a mode name, or None when unknown."""
    if name in MODE_COMMANDS:
        return MODE_COMMANDS[name]
    if name.startswith("Dolby Audio"):
        return MODE_COMMANDS["Dolby Audio"]
    return None
