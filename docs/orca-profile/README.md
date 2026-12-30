# OrcaSlicer profile for this printer (Voron 2.4 350 + BoxTurtle + Klippain + Happy Hare 4)

**Status (2026-12-29): validated by slicing `FT Pi frame deck mount.3mf` with OrcaSlicer 2.5.5.**
The three profiles below are the settings used for that slice. The print is staged, not a completed physical validation.
Always run `python tools/gcode_lint.py FILE.gcode` on the output before sending it to the printer.

Files: `machine.json`, `process.json`, `filament.json` (built from the stock Voron 2.4 350 / 0.20 standard / PolyLite ABS
profiles by `tools/make_orca_profile.py`), `test_box_25mm.stl` (25 x 25 x 3.2 mm, centred on the bed).
Import the JSONs with File > Import > Import Configs. The machine is `Voron 2.4r2 350 0.4 nozzle`, the process is
`Voron24 0.20 standard`, and the filament is `PolyLite ABS @Voron24`.

Regenerate from a v2.5.5 source checkout (installed system profiles are packed as `.opc`, not loose JSON):

```text
python tools/make_orca_profile.py docs/orca-profile <OrcaSlicer source>/resources/profiles
```

## What the installed config requires (read from the live printer, not the stock profile)
- **Machine start G-code** (Klippain `START_PRINT`; the chamber parameter is `CHAMBER`, not `CHAMBER_TEMP`):
  The exact template is in `machine.json`: it passes bed/nozzle/chamber temperatures, `SOAK=8`, `SYNC_MMU_EXTRUDER=1`,
  `CHECK_GATES=1`, `MATERIAL`, adaptive-mesh `SIZE`, `INITIAL_TOOL`, `TOOLS_USED=!referenced_tools!`, and `TOTAL_LAYER`.
  Klippain skips the timed bed soak when the bed is already warm; it still waits for the bed setpoint.
  `MATERIAL` must be one of PLA / PET / ABS / TPU; the template maps PETG to PET, PLA+ to PLA, and ABS+ to ABS.
  The material table sets pressure advance (PLA 0.0324, ABS 0.0300) and
  retraction at print start.
- **End G-code:** `END_PRINT` (retract, hot nozzle wipe, heaters off, MMU unload on end).
- **Firmware retraction is enabled** (`firmware_retraction_enabled`, `[firmware_retraction]` in Klipper): tick
  "Use firmware retraction" so the slicer emits `G10`/`G11`; `START_PRINT` sets the length from the material (PLA 0.75).
- **Tool change G-code:** `T[next_extruder]`. Happy Hare does the tip form, cut, unload, load and purge. In the slicer turn OFF:
  prime/wipe tower, ramming, cooling moves, loading/unloading moves and retraction on filament change; pass no purge volume.
- **No other heating or homing commands:** `START_PRINT` homes, levels (QGL), meshes (adaptive from `SIZE`) and wipes by itself.
- `!referenced_tools!` is replaced by the Happy Hare file preprocessor on upload (`[mmu_server] enable_file_preprocessor`).
- Limits: Z max 310 (profile uses 300), accel Y <= 3500 (input shaper MZV 35.8 Hz), X up to ~7000, travel 400 mm/s.
  Process accelerations are 3000 default / 2500 outer wall / 1000 first layer / 6000 travel; corner velocity is 5 mm/s.
- Layer change G-code sets `SET_PRINT_STATS_INFO CURRENT_LAYER`.
- Do not add `SET_PRESSURE_ADVANCE` in the slicer; the material table owns it until it is calibrated.

## Differences from the old 2023 preset ("Voron 2.4r2 350 0.4 nozzle", ERCF v1.3b / Happy Hare v3)
The old preset is still in `%APPDATA%\OrcaSlicer\user\<id>\machine`. Do not reuse its G-code as is:
- `change_filament_gcode` used `T[next_extruder] STANDALONE=1 CHECK_ONLY=1` and `_SET_LOC_AFTER_TOOLCHANGE`. The installed
  Happy Hare v4 defines `T0..T11` as plain `MMU_CHANGE_TOOL TOOL=n` and `_SET_LOC_AFTER_TOOLCHANGE` no longer exists
  (it would raise "Unknown command"). Use `T[next_extruder]`.
- Start G-code now requests `SOAK=8`, checks the referenced gates, and passes the initial filament's chamber target and `TOTAL_LAYER`.
- Chamber and filtration: the printer has a chamber sensor and the Nevermore (`fan_generic filter`). Keep "Support controlling chamber
  temperature" and "Support air filtration" on. Klippain does the chamber soak from `START_PRINT CHAMBER=` and starts the Nevermore with
  `START_FILTER` at the material's `filter_speed` (PLA 0, ABS 80 in `variables.cfg`; stays on 600 s after the print). `slicer_compat.cfg`
  defines no-op `M141`/`M191` so slicer-emitted chamber commands cannot stop a print. Leave the filament's own air-filtration option off (it would emit `M106 P3`).
- Machine accel limits were 15000-20000; the installed input shapers (X EI 63.2 Hz, Y MZV 35.8 Hz) limit Y to ~3500, X to ~7000.
- Retraction was slicer-side (0.3 mm); the installed Klippain enables firmware retraction (G10/G11, length from the material table).
- This process disables the prime tower and uses 4 walls, 40% cubic infill, 5 top/bottom layers and a 5 mm outer brim.
  It is for single-colour mechanical parts; multi-colour parts need a separately validated purge strategy.

## ABS and staging
The PolyLite ABS preset uses 245 C nozzle, 100 C bed, 40 C chamber, and the manufacturer's 1.12 g/cm3 density.
Firmware owns pressure advance and retraction; no filament-start code overrides them.
Do not keep the legacy `chamber_temperatures` key alongside `chamber_temperature`: Orca's migration can replace the target with zero.

Sync filaments against Moonraker to get the real gate colours and presets. Gate 0 / Orca filament 1 is spool 84, PolyLite ABS Teal;
the MMU tool-to-gate map must stay consistent with the project. See [Spoolman](../SPOOLMAN.md).

The mount project has three objects (deck mount and camera front/back), all on T0. Upload the sliced G-code through Moonraker
so Happy Hare replaces `!referenced_tools!`, and leave it in the **paused** job queue until ready to print.
Queueing/uploading is not starting a print and does not establish that the heat soak has completed.
Klippain's chamber wait has a timeout, not a hard temperature interlock: confirm the bed/chamber are ready before releasing the queue.

## Machine time cost (Basic information > Time cost = 0.90 $/h)
From `3dprint4me/lib/print-estimation/pricing-policy.js` `machineEconomics()` with the machine basis changed from the default $1000 to $2400
(everything else unchanged: 3 yr life, 10%/yr maintenance, 32 h/week x 52 weeks x 80% utilisation = 1331 productive h/yr, 0.20 kW at $0.15/kWh, 10% failure reserve):

| | $/h |
|---|---:|
| Depreciation ($2400 / 3 yr / 1331 h) | 0.601 |
| Maintenance (10% of basis per year) | 0.180 |
| Electricity (0.20 kW) | 0.030 |
| Base | 0.811 |
| **Per successful hour (/ 0.9)** | **0.901** |

Sensitivity: 0.30 kW average power gives 0.918; a 5 year life gives 0.634. The repo default machine ($1000) is 0.395. Filament cost stays at the repo's PLA fallback of $20/kg.
