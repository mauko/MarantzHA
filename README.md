# denonavr-dirac-ha

Extends the Home Assistant Denon/Marantz (`denonavr`) integration with the active Dirac Live filter slot
and other receiver settings. Target device: Marantz AV 20 at 10.1.1.22.

Start here: `CLAUDE.md` (context and rules), `docs/PLAN.md` (phases), `docs/protocol-notes.md`.

Quick start (Phase 0), in PowerShell from the repo root:
```powershell
# 1. In HA, disable the "AV 20" Denon AVR integration entry (receiver allows only one telnet connection)
.\tools\run_probe.ps1 -Note first-probe
#    (or: python tools/telnet_probe.py 10.1.1.22 --listen 120 --note first-probe)
# 2. While it listens: change input, Dirac slot and sound mode on the remote
# 3. Re-enable the integration in HA
```
If PowerShell blocks the .ps1 script, run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

## Install the custom component (Phase 1)

### With HACS (recommended)
1. HACS > the three-dot menu (top right) > **Custom repositories**.
2. Repository: `https://github.com/maukora/MarantzHA`, type **Integration** > **Add**.
3. Open "Denon AVR with Dirac Live (AV 20)" in HACS > **Download**, then restart Home Assistant.
4. HA shows a "custom integration overrides core denonavr" warning in the log. That's expected.

### Manually
Copy `custom_components/denonavr/` to `/config/custom_components/denonavr/` and restart.

### Notes
It overrides the built-in integration (same domain), so the existing "AV 20" entry keeps working. It is
a copy of HA **2026.12.2**: after an HA update, refresh it from the new core version before restarting
(or uninstall it in HACS to go back to the built-in one). The integration's "Use Telnet connection"
option must be on for the Dirac select.

### HEOS track info on the AV 20 player
When the core HEOS integration is set up, `media_player.av_20` shows what HEOS is playing (cover art,
title, artist, album, track position) while a HEOS/network input is selected. The HEOS player is found
by the receiver's serial number (attribute `heos_entity_id`). Nothing extra connects to the receiver:
the data comes from the HEOS entity in HA.

### Firmware version
`sensor.av_20_firmware_version` (diagnostic) shows the receiver's firmware, e.g. "3.139.175", and the
version is also shown on the AV 20 device page. The receiver doesn't report it over telnet, so it is read
from the HEOS device in HA (same serial match as above) and follows it when HEOS updates the device. It
works without the telnet option, and is unavailable if the core HEOS integration isn't set up. Use its
history or a state trigger to see when the firmware changed. It doesn't tell whether new firmware is
available.

### Entities added (all push-updated over telnet; need "Use Telnet connection")
| Entity | What it shows | From |
|---|---|---|
| `select.av_20_dirac_live_filter` | Active Dirac slot, labelled with the Dirac Live filter names | `PSDIRAC`, `OPDLSSL*` |
| `binary_sensor.av_20_dirac_live_active` | On when a filter is really applied (off in Direct/Pure Direct or Dirac Off) | `PSDIRAC` + `MS` |
| `sensor.av_20_input_audio_format` | Incoming format, e.g. "Dolby Atmos", "PCM" | `SYSDA` |
| `sensor.av_20_decoded_mode` | What the receiver decodes, e.g. "Multi Ch In" | `SYSMI` |
| `sensor.av_20_input_signal` | Signal type (attribute `code`) | `SSINFAISSIG` |
| `sensor.av_20_sample_rate` | Sample rate in kHz | `SSINFAISFSV` |
| `sensor.av_20_smart_select_group` | Movie / Music / Game | `SSSMG` |
| `sensor.av_20_sound_mode_raw` | Sound mode as the receiver names it | `MS` |
| `sensor.av_20_active_speakers` / `_input_channels` | Speakers playing now / channels present in the input signal (attribute `pattern` = one digit per channel: 0 none, 1 idle, 2 active) | `OPINFASP`, `OPINFINS` |
| `binary_sensor.av_20_auto_lip_sync`, `sensor.av_20_auto_lip_sync_delay` | Auto lip sync on/off and its current value (ms) | `OPALSSET`, `OPALSVAL` |
| `number.av_20_subwoofer_level`, `_lfe_level`, `_bass`, `_treble` | Sub level (±12 dB), LFE level (0…−10 dB), bass/treble (±6 dB; setting one turns tone control on). **These change what you hear.** | `PSSWL`, `PSLFE`, `PSBAS`, `PSTRE` |
| `switch.av_20_tone_control`, `select.av_20_dynamic_range_compression` | Tone control on/off, DRC Auto/Low/Medium/High/Off | `PSTONE CTRL`, `PSDRC` |
| `number.av_20_<speaker>_trim` | Channel volume trims (±12 dB), one per channel the receiver reports for the current mode | `CV*` |
| `sensor.av_20_speaker_layout` | Configured layout, e.g. "7.1.4" (ear level . sub outputs . heights). Attribute `speakers`: per speaker its group, nominal azimuth/elevation and x/y, `playing` (from `OPINFASP`), level, delay and relative distance. For dashboards, see `docs/dashboard-speaker-layout.md` | `SSSDE*`, `SSLEV*`, `OPINFASP` |
| `sensor.av_20_input_source` | Selected input, e.g. "APPLE TV" (also the media player's `source`) | `SI` |
| `sensor.av_20_audio_delay` | Audio delay in ms (per input) | `PSDELAY` |
| `select.av_20_display_dimmer` | Front display brightness | `DIM` |
| `select.av_20_speaker_preset` | Speaker preset 1/2 (changes what you hear) | `SPPR` |
| `binary_sensor.av_20_setup_menu_open` | Setup menu open on screen | `MNMEN` |
| `sensor.av_20_<speaker>_level` | Per-speaker channel level (dB), one per configured speaker; Dirac stores these per filter | `SSLEV*` |
| `sensor.av_20_<speaker>_delay` | Per-speaker Dirac delay (ms) while a Dirac filter is active, with a `relative_acoustic_distance_m` attribute (extra distance vs the acoustically closest speaker) | `SSSDE*` + `SSSDESTP 01S` |
| `sensor.av_20_<speaker>_distance` | Per-speaker distance (m) while Dirac is Off. The delay sensors are unavailable and hidden while Dirac is Off, and the distance sensors while a filter is on | `SSSDE*` + `SSSDESTP 01M` |
| `select.av_20_sound_mode` | Sound mode, limited to the modes the receiver offers for the current signal (attributes: `group` Movie/Music/Game/Pure, `modes`, `not_selectable`). Restored after an HA restart. **Changes what you hear**; the MS commands behind it are from the protocol and not yet tried on the AV 20 | `OPSMLALL` |
| `select.av_20_m_dax` | M-DAX compressed audio restorer Off/Low/Medium/High | `PSMDAX` |
| `select.av_20_sleep_timer` | Sleep timer: Off or 15–120 min (shows the minutes left when the receiver reports them) | `SLP` |
| `switch.av_20_tactile_transducer` | Tactile transducer on/off, attribute `level_db` | `CVTTR` |
| `select.av_20_hdmi_monitor_output`, `select.av_20_video_processing_mode` | HDMI monitor out (Auto/1/2), video processing (Auto/Game/Movie/Bypass) | `VSMONI`, `VSVPM` |
| `sensor.av_20_hdmi_output_resolution_setting` | Output resolution setting for the current input (diagnostic) | `VSSCH` |

The Dirac select falls back to "Slot n" until the receiver pushes the names (e.g. after an input
change). The receiver has no known query for `SYSDA`/`SYSMI`, so those show "unknown" after an HA
restart until the next signal change.

## Second probe: speaker setup
Crossovers, speaker sizes and subwoofer settings weren't in the first probe. To capture them,
disable the "AV 20" entry in HA, then run (read-only `?` queries only):
```powershell
.\tools\run_probe.ps1 -Note speakers -Set speakers -Listen 60
```
Re-enable the entry afterwards and commit the new file in `captures/`.

## Tests
```
pip install pytest                      # parser tests only (Python 3.11+)
pytest tests/test_dirac_slots.py
pip install -r requirements_test.txt    # + Home Assistant entity tests (Python 3.14)
pytest
```

## License
Apache License 2.0, the same as Home Assistant. `custom_components/denonavr/` is based on the Home
Assistant core `denonavr` integration (© Home Assistant contributors, Apache-2.0).
