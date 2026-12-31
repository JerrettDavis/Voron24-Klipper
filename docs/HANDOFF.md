# Handoff — voron24 bring-up (written 2026-10-12 ~22:05 CDT; updated end of session ~23:40 CDT)

Read `README.md` first (full hardware, layout, ordered calibration plan). This file is *state + gotchas*.

## Access / basics
- Printer Pi: `ssh jd@voron24.jerrettdavis.com` (host key already accepted). Config repo = `~/printer_data/config` (this repo, `origin` = `JerrettDavis/voron24-klipper`, branch `main`). Workflow: edit locally → `git push` → on Pi `git pull --ff-only` → restart as needed.
- Moonraker API on the Pi at `localhost:7125` (run via `ssh … 'curl …'`). Gcode: `curl -X POST localhost:7125/printer/gcode/script --data-urlencode "script=…"`; console output: `/server/gcode_store?count=N`. Restart Klipper: `POST /printer/restart` (`/printer/firmware_restart` after errors). Camera snapshot: `curl localhost/webcam/?action=snapshot` (overhead view; **cannot judge Z**; toolhead shifts in the image with Z).
- `sudo` on the Pi **needs a password** (not available to the agent). `dfu-util` needs root. The udev rule for password-less DFU is **not installed** (first attempt had broken quoting; the broken rule file was removed).
- Printer is **user-attended**: the user is at the machine and watches the camera/hand on power switch. Always get an explicit go before any new kind of motion/heating. Interactive style: do safe read-only checks yourself, ask for physical steps.

## Verified working (2026-10-12)
- Klipper v0.13.0-697 on host **and all 3 MCUs** (Octopus reflashed over USB-DFU this session; procedure in README Phase 1). `tools/validate.sh` → 0 fail (only warn = Happy Hare stats in `save_variables.cfg`).
- CAN (`can0` 1 Mbit): toolhead `41b162ca2046`, MMB `691d61df91e5`. Octopus serial `/dev/serial/by-id/usb-Klipper_stm32f446xx_44005F001251303431333234-if00`.
- Sensorless homing: **60 mm/s, SGTHRS 145** (X/Y, back-right corner, endstops at 350). Tuned with `tools/tune_homing_speed.py`: 65 passed, 70 early-stalls on Y (twice), lower SGTHRS made it worse. **Do not change.** A blind SGTHRS change earlier mis-homed the machine and drove it into the front-left corner — never scale SGTHRS blindly; use the tool.
- Z homes at bed centre with TAP; user confirmed physically that Z=0 is correct. TAP PROBE_ACCURACY std-dev ≈ 0.001 mm at 5–20 mm/s.
- QGL: 31 s / 2 passes (was 142 s) after `retry_tolerance 0.0125`, `horizontal_move_z 8`, probe `speed 10`, speed 400. Bed mesh 9×9: 224 s cold (range 0.15 mm cold, never re-run hot). Details in README.
- Travel accel was tested to 8000 mm/s² (max_accel) with `tools/tune_travel_accel.py` (10000 gave a 0.76 mm discrepancy). Travel is speed-capped (400), not accel-capped.
- Camera (updated 2026-12-30): OV5647 IR camera on the Pi's camera connector, crowsnest → `/webcam/`, `[webcam ir]`. The Brio was removed. See README "Camera".
- Caselight + status LEDs turn on at every Klipper start (`caselight_on_at_startup: True`).
- Phase-0 read-only checks done at 22:02: all temps sane (bed 24 °C, hotend 25.6 °C, chamber 23.5 °C, MCUs 30–46 °C), ADXL345 on the SB2040 returns data, extruder TMC2209 answers (IOIN version 0x21), `QUERY_PROBE` = open.

- **Phase 0 complete (2026-10-12 22:15):** hotend 50 °C / bed 40 °C reached and attributed correctly (hotend 25→~52 in ~25 s with ~2 °C overshoot; bed 24→40 in ~70 s at max_power 0.75); hotend fan 100 % and toolhead fan 80 % came on when hot; part fan, Nevermore (`fan_generic filter`), controller fan confirmed spinning by user; caselight + status LEDs on. `QUERY_ENDSTOPS`: XYZ open (mid-bed), `mmu_gear_touch`/`mmu_sel_home`/`mmu_sel_touch` read TRIGGERED with no filament (recheck in 4.0). MMU gear/selector TMC2209 answer (use `STEPPER=unit0_gear` / `unit0_selector`). No tach on any fan (rpm None).

- **MMU servo + selector done (2026-10-12 22:55, no filament):** servo angles **up 160 / down 30 / move 125** (`servo_move_angle: 125` in `mmu/base/mmu_parameters_unit0.cfg`; 130 snagged at gates 6–7, 112 dragged at the far end, 135 stalls instantly). Servo whines briefly at the start/end of a move (0.4 s PWM burst) — normal. **Selector offsets were measured BY HAND**, not AUTO: gate 0 = 0.0, gate 11 = 259.8, bypass = 274.4 → pitch ≈ 23.6 mm, written to `save_variables.cfg` (`[0.0, 23.6, 47.2, 70.9, 94.5, 118.1, 141.7, 165.3, 188.9, 212.6, 236.2, 259.8]`, bypass 274.4). These match the original stored values. `MMU_CALIBRATE_SELECTOR AUTO=1` gave 22.5 mm (run while the arm was dragging, travel 261.6) and 23.1 mm (travel 269.6) pitches that left gates misaligned and snagged everywhere — **don't use AUTO on this machine**; to redo: `MMU_HOME`, `GATE=0`, `MMU_MOTORS_OFF`, slide to gate 11 by hand, `GATE=11`, then `BYPASS=1` (HH refuses to save bypass if it exceeds `cad_selector_tolerance`+limit, and refuses to extrapolate when gate 0 = 0.0, so edit the offsets by hand). Sweep gates 5/6/7/11/bypass/0 verified smooth and centred by the user; tiny rub at gate 11 (may need light sanding).

## Config changes made this session (all committed)
MMB board_pins inlined in `mcu.cfg` (Klippain checkout kept clean); extruder TMC2209 enabled; MMU set to ERCF v2.0 defaults (gear 80:20, 0.5 A; selector 0.4 A; 12 gates; no pre-gate sensors; `.mmu_config` synced); camera/moonraker webcam; **Filametrix cutter enabled** (`form_tip_macro: _MMU_CUT_TIP`); homing/QGL/mesh speed settings; LEDs on at startup.

## Filametrix cutter — enabled but NOT physically verified
- `_MMU_CUT_TIP_VARS` (in `mmu/base/mmu_macro_vars.cfg`): pin touch point **X19 Y20** (user: closest approach without touching), compressed **X6.5 Y20** (old 12.5 mm arm travel kept), start X54, blade_pos 37.5, retract 25, pushback 5, cut speeds 33/8 mm/s, travel 166, safe margin 45/45. Cutter is fixed to the flying gantry → cuts at **any Z**; Y only chooses where on the bed.
- Old tuned values came from repo history (`git show 83a3060:mmu/base/mmu_filametrix.cfg`, pin was 13,19 then).
- **Before the first unload/tool change:** jog by hand (slow, `F1500`) to X54 Y20 → X19 (first touch) → X6.5 (full compression), confirm arm fully compresses and nothing hits. Revert switch: `form_tip_macro : _MMU_FORM_TIP`.

## NOT done yet (this is the work for next session)
Follow README Phase 0 → 5. Status (updated end of session 2026-10-12/13):
1. **Phase 0: DONE.** **Phase 2:** nothing critical left; re-check TAP z_offset (`-0.375` in `overrides.cfg`, carried over) with a hot bed.
2. **Phase 3 so far:**
   - **Bed PID DONE** (100 °C): `49.474 / 1.527 / 400.736` (was 38.473/1.110/333.276) → `overrides.cfg`, loaded.
   - **Hotend PID DONE** (250 °C, part fan 50 %): `27.601 / 1.786 / 106.609` (was 28.688/1.821/122.960) → `overrides.cfg`, loaded.
   - **Extruder DONE (2026-10-13):** direction was reversed → `dir_pin: !toolhead:E_DIR` (`mcu.cfg`). `rotation_distance` **22.27** (was 44.1737), verified at 210 °C: 100 mm commanded → exactly 100 mm moved (20 mm of the 120 mm mark remaining). Formula is `new = old × actual_moved / 100` (the old handoff had it inverted). Readings scatter ±1–2 mm, so passes were averaged. **PLA is still in the extruder** (hand-fed, bypass); heaters and motors are off — cold-pull/retract it before MMU steps.
   - **MMU gear calibration is required** (`MMU_CALIBRATE_GEAR`, gate 0 then the others) so gear and extruder movement can be synchronized (`sync_to_extruder` / `sync_gear_current` are currently 0 / 100 % — enable only after gear + basic loads work). The extruder `rotation_distance` is now verified, so it can serve as the reference. `skip_cal_rotation_distance : 1` in `mmu_parameters_unit0.cfg` may need to be set to 0.
   - **Still to do:** Shake&Tune input shaper (current 87.8 2hump_ei / 36.6 mzv are carried over), hot bed mesh, pressure advance, flow.
3. **Phase 4 so far:** servo + selector DONE (see "MMU servo + selector done" above). **Done 2026-10-13 evening:** gate 0 gear, encoder, bowden (972.9), toolhead dims for the Phaetus Dragon HF (see the evening section below). **Still to do:** repair the cutter arm (mechanical, see below), then clean cutter cycle, full loads/unloads, other gates (`MMU_CALIBRATE_GATES`), tool changes 0↔1↔2. Also recheck the `mmu_gear_touch`/`mmu_sel_touch` TRIGGERED reading in `QUERY_ENDSTOPS` with no filament, and `MMU_STATUS` still lists MMU_CALIBRATE_ENCODER/BOWDEN as required.
4. **Phase 5:** slicer start G-code (in README), test prints.
- Filament situation: only 2–3 spools at the printer; old buffer has **9 lanes** (gates 9–11 have no buffer lane). README has the "limited filament" plan (offcuts for per-gate calibration, one spool for bowden).
- Open questions for the user: whether MMB RGB LED/anything else needs setup; confirm `variable_*` defaults in `variables.cfg` (park/purge positions) — it's still the stock Klippain template.

## Session 2026-10-13 evening — MMU calibration state
- **Done + committed:** gate 0 gear `rotation_distance` 22.523 (100.07 mm measured); encoder resolution 0.9434; servo 132/90/128 (user-tuned); **toolhead_extruder_to_nozzle 67** (synced gear+extruder feed, first plastic 67 ±1, `mmu.cfg`); Dragon HF preset otherwise (`entry_to_extruder` 12.4, `cooling_tube_position` 30).
- **Bowden length 1009.2 is now STALE:** the user is replacing the bowden tube (the old one had a kink that stopped loads 10-20 mm short of the extruder). Redo `MMU_CALIBRATE_BOWDEN` after the swap, then re-measure.
- **Filametrix cutter: MECHANICAL FAULT — the arm is not springing back reliably** (user, 2026-10-13 23:31). That is the likely cause of the intermittent failed cuts (about half the runs failed). User will take it apart, clean/sand, and recheck. Do not tune cut config until that is fixed. Config note: compressed X was changed 6.5 → **0.5** (axis min is 0) because the cut looked too shallow; that may have been the stuck arm, not the travel. Re-hand-jog X54 → X19 → compressed after the repair and reconsider 0.5 vs 6.5. Check the unload log for the "Excess slippage" warning after every cut (it means the cut failed and the filament is still in the extruder).
- **Bowden replaced; length recalibrated: 972.9 mm** (passes 971.2/980.8/981.9, spread ~10 mm).
- **`toolhead_residual_filament` = 32** (measured 2026-10-13 23:27: first plastic at 34 mm synced from the collision home point on a hand-pulled stub → 67-34 = 33, set 32 as a compromise with the preset 30.6). The earlier 19 ±2.5 bracket was invalid (false homing on a kinked bowden). Confirm with a clean cutter cycle. Method: `MMU_RECOVER LOADED=1` → `MMU_UNLOAD` (cuts) → `MMU_TEST_LOAD FULL=1` → `MMU_TEST_MOVE MOVE=N MOTOR=gear+extruder SPEED=3`, check the encoder ("measured") tracks every step.
- Helper scripts in the scratchpad (`gc.py`, `errs.py`) are not in the repo; send one gcode line per call (multi-line args get mangled by the shell wrapper).

## Session 2026-10-14 - Shake&Tune (no filament, cold, done unattended)
- Enabled `[shaketune]` in `overrides.cfg` (Shake&Tune v6 is a Klipper extras module; old `config/software/shaketune.cfg` shell-command is unused). Commands: `AXES_SHAPER_CALIBRATION`, `COMPARE_BELTS_RESPONSES`, `CREATE_VIBRATIONS_PROFILE`. Results on Pi in `~/printer_data/config/ShakeTune_results` (untracked); copies of the PNGs in `docs/shaketune-2026-10-14/`.
- **Input shaper applied:** X `ei` 63.2 Hz (was 2hump_ei 87.8; X peaks 49.5/69/79.5/111 Hz, EI max accel ~7270), Y `mzv` 35.8 Hz (was 36.6; single peak 36 Hz, max accel ~3760). Cold bed, nozzle empty, ADXL on toolhead.
- **Y is the limiter:** keep accel <= ~3500 for print moves on Y-heavy paths until Y is stiffened; X allows ~7000.
- **Belts:** similarity 96.6%, peak deltas 0-0.4 Hz (tension matched). Tool flags "potential mechanical issue" (experimental): Belt B is stronger around 70-130 Hz; low priority, recheck tension/pulleys when convenient.
- **Vibrations profile** (3000 mm/s2): avoid constant speeds near 24, 38, 51, 77-79, 101 mm/s (zones OK: 2-21, 28-35, 62-70, 83-98, >104). Best travel angles ~128-142/308-322 deg. Motor resonance 254.8 Hz, symmetry 79.6%.
- Re-run after any toolhead/bowden/cutter hardware change and with a hot bed.

## TODO: nozzle wipe / purge macros (requested 2026-10-13, not started)
The machine has a **nozzle brush and a purge bucket**. Goal: Bambu-style automatic nozzle cleaning, so the nozzle wipes itself between actions that leave plastic on it: after MMU load, after unload/cut, at end of print, and before homing (so TAP/probing sees a clean nozzle), plus similar triggers (e.g. before bed mesh / QGL / tool change). **A wipe does not always need a hot nozzle** (e.g. the pre-home wipe can be cold; load/unload/end-of-print wipes are better hot). Design questions to settle with the user first:
- Brush and bucket positions (X/Y/Z), brush wipe direction/stroke count/speed, whether the bucket needs a purge-length parameter, and how the brush interacts with the Filametrix cutter and TAP (clearances).
- Where it hooks in: Klippain variables/macros (`variables.cfg` still has the stock `variable_*` park/purge positions — see "Open questions"), the Happy Hare purge/after-load/unload hooks (`mmu_macro_vars.cfg`, `_MMU_POST_LOAD`/`_MMU_POST_UNLOAD` style), `PRINT_END`, and `G28` (cold wipe before homing).
- Hot vs cold behaviour per trigger (a `HOT=0/1` parameter on one `CLEAN_NOZZLE` macro is the likely shape).
- Check the existing Klippain/Happy Hare macros for brush/bucket support first before writing new ones.

**Update 2026-10-14:** positions recovered from the 2023 install (commit 9148726) and enabled in `variables.cfg`: brush centre X103 Y350 Z0.5, bucket X50 Y350 Z15, `purge_and_brush_enabled: True`. Nozzle was parked over both at Z15 (not lowered); physical confirmation pending. Klippain already ships `CLEAN_NOZZLE` / `PURGE` (`macros/helpers/nozzle_cleaning.cfg`) and `_MODULE_CLEAN` in START_PRINT. Hooks still to write: pre-probe wipe (QGL / mesh / Z home), PRINT_END, Happy Hare post-load / post-unload / `user_post_form_tip_extension` (`mmu_macro_vars.cfg`).

**Session 2026-10-14 (filament-free calibration, bed 60 / nozzle 200 empty):** brush and bucket positions confirmed visually by the user (brush X103 Y350 Z0.5, bucket X50 Y350 Z15); `CLEAN_NOZZLE` ran cleanly cold and hot. Cold QGL ok; hot QGL 2 passes, final range 0.0075 mm. Hot `PROBE_ACCURACY SAMPLES=15` at bed centre: std-dev 0.0025 mm, range 0.0075 mm, avg trigger 0.1515 (cold was 0.0003-0.001 std-dev; slightly noisier hot, still fine). Hot 9x9 `BED_MESH_CALIBRATE`: range 0.1625 mm (min -0.0375, max +0.125), the high side is +X (right edge), cold was ~0.15 mm; not saved (Klippain re-meshes per print). Not done (need filament/cutter): pressure advance, flow, cutter repair, MMU load/unload, gate calibration, tool changes. TAP `z_offset -0.375` not re-checked with paper hot; trigger height looked stable.

**Wipe wiring (`wipe.cfg`, included LAST in `printer.cfg`; loaded + pre-probe wipe VERIFIED 2026-10-14 18:55: QGL after a cold start homed, printed "Nozzle cleaning...", then probed). First version wrapped QGL/mesh/PROBE_ACCURACY with `rename_existing` and never fired, because Klippain (`macros/base/probing/overrides/*.cfg`) defines the same macros and its sections win when included later. Fix (commit e01c656): `wipe.cfg` overrides Klippain's `_CG28` (called by QGL, BED_MESH_CALIBRATE, START_PRINT) to home-if-needed then `WIPE_NOZZLE`. `PROBE_ACCURACY` does not call `_CG28`: run `WIPE_NOZZLE` by hand first. Also: the Pi's `printer.cfg` had a stale SAVE_CONFIG `[bed_mesh default]` block (hot mesh); saved to `~/printer.cfg.savedconfig-20261014.diff` on the Pi and reverted. Original description:** `WIPE_NOZZLE` (skips if not homed or wiped <120 s ago; FORCE=1 / PURGE=1); `END_PRINT` runs a hot wipe before heaters off (`variable_endprint_actions` in `variables.cfg`); Happy Hare `user_post_load_extension` / `user_post_unload_extension` call `_WIPE_AFTER_MMU` (skips mid-print). START_PRINT already wipes via Klippain's "clean" action. `G28` is not wrapped (brush Z is absolute so Z must be homed). First thing next session: home, run `QUAD_GANTRY_LEVEL` and confirm the wipe runs once, then test the MMU hooks when load/unload is next exercised.

## Session 2026-10-14 evening - cutter, first MMU cycle, per-gate selector calibration
- **Cutter fixed** (friction from the toolhead cover; loosened its screws). Dry jog X54 -> X19 -> X0.5 -> out was clean. Real cut during `MMU_UNLOAD` succeeded.
- **First MMU cycle (gate 0 PLA):** `MMU_LOAD` OK (998 mm, purge, post-load wipe fired), 25 mm extrude at Z20 verified. `MMU_UNLOAD`: cut OK but the bowden unload failed ("Excess slippage... gear moved 932.9, encoder 31.1"): filament was left in the extruder and the gear did not pull it. Recovered with `MMU_SERVO POS=down` + `MMU_TEST_MOVE MOVE=-N MOTOR=gear` in chunks + `MMU_RECOVER`. Root cause of the missed grab is not confirmed. A repeat load/unload to check is still open.
- **Per-gate selector offsets measured by hand** (avoids the uniform 23.6 pitch error; gates 1-5 were up to 2.5 mm off): `[1.5, 25.6, 49.7, 72.8, 95.2, 119.3, 142.4, 166.4, 189.7, 212.8, 236.0, 260.1]`, bypass 274.4 (measured 274.4, HH refuses to save it, unchanged). Commit `e4508b7`. Full select + servo sweep was much quieter. Remaining per-gate servo buzz is attributed to top-hat pressure (mechanical, to be tuned by the user).
- **Procedure that works** (per gate, user at the machine): `MMU_MOTORS_OFF` -> user slides to the gate and centres it -> `MMU_SERVO POS=down`, `MMU_TEST_MOVE MOVE=60 MOTOR=gear SPEED=30` (encoder registers), `MMU_TEST_MOVE MOVE=-120 MOTOR=gear SPEED=30` (fully withdraw) -> `MMU_SERVO POS=up` -> `MMU_CALIBRATE_SELECTOR GATE=n EXTRAPOLATE=0`. **Filament must be fully out of the encoder and gear** or the selector homing fails ("No trigger ... after full movement"): a bridged filament blocks the selector. `EXTRAPOLATE=0` on gate 0 and 11, or HH re-spreads all gates. Don't chain steps after a failure.
- Open: servo buzz under load (mechanical, top-hat pressure), unload retry/hardening macros (`sync_form_tip`, `sync_purge`, retry on slippage), gates 1-11 filament tests, PA/flow, first print.

## Session 2026-10-14 late - first real print (Orca-sliced box, gate 0 PLA): PASSED end to end
- File: `docs/orca-profile/test_box_25mm_PLA_3m17s.gcode` (sliced by OrcaSlicer 2.4.2 from the profile in `docs/orca-profile/`, linted with `tools/gcode_lint.py`, uploaded through Moonraker so the HH preprocessor replaced `!referenced_tools!`; do NOT scp gcode into `gcodes/`).
- Sequence that ran: START_PRINT -> home -> wipe -> MMU init/home -> bed 55 -> nozzle preheat -> QGL (0.006 mm) -> adaptive mesh skipped (tiny part) -> heat 220 -> MMU T0 load (987 mm) + purge -> Klippain purge/clean/primeline -> 16 layers -> END_PRINT: cut, clean unload (encoder 998 mm = gear 998 mm), hot wipe, heaters off, park.
- **Two bugs found by the first START_PRINT, both fixed (commit e47b316):**
  1. Klippain's `_KLIPPAIN_MMU_INIT` / `_KLIPPAIN_MMU_SET_CLOGDETECTION` / `_MMU_CHECK_STATE` read `printer.configfile.config.mmu.*` (Happy Hare v3 `[mmu]` section). HH v4 has `[mmu_unit_parameters unit0]`, so the lookup raised "'dict object' has no attribute 'mmu'" and aborted START_PRINT. Fix: `klippain_mmu_v4_fix.cfg` (generated copies of just those macros, included last from `printer.cfg`).
  2. `variable_park_position_xy: -1, -1` (Klippain default) is passed straight to a move: "Move out of range". Now `325, 325` in `variables.cfg`.
- **Update guard** (a Klippain/HH update must not silently break the override): `tools/mmu_v4_fix.py check` fails when upstream changed the macros we override, when they no longer read `[mmu]` (override obsolete) or when a command they call no longer exists. `tools/validate.sh` runs it; `tools/install-update-guard.sh` installs git post-merge hooks in `~/klippain_config` and `~/Happy-Hare` that write `OVERRIDE_DRIFT.txt` and print a console warning after an update. Fix after an update: review the diff, `tools/mmu_v4_fix.py gen`, commit, restart Klipper, dry-run a START_PRINT. Hooks are not in git: re-run the installer after a rebuild (restore.sh).
- Machine-side Orca helpers: `slicer_compat.cfg` (no-op M141/M191 so slicer chamber commands never abort a print; Klippain's `START_PRINT CHAMBER=` does the soak and the Nevermore via `START_FILTER`).
- Observed, not yet acted on: `sync_to_extruder` is 0, so the gear does not drive with the extruder during prints (user noticed). One harmless `!! Operation not possible. Printer is actively printing` from an MMU op during START_PRINT (HH `print_start_detection: 1` vs Klippain's expectation of 0). `mmu_check_gates_on_start_print` is False (TOOLS_USED now works, so turn it on before multicolour). PLA `filter_speed` is 0 in the material table (Nevermore stays off for PLA).
- Next: confirm print quality with the user, decide `sync_to_extruder`, gate 1 single print, then the two-colour (T0 first layers, T1 last layers, no purge) test; PA/flow calibration (material PA 0.0525 is an uncalibrated carry-over).

## Session 2026-10-14 late - first two-colour print, tool-change cleanliness, MMU resilience
- **Two-colour logo print (`docs/orca-profile/voron_logo_2color_PLA_18m49s.gcode`, STL from `tools/make_logo_stl.py`) completed:** T0 plate, swap at layer 9, T1 logo, sync drive on (`sync_drive True`), cut/unload/load/purge all worked, back-left park worked.
- **First load failed** (mid-bowden slip: gear 872.7 mm, encoder 293.4): the 3-wrap Pika buffer made the gear drag the spool, it lost grip. My recovery made it worse (raw `MMU_TEST_MOVE` pull-back moved the end out of the gear, HH marked the gate empty and could not pick it up; user hand-fed it). Lessons: after a failed load HH may say "Filament already loaded" with a stale 957 mm estimate; use `MMU_UNLOAD` (encoder-homes to the gate) not raw pulls; never pull farther than the encoder-measured distance; `MMU_LOAD_RETRY` (`mmu_recovery.cfg`) does unlock + bucket + clear empty flag + `MMU_LOAD`, then `RESUME` yourself.
- **Glob on the plate during the swap:** HH purged wherever the head was, and the head was at the cutter (X99 Y20) on the bed. Fixed (e634e17): `park_toolchange` / `pre_unload_position` / `post_form_tip_position` / `pre_load_position` = bucket (50,350), `min_toolchange_z` 15, post-load hook `_WIPE_AFTER_MMU_LOAD` wipes on the brush also mid-print. The cut itself is the only thing that happens at the cutter. Verify with a bench `MMU_CHANGE_TOOL TOOL=1` / `TOOL=0` (not yet run). Also turn Orca's prime tower OFF for a no-purge test (the sliced file had `enable_prime_tower 1`).
- **Resilience settings (63a5906):** `gear_from_filament_buffer_speed` 150->60 and accel 400->150, `gear_load_speed` 100->80, `gate_load_attempts` 3, `bowden_apply_correction` 1 (corrects a slip with extra gear moves), `bowden_move_error_tolerance` 60->30, `flowguard_encoder_mode` 1 (encoder-vs-extruder clog/tangle/runout detection during prints, static 20 mm; widen `flowguard_encoder_max_motion` if it false-triggers). Not changed: gear `run_current` 0.5 A (spreadcycle already), raise only if loads still skip after the buffer is sorted. Mechanical: fewer Pika wraps / a lower-drag buffer is the real fix.
- Open: gate 1 gear calibration (`MMU_CALIBRATE_GEAR`, HH warns "gate 1 not calibrated"), gates 2-11 filament tests, PA/flow, bench swap test.

## Session 2026-12-24 - ABS in ERCF bypass: calibrated and test print PASSED
- **Access:** DNS for `voron24.jerrettdavis.com` is stale (10.0.0.151). Use `ssh -o HostKeyAlias=voron24.jerrettdavis.com jd@10.0.0.23`.
- **Hot checks (bed 100, nozzle 120-150):** QGL 0.0088 mm after 3 corrections (first pass was out by 0.48 mm). `PROBE_ACCURACY` sd 0.0042, later 0.0015. Z must be re-homed after a QGL that moved the gantry (START_PRINT does it). First layer judged good by the user: `z_offset -0.375` unchanged.
- **ABS at 245/100:** pressure advance **0.030** (in `variables.cfg`), flow ratio **0.958** (walls 0.89-0.90 mm vs 0.857 theory at 1.00). Flow is a slicer setting: put 0.958 in the Orca ABS filament.
- **Test print:** `docs/orca-profile/test_box_25mm_ABS_bypass.gcode` (PLA box converted with `tools/plastic_swap.py`; `M221 S97.8` corrects its 0.98 slice). User verdict: looks good.
- **Bypass procedure:** `MMU_SELECT_BYPASS` -> park over the bucket, `M109` -> hand-feed to the gears, slow `G1 E` steps -> `MMU_RECOVER LOADED=1`. START_PRINT then works as is. The encoder does see bypass filament, so FlowGuard stays useful.
- **Bypass traps:** no bare `T0` in the G-code (it triggers an MMU tool change). `mmu_unload_on_end_print: True` runs `MMU_UNLOAD` (cutter) at END_PRINT; it was set False at runtime only this session, untested with the default. A bypass print turns `sync_to_extruder` off until the next Klipper restart: restart before going back to MMU prints.
- **Tools:** `tools/make_bypass_calibration.py` (PA pattern + flow shell), `tools/plastic_swap.py`; `gcode_lint.py` now fails a file that extrudes at a different Z than its layer header (the first shell file had that bug and printed 49 layers at Z 0.2; TAP was rechecked and is fine).
- **Open:** webcam is not on the USB bus (crowsnest failed); decide the END_PRINT unload behaviour for bypass; BoxTurtles are deferred. The Pi's repo is behind this branch and has local edits (`variables.cfg`, `moonraker.conf`, `save_variables.cfg`).

## Session 2026-12-28 - 3D guides (nobody at the machine, nothing moved or heated)
- 53 short films in `media/guides/`, rendered from the open CAD: how in `tools/explainers/README.md`. Installed to `~/printer_data/guides`.
- Shown beside the wizard steps, on **Guides** and **Show me** in KlipperScreen > Calibrate, and at `/server/guide/`
  (Moonraker component `guides`, Mainsail menu entry in `.theme/navi.json`).
- Checked on the machine: guide browser, enlarged film, first steps of 4 wizards (then cancelled), web page. Checked in a container only: the last
  two layout fixes and the "Show me" card. Not checked: films during real wizard runs, the Mainsail menu entry in a browser.
- Files replaced on the Pi: `~/guides_backup_20261228-140743`.
- Power: Home Assistant `switch.voron2_4`. Shut the Pi down through Moonraker first (`POST /machine/shutdown`).

## Session 2026-12-28 - Spoolman and the lane pages
- KlipperScreen > BoxTurtle: Load, Unload and Filament pages laid out like the boxes (Top row on top). How it works: `docs/SPOOLMAN.md`.
- `SPOOL_SET` (`spoolman.cfg`), `spoolman_support: push`, Moonraker component `spool_sync` (a spool is in a lane or in a Bambu tray, not both).
- Endpoint `spoolman-ha.jerrettdavis.com:8444` answers only to listed addresses. 10.0.0.23 must be in the label
  `spoolman-ha-allow.ipwhitelist.sourcerange` on the Docker host; without it Moonraker logs "403 Forbidden".
  Added 2026-12-28; the stack file before that is `docker-compose.yml.pre-spoolman-voron-20261228` beside it. The repo spoolman-homelab
  does not have this address yet: running its publish script on a fresh stack leaves it out.
- About 10 % of DNS answers get lost on the Pi's way to them. `spool_sync` sets RES_OPTIONS so lookups are repeated after 1 s, not 5 s.
- Checked for real with spool 84 in gate 11 (put back afterwards): lane filled, tray left, lane freed by a tray, tray name kept.
- Lane distances (`bt_follow.py`, `BT_LANES`): fixed once measured, every run compared. Simulated only, not yet run with filament.
- KlipperScreen.conf: no square brackets in comments, KlipperScreen refuses the whole file.
- Files replaced on the Pi: `~/spoolman_backup_20261228-184332`.

## Session 2026-12-28: first ABS two-colour print, purge fix

- **JDH emblem** (`tools/make_emblem_stl.py`, `tools/make_2color.py`, `docs/orca-profile/jdh_emblem_2color_ABS.gcode`): teal gate 0 + black gate 8, ABS 245/100, about 36 min of printing. Cancelled by accident at layer 5 and resumed from the exact line (motors still on, so position, QGL and mesh were kept). Gate 8 loaded to the nozzle on its first full load.
- **Fault: purged plastic on top of the part.** Happy Hare's `_MMU_PURGE` pulls back only 2 mm and does not wait. The strand stayed on the nozzle, went to the brush, and the head then left from the far side of the brush straight to the part.
- **Fix (`wipe.cfg`, hooks in `mmu/base/mmu_macro_vars.cfg`):** after a load, still over the bucket: pull back 10 mm, part fan 100 % for 6 s, fan off, scrub, back to the bucket, push the 10 mm back, 2 s, scrub again, leave from the bucket. Settings: `[gcode_macro _BUCKET]`.
- **What got the plastic off (tried with hot black ABS):** pull-back + cooling + 2 x 6 brush strokes: no. Shaking 15 mm each side over the bucket: no. 12 strokes each way on the brush with the nozzle at 245 and the fan off: yes. So `variable_brushes` is 12 and the scrub runs with the fan off. The brush collects plastic: clean it now and then.
- **Purge height** `purge_z` 15 (user confirmed). Loads and purges come down to it in tall prints too, unless a part is within 55 mm of the bucket.
- **Everything but the cut happens over the bucket.** The cutter pin is at the front left; the filament is pulled back 25 mm over the bucket first.
- `tools/test_purge.py` runs the real macros (13 tests; the old macros fail 6). It needs the printer's Klippain and Happy Hare macros.
- **Status:** the reprint ran the complete new sequence twice (teal at the start, black at layer 9, about 2 min per change) without errors. **Confirmed by the user: the reprint came out without issues.**
- Open: 2-3 % slip on most bowden unloads (gates 0 and 8): run the Servo grip wizard. TAP needed several re-probes before this print (QGL ended at 0.0125).
- G-code files made by hand need a `; generated by OrcaSlicer ...` line, or Moonraker does not convert `T8` and the change is skipped (`Unknown command:"T8"`).
- `SET_PAUSE_AT_LAYER MACRO=...` keeps its macro after it is switched off: reset it with `MACRO=PAUSE`. It also runs with the nozzle at the height of the finished layer, so do not use it for a colour change.
- A RESTART reloads lane temperatures from Spoolman: gate 0 (spool 84, no temperature set) goes back to 200 °C.

## Gotchas learned (save yourself time)
- **Bash tool + heredocs:** `\n` inside Python/shell heredocs written through the Bash tool turns into real newlines (broke `tune_homing_speed.py` twice). Create/modify files with the Write/Edit tools, not shell heredocs, whenever strings contain `\n`.
- Auto-mode permission denials occurred on some remote writes/restarts and a few "enable cutter" style actions; when the user says "go", it succeeded. Don't try to bypass a denial — explain and ask.
- `git pull --ff-only` on the Pi fails if `save_variables.cfg` (Happy Hare stats) or a script-edited file is dirty; `git checkout -- <file>` is safe for stats only (but ask first).
- `tools/tune_homing_speed.py` rewrites the managed block in `overrides.cfg` (speed + SGTHRS) on the Pi; commit it after a run.
- **Never run Happy Hare's `./install.sh` / `-i`** (re-renders `mmu/base/*.cfg` from `.mmu_config`). Only `install.sh -f`.
- Klippain's `G28` after a Klipper restart needs Z re-homed; restarts leave Z unhomed and motors idle — park Z high before restart if XY homing tests follow.
- **Printer guard (2026-12-27):** `docs/PRINTER_GUARD.md`. Explains errors, repeats a scattered probe run once, watches the lane switches, optional vibration check. Its Moonraker part only acts when Klipper fails to start.
- **Calibration wizards (2026-12-27):** `docs/CALIBRATION.md`. Their values are in `calibration_saved.cfg` and win over `overrides.cfg`; check there first when an edit has no effect.
- **Applying calibration values:** edit `overrides.cfg` (Edit tool) → commit/push → `git stash; git pull --ff-only; git stash pop` on the Pi → `POST /printer/restart`. Don't use `SAVE_CONFIG`. The Pi's `save_variables.cfg` is always dirty (HH stats), and `tools/backup-calibration.sh --push` on the Pi creates commits ahead of your local clone — `git pull --rebase` locally before pushing.
- **`ANGLE=` on `MMU_SERVO` is ignored and `SAVE=1` saves HH's last commanded angle** — set servo angles in `mmu_parameters_unit0.cfg` (+ `MMU_SERVO RESET=1` and restart), not with MMU_SERVO.
- Auto-mode denied a sed edit of `save_variables.cfg` over ssh until the user explicitly approved it via the question tool — ask first for hand edits of HH vars.
- Use the Grep tool, not `grep` through Bash, for patterns with `\|` (the rtk wrapper mangles them). Complex multi-line ssh quoting broke once; write a script file with the Write tool and pipe it into `ssh … 'python3 -'`.
- `rtk` in the shell prints "Failed to resolve 'rg'" noise; harmless.
- Stray `~/voron24-klipper` (broken `/home/pi` symlinks) and old `*.old-*`/`printer_config_backup_*` dirs on the Pi are unused.

## Tools (all in `tools/`)
`validate.sh` (read-only health check) · `restore.sh` (rebuild; `--dry-run`) · `backup-calibration.sh [--push]` (commit calibration files) · `tune_homing_speed.py` (homing speed/SGTHRS search with travel+camera checks) · `tune_travel_accel.py` (lost-step accel test) · `system/can0`. Firmware configs in `firmware/` (octopus, mmb, sb2040).

## Session 2026-12-31 - touchscreen redesign, fault recovery, IR camera

Done, on `main` and on the printer: the touchscreen redesign (`docs/SCREEN_UX.md`), automatic recovery from board and CAN
faults and the hot nozzle clean (`docs/PRINTER_GUARD.md`), host files and CAN firmware configs (`tools/system/host/`,
`firmware/`). The Pi's checkout is updated with `git reset --mixed origin/main` and a checkout of the changed files, never
`reset --hard`: live data differs there on purpose.

Not yet proven on the machine (watch the first time):
- the touchscreen's "Fix filament" page, against a real filament fault
- automatic restart of a lost board, and the hot clean
- camera keep-out in motion (cutter approach, homing from the pin, QGL, mesh)

Open:
- `bt_middle` dropped off CAN at 10:09 and needed a power cycle. Cause unknown: check its CAN plug and supply.
- No restart reaches a hung or unpowered board (an automatic power cycle through Home Assistant was proposed, not agreed).
  Klipper does not start without every configured board; there is no fallback config without the Box Turtle.
- `/webcam/` has no login (standard Mainsail nginx).
- Offered: a one-tap "Clean nozzle" move to the front.
- The print question on the screen does not warn when the file's material differs from the loaded lane.
- Agents: never send `M109` cool-downs while someone is at the printer (the queue blocks and clicks pile up).

