# Calibration wizards

The printer measures what it can and asks only for what no sensor sees. One state machine in Klipper
(`klipper_extras/cal_wizard/`) runs every wizard; the screens only show it.

| Where | How |
|---|---|
| KlipperScreen | **Calibrate** on the main page. During a print it is in the print menu (live first layer only) |
| Mainsail | macro `CALIBRATE` (dialogs), `WIZARD=<name>` for a single one |
| Mini12864 | **Calibrate > Wizards**; ERCF and BoxTurtle ones under **ERCF > ERCF calibrate** |
| Console / macros | `CAL_WIZARD` lists them. `START=<name>`, `ANSWER=<id>`, `VALUE=<number>`, `ADJUST=<+/->`, `CANCEL=1`, `UNDO=1`. Also `CAL_TOO_SLOW`, `CAL_GOOD`, `CAL_TOO_FAST`, `CAL_MEASURED VALUE=` |

`CAL_WIZARD START=setup` (the **Guided setup** button) walks through everything not done yet, in the order below.

## 3D guides

Wizard steps show a short 3D film of what to do or what to look for, made from the CAD of this machine. Tap it to enlarge.
Steps that show a graph, and the ones that save a result, have none.

- **All of them without starting anything:** KlipperScreen > Calibrate > **Guides**, or `http://<printer>/server/guide/` in a browser
  (**Guides** in Mainsail's menu). A link can point at one: `/server/guide/#z_offset`.
- **Problems** found by the [printer guard](PRINTER_GUARD.md) have a **Show me** button where a film helps.
- While a wizard moves or heats the printer, and during a print, the page shows a still picture only, so that the Pi keeps its time for Klipper.
- Mainsail's own dialogs can show text only. Keep the web page open beside them.
- Colours, spools and prints in the films are examples. How they are made, and the credits: [tools/explainers](../tools/explainers/README.md).

## What each one does

"Simulated" = the logic passed against a simulated printer with known errors built in (`tools/test_cal_wizard.py`).
**No wizard that moves or heats has run on the real printer yet.** Only `sensors` has. Stay next to the machine for each first run.

| Wizard | Measured with | You do | Saved in | Tested |
|---|---|---|---|---|
| `sensors` | every sensor, TMC driver and lane switch | nothing | - | real printer |
| `motors` | - | confirm each motor and fan | - | simulated |
| `homing` | motor step counts against travel | nothing | - | simulated |
| `level` | probe | nothing | - | simulated |
| `z_offset` | probe | too high / good / too low on paper | `[probe] z_offset` | simulated |
| `pid_bed`, `pid_hotend` | thermistor; then 1 min hold check | pick a temperature | `pid_*` | simulated |
| `belts` | accelerometer | turn the tensioner it names | - | simulated |
| `shaper` | accelerometer | nothing | `[input_shaper]` | simulated |
| `vibration_baseline` | accelerometer | pick a bed temperature | `printer_health.json`, for the [quick check](PRINTER_GUARD.md) before a print | simulated |
| `vibration` | accelerometer | nothing | shown: speeds to avoid in the slicer | simulated |
| `limits` | motor step counts after fast loops | pick acceleration or speed | `[printer] max_accel` / `max_velocity` | simulated |
| `bed_mesh` | probe | pick bed temperature | - (START_PRINT meshes each print) | simulated |
| `extruder` | - | ruler: what is left of 120 mm | `[extruder] rotation_distance` | simulated |
| `selector` | selector homing travel | centre it on each gate by hand | Happy Hare | simulated |
| `selector_speed` | selector step counts | nothing | `selector_move_speed` | simulated |
| `servo` | encoder | pick a gate | Happy Hare | simulated |
| `gear` | - | ruler: 200 mm at gate 0 | Happy Hare | simulated |
| `encoder`, `gates` | encoder against gate 0 | nothing | Happy Hare | simulated |
| `bowden` | encoder, touching the extruder gears | pick a gate | Happy Hare | simulated |
| `mmu_speed` | encoder slip | pick a gate | `gear_*_speed` | simulated |
| `lane_switches` | both switches of a lane | take filament out, put it back | -, says which switch to move | simulated |
| `feeder` | encoder, servo up | nothing | `[mmu_stepper bt_feed_N] rotation_distance` | simulated |
| `feeder_current` | encoder slip | pick the heaviest spool | `run_current`, all lanes, at most 0.9 A (motors: 1.0 A) | simulated |
| `wheels` | none, the wheels have no sensor | too slow / good / too fast | `[bt_follow]` | simulated |
| `residual` | - | blob / a little / nothing | `toolhead_residual_filament` | simulated |
| `temperature` | - | pick a tower band | shown: enter in Orca | simulated |
| `max_flow` | - (with the MMU in step the encoder only sees its own gear) | smooth / clicking or thin, per speed | shown: enter in Orca | simulated |
| `pressure_advance` | - | pick a line, twice | `variables.cfg`, per material | simulated |
| `retraction` | - | pick a tower band | `variables.cfg`, per material | simulated |
| `flow` | - | caliper: 4 walls | shown: factor for Orca | simulated |
| `first_layer` | - | too high / good / too low while printing. Only changes made on this page count | `[probe] z_offset` | simulated |

Not automated: `SGTHRS` with homing speed (`tools/tune_homing_speed.py`, needs the webcam and Klipper restarts), servo up and move
angles (`MMU_SERVO`), ERCF gear current, X/Y/Z motor current, axis skew. Gate 9 is never used (`skip_gates`, its wheel binds).

## Where results go

- `calibration_saved.cfg` is written by the wizards and **must stay the last include in `printer.cfg`**: its values win over `overrides.cfg`.
  Editing the same option in `overrides.cfg` has no effect until the line is removed here. The Calibrate page warns if a saved value is not in use.
- `z_offset`, `first_layer` and `limits` need a Klipper restart. The wizard offers it; press **Guided setup** afterwards and it goes on where it was.
  Test prints refuse to start while a saved nozzle height is not in use yet.
- `SAVE_CONFIG` cannot work on this printer: Klipper refuses it for options that live in an included file. The old "Save config" menu entry is gone.
- Each write keeps a `.bak-<time>` copy (the last 10). `CAL_WIZARD UNDO=1` puts back the previous `calibration_saved.cfg`.
- `calibration_history.json` holds the "last done" dates. Entries with `"source": "before the wizards"` were done by hand earlier and copied from HANDOFF.md, BOXTURTLE.md and TUNING_REPORT.html. `tools/backup-calibration.sh` commits all of it.

## Safety

- Refuses to start while printing or paused (except `first_layer`), and stops if a print starts in between.
- The nozzle is the probe, so nothing homes Z, levels or probes until you confirmed that the bed is empty. It asks again after every printed piece.
- Stop works while the printer moves. It acts after the current move; a resonance sweep, a bowden run or a Shake&Tune graph finishes first.
  **For danger use the emergency stop, not Stop.**
- However a wizard ends, it switches off its heaters, fans and wheels, puts unsaved values back and returns the filament to its gate.
  If that fails it says so and marks the filament position unknown (`MMU_RECOVER`).
- `min_extrude_temp` is 10 here, so Klipper would push cold filament. The wizards check the nozzle temperature before every piece they extrude.

## Installing and changing it

`tools/install-extras.sh` copies the modules and the KlipperScreen page (`--check` only compares; `tools/validate.sh` runs that too).
Then restart the klipper **service** (`RESTART` does not reload Python) and KlipperScreen.

A wizard is one generator function: it runs moves and `yield`s questions (`w.ask`, `w.number`, `w.bisect`, `w.confirm`). Put `yield from w.bed_clear()` before
`w.home()`, which refuses otherwise. Add it to `SETUP` in
`motion.py`, `mmu.py` or `filament.py` and it appears on every screen. Tests: `python -m unittest tools/test_cal_wizard.py`.
