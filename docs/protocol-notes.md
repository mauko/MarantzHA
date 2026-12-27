# Protocol notes: Marantz AV 20 (Denon/Marantz telnet protocol)

Verified on Markus's AV 20 at 10.1.1.22 from `captures/20261122-2227-first-probe.log` and
`captures/20261122-2230-snd-probe.log`. ✅ = seen on AV 20 · ❌ = no reply · ❓ = unverified

## Dirac Live ✅ (main goal)
| Line | Meaning |
|---|---|
| `PSDIRAC ?` → `PSDIRAC 1` | Active slot: `1` / `2` / `3` / `OFF`. Also **pushed as an event** whenever the slot changes. |
| `OPDLSSL1NAME ALeft-HigherLowerShelfs` | **Filter name of slot 1**, right-padded with spaces (strip it). Empty name = empty slot. |
| `OPDLSSL1IMP ON` | Slot has a filter imported (`ON`/`OFF`). |
| `OPDLSSL1TYP ART` | Filter type: `ART` (Dirac Live Active Room Treatment); `NSA` seen on the empty slot (probably "not set"). Other values may exist (e.g. room correction only, bass control). |
| `OPDLS END` | End of the slot block. |

- The OPDLS block (slots 1–3) is **pushed unprompted** after input, sound mode and signal changes, and
  after leaving the setup menu. A direct query command is unknown. Try `OPDLS ?` (read-only).
- Markus's slots: 1 = "ALeft-HigherLowerShelfs" (ART), 2 = "ArendalLeft" (ART), 3 = empty.
- A slot change is followed by a full dump of `SSLEV*` (channel levels), `SSTTL*` (test tone levels) and
  `SSSDE*` (speaker distances, e.g. `SSSDEFL 0121`). Dirac stores levels and distances per filter. With
  `PSDIRAC OFF` the values were the generic ones (`SSSDEFL 0260`, `SSSDESTP 01M` vs `01S`).
- The slot is stored per input. `SI…` changes come with a new `PSDIRAC`/`OPDLS` state.
- ✅ **Correction:** the slot names ARE available over telnet, so no user-configured labels are needed.

## Speaker levels and distances ✅ (pushed after each Dirac slot change)
| Line | Meaning |
|---|---|
| `SSLEVFR 535` … `SSLEV END` | Channel level: 2 digits = whole dB, 3 = tenths, 50 = 0 dB (`535` = +3.5 dB, `46` = −4 dB). Sent for all 33 possible channels. |
| `SSSDEFL 0260` / `0121` | Distance **or** delay, depending on the `SSSDESTP` line that ends the block. Only sent for configured speakers, so it tells which speakers exist. |
| `SSSDESTP 01M` / `01S` | ✅ Unit marker. `01M` (Dirac Off): values are distances in cm (`0260` = 2.60 m). `01S` (Dirac filter): values are **delays in 0.1 ms** (`0121` = 12.1 ms). Verified against the receiver's settings print (16 Nov 2026): sub 0.0 ms, other channels 10.9–13.3 ms, same pattern as the telnet values (sub `0000`, SL largest, heights smallest). |
| `SSSDE ?` | ✅ Read-only query (verified 2026-11-23, sent via HA `denonavr.get_command`). Answers `SSSDE<ch>` for **all** 33 channels (unconfigured ones at defaults `0300`/`0360`), then `SSSDESTP`, then `SSSDE END`. |
| `SSSPC ?` | ✅ Read-only speaker config query (verified 2026-11-23). AV 20 answer: `SSSPCFRO YES`, `SSSPCCEN YES`, `SSSPCSUA YES`, `SSSPCSBK YES`, `SSSPCSBK 2SP`, `SSSPCFRW NO`, `SSSPCSWM DRC`, `SSSPCSWL 2LR`, `SSSPCSWF 1SP`. `SWF` is the number of subwoofers (the SSSDE answer lists all four sub outputs). No height lines in the answer. |
| `SS2DSSDEFL 0121`, `SS2DSCLVFL 52` | Same for FL/FR in a second ("2DS") block, probably the 2-channel/Direct set. Not used yet. |
| `SSTTL*` | Test tone levels. Not used. |

A slot change only pushes `SSSDE<ch>` lines when the values change. Slot 1 → 2 (same delays) pushed
just `SSSDESTP 01S`. So HA asks `SSSDE ?` once after setup and only updates speakers it already knows from
a pushed dump. A full 32-channel dump can still arrive outside that query (seen in HA 2026-12-26 as a
"10.2.20" layout), so channels marked 0 in `OPINFASP` never get sensors, and existing ones are removed.

Dirac delays: the sub is the 0 ms reference (its own latency), so the common ~12 ms offset is not
distance. Only the differences matter: a larger delay = acoustically closer, 1 ms ≈ 0.343 m. HA shows
this as `relative_acoustic_distance_m` on the delay sensors (vs the channel with the largest delay,
subs left out).

Crossovers / speaker sizes: not seen. Queries to try in the second probe (`--set speakers`).
Expected values from Markus's settings print (16 Nov 2026), to decode the probe's replies:

| Setting | Value |
|---|---|
| Front | Full Range |
| Center | 60 Hz |
| Surround | 100 Hz |
| Surround Back | 70 Hz |
| Heights | 100 Hz |
| Subwoofer output | LFE + Main |
| LFE LPF | 80 Hz |
| Bass Extraction LPF | 80 Hz (multichannel) / 40 Hz (2ch) |
| Subwoofer level adjust | −3.5 dB (set by Dirac) |

Note: these are from before the 20 Nov changes (new sub position and Dirac run), so the crossovers may
have changed since.

## Signal / format info ✅ (all pushed as events)
| Line | Meaning |
|---|---|
| `MSDOLBY ATMOS`, `MSDOLBY AUDIO-DD+`, `MSDOLBY AUDIO-DSUR`, `MSMULTI CH IN`, `MSSTEREO` | Sound mode (raw) |
| `SYSMI Dolby Atmos` / `SYSMI Multi Ch In` | Human-readable sound mode |
| `SYSDA Dolby Atmos` / `SYSDA PCM` / `SYSDA Unknown` | Input audio format (space-padded) |
| `SSINFAISSIG 25` | Signal code: 02=PCM, 04=DD+, 12=none/analog?, 16=WAV, 18=FLAC (HEOS/NET files), 25=Atmos, 34=IMAX DTS (map more as seen; unmapped codes show the SYSDA text in HA) |
| `SSINFAISFSV 48K` / `441` / `NON` | Sample rate (`441` = 44.1 kHz) |
| `OPINFASP 2222…` / `OPINFINS 1111…` | Per-channel bitmaps (active speakers / input channels); decode later |
| `SSSMG MOV`/`MUS` | Smart Select group (movie/music/game) |
| `OPSMLALL MOV021Dolby Atmos` … `OPSMLALL END` | Available sound modes for the current signal. After `SMLALL `: group (`MOV`/`MUS`/`GAM`/`PUR`), 2-digit position, `1` = selected, name. In HA as `select.av_20_sound_mode` (`sound_modes.py`); no query known |
| `MSSMART0` | Smart Select slot |

## Other settings ✅
`PSMULTEQ:OFF` (Audyssey off, as expected with Dirac), `PSDYNEQ OFF`, `PSREFLEV 0`, `PSDYNVOL OFF`,
`PSDRC OFF`, `PSLFE 00`, `PSBAS 50`, `PSTRE 50`, `PSTONE CTRL OFF`, `PSDELAY 162` (per input),
`PSLFC OFF`, `PSCNTAMT 04`, `PSGEQ OFF`, `PSHEQ OFF`, `PSSURLEV HEV`, `PSMDAX OFF`, `PSSWL 46`
(sub level), `SPPR 2` (speaker preset), `DIM DAR`, `VSMONI1`, `VSSCHAUTO`/`VSVPMAUTO`, `SDAUTO`,
`DCAUTO`, `CVTTR ON` / `CVTTR 50` (tactile), `CVFL 50`… `CVEND` (channel volumes), `SLPOFF`,
`MV225`, `MUON`/`MUOFF`, `MNMEN ON/OFF` (setup menu open/closed), `SSFUN<code> <name>` (input
renames), `SSHOS*` (HDMI/CEC settings), `SSPTSLSTHD*` (HDMI input assignments).

## Channel info and lip sync (in HA since 2026.11.2.10)
- `OPINFASP <32 digits>`: output speakers, one digit each: 0 = not set up, 1 = set up/idle, 2 = playing.
  DD+ 2.0 on the 7.1.4 layout: `22121111011000011000000000000000` (FL FR + SW play, 12 set up);
  Atmos: `22222222022000022000000000000000` (all 12 play). Position order beyond the first 8
  (FL FR C SW SL SR SBL SBR?) is not verified.
- `OPINFINS <20 digits>`: input signal channels, 2 = present (Atmos 7.1 bed: first 8 are 2).
- `OPALSSET ON|OFF` auto lip sync, `OPALSVAL 000` its value (ms, assumed), `OPALSDSP ON|OFF` unknown.
- Pushed on input/signal changes. `OPINFASP ?` and `OPINFINS ?` are read-only queries (verified 2026-12-18,
  `OPINF ?` gets no reply). After switching to NET the receiver pushed all-idle maps before the stream
  started and did not push them again when it began playing (only `SSINFAISFSV 441`), so HA re-asks
  both a few seconds after each `SSINFAISSIG`/`SSINFAISFSV`/`SI`/`PWON` line and at startup.

## Video signal info ✅ (read-only queries, verified 2026-12-02)
Sent through HA (`denonavr.get_command`) with Apple TV playing 4K 24 Hz SDR, and again at 22:26 with
4K 50 Hz HDR10 (`SSINFSIGRES I4K50`, `SSINFSIGHDR IHDR10` / `OHDR10`, `SSINFSIGPIX 22`;
`captures/20261202-2226-video-info-hdr10-ha-log.log`).
Capture: `captures/20261202-1955-video-info-ha-log.log`. In HA since 2026.11.2.14 (`video_status.py`).

| Query → answer | Meaning |
|---|---|
| `SSINFSIGRES ?` → `SSINFSIGRES I4K24`, `SSINFSIGRES O4K24` | Input (`I`) / output (`O`) resolution + refresh rate. Other formats (1080p etc.) not seen yet |
| `SSINFSIGHDR ?` → `SSINFSIGHDR I---`, `O---` | HDR format; `---` = none (SDR), `HDR10`, `Dolby Vision` (verified). HLG not seen yet |
| `SSINFSIGFRL ?` → `SSINFSIGFRL I---`, `O---` | HDMI 2.1 FRL rate; `---` = none (TMDS link) |
| `SSINFSIGCOS ?` → `SSINFSIGCOS 33` | Colour space, input digit + output digit (order assumed). `2` = YCbCr 4:4:4 (SDR 4K50, info screen 2026-12-03), `3` = RGB (Dolby Vision, info screen) |
| `SSINFSIGPIX ?` → `SSINFSIGPIX 11` / `22` | Pixel depth, input + output digit. `1` = 8 bits (SDR and DV, info screen). `2` seen on 4K50 HDR10 (10 or 12 bits, not confirmed) |
| `SSINFSIGECI ?` → `SSINFSIGECI 00` | Extended colorimetry (BT.2020?). Only `00` seen, even with Dolby Vision |
| `SSINFSIGGMS ?` → `SSINFSIGGMS 00000000` | Probably ALLM/QMS/QFT/VRR flags; info screen showed `-` for all |
| `VSSCH ?` → `VSSCHAUTO`, `VSVPM ?` → `VSVPMAUTO`, `VSMONI ?` → `VSMONI1` | HDMI output resolution setting, video processing mode, monitor out (settings, not signal) |

No reply: `SSINFSIG ?`, `SSINF ?`, `VSSC ?`, `VSASP ?` and `SSINFSIG` + CLS, CSP, COL, CLR, CLM, DEP, BIT,
BTD, CDP, DPT, CPS, CSC, COD, VRR, ALM, QMS, FMT, CON, SPC, ENC, HDC, DSC, ASP, HDM.
✅ Pushed by the receiver on signal changes (Dolby Vision start pushed HDR, COS, ECI, PIX, GMS, FRL,
but not RES). HA also re-asks 3 s after an input, power-on or audio signal (`SSINFAISSIG`) change.
Dolby Vision capture: `captures/20261202-2228-video-info-dolby-vision-ha-log.log`.
Receiver's on-screen info for SDR 4K24: YCbCr 4:4:4, 8 bits (COS not captured then).

## No reply on AV 20 ❌
`CV?` (no direct reply, but CV lines arrive as events), `PSRSZ ?`, `PSRSTR ?`, `ECO?`.

## Quirks
- `MVMAX` flips between values (`98`, `895`, `93`, `865`) constantly, so don't treat it as meaningful state.
- Lines arrive in bursts of 100+ lines. The parser must be line-buffered on `\r` and handle padding.

## Still to verify
- A query command for the OPDLS block (try `OPDLS ?`, `OPDLSSL ?`)
- More `SSINFAISSIG` codes (DTS, DTS:X, TrueHD, PCM 2ch vs multich)
- Other `OPDLSSL*TYP` values (filter without ART)
- Video: other `SSINFSIGCOS` codes (YCbCr 4:2:2 / 4:2:0), `SSINFSIGPIX 2`/`3` (10/12 bits),
  `SSINFSIGRES` for 1080p, HLG, and the meaning of `ECI` and `GMS`
