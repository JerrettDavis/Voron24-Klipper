# BoxTurtle 1 (AFC-Lite v1.1) – flash and install runbook

Status (2026-10-27): Pi reachable at 10.0.0.23 (DNS name pointed at a stale 10.0.0.151; host key fingerprint matched).
Gate 0/1 done, backup taken, firmware **built and flashed (2026-10-27 22:56)**. Source work order:
`boxturtle-erfc-agent-handoff.md` (BoxTurtle = upstream eSpooler for ERCF gates 0-3;
Happy Hare stays the only MMU manager, no AFC host software).

**Updated goal (2026-12-13):** Each BoxTurtle lane feeds a corresponding ERCF v2 lane. The original eSpooler-only proposal is not yet validated for this arrangement; establish the actual motor wiring, lane mapping, and safe coordination with the ERCF before deploying it or moving motors.

The standard BoxTurtle BOM lists both a NEMA14 lane-extruder stepper and a 6 V N20 respooler motor per lane, with TMC2209/2226 stepper drivers. LDO kit listings likewise describe pancake steppers and brushed respooler motors. The actual wiring and the intended mechanism must be verified before selecting motor-control pins.

## ERCF integration investigation (2026-12-13)

- Agreed physical mapping: left box `226460898c6c` lanes 1-4 to ERCF gates 0-3; middle box `54da73e737c5` lanes 1-4 to gates 4-7; right box `e502e28957a6` lanes 1-4 to gates 8-11. Middle lane 2 is gate 5 and must be rebuilt before use. This is the intended tube mapping, not yet verified by feeding filament.
- The [standard BoxTurtle design](https://armoredturtle.org/docs/boxturtle/index.html) combines four lanes into one hub outlet. The operator confirmed these units have been modified to give each lane an independent outlet to its ERCF gate.
- An [LDO Box Turtle stepper kit listing](https://store.dremc.com.au/en-us/products/box-turtle-afc-stepper-kit-by-ldo) identifies four LDO-36STH20-1004AHG motors. [LDO's specification](https://ldomotion.com/products/ldo36sth201004ahgvrn) gives 1.8 degrees per step and 1.0 A per phase rated current. This is evidence for a candidate motor, not confirmation of the contents of these specific kits or a Klipper `run_current` setting.
- The [AFC-Lite manual](https://docs.isiks.tech/box-turtle/afc-lite/manual/) specifies slots for TMC2209-based drivers, and the Box Turtle BOM lists TMC2209/2226. All 12 drivers responded over UART with version `0x21`; this does not establish their exact physical markings.
- The configured ERCF has one shared `unit0_gear` stepper and a `LinearServoSelector`. Its current `sync_to_extruder: 1` also moves that gear with the toolhead extruder during printing.
- Each BoxTurtle has four separate lane feeder steppers in addition to the tested N20 spool motors. Happy Hare's `gear_steppers` chooses a per-gate MMU drive; it does not by itself add a selected BoxTurtle feeder as a second drive in series with the shared ERCF gear.
- The installed `mmu_stepper` supports following another MMU stepper's manual motion queue. That alone does not establish correct following when the ERCF gear switches to the extruder queue, on gate changes, during homing, or when operations fail. Coordinating these transitions requires further design and testing before enabling motors with filament connected.
- `mmu:gate_selected` and `mmu:synced`/`mmu:unsynced` events exist, but the latter do not cover every gear/extruder drive-mode transition. In particular, manual-queue following alone is not safe evidence that a follower stops correctly on an ERCF homing endstop.
- Candidate synchronization design: detach the old follower before any gate or drive-mode transition; for the selected gate attach its feeder to the gear's manual queue for gear-led moves, or to the extruder queue when the ERCF gear follows the extruder. Extruder-only moves need special handling based on whether that filament is still gripped by the upstream feeder; simply detaching may make the toolhead pull against it. Bypass, unknown gates, and faults must not move any feeder. Happy Hare needs a reliable hook for every drive-mode transition; the existing sync events alone are insufficient.
- Homing requires particular care: the installed ERCF uses an encoder-based virtual endstop, and Klipper's homing move tracks the steppers registered on that endstop. A follower sharing a queue is not automatically registered with it. Validate coordinated stopping and position recovery for virtual and physical endstops across MCUs before enabling automatic operation.
- [Klipper's multi-MCU homing documentation](https://www.klipper3d.org/Multi_MCU_Homing.html) requires steppers sharing an axis to be on the same MCU when homing against an endstop on another MCU. The ERCF gear and BoxTurtle feeders are on different MCUs; the proposed shared-motion homing design is therefore outside that documented support and must not be assumed safe. Even supported multi-MCU homing requires low latency and can overshoot.
- The installed `mmu_espooler.py` passes the `last_value` dictionary to the enable pin's startup value and sets `maximum_mcu_duration` to zero. Do not deploy the staged eSpooler configuration without correcting and validating startup, shutdown, and watchdog behavior. Direction and physical gate mapping also remain to be verified.
- `mmu/staged/boxturtle_feeders_commissioning.cfg` is the local source for the active Pi file `~/printer_data/config/mmu/base/zz_bt_feeders_commissioning.cfg`. It configures 12 independent feeder steppers, but neither controls the N20 wheels nor synchronizes with the ERCF. Its pin map follows AFC-Lite and installed Happy Hare defaults; the 0.3 A test current, motor direction, gear ratio, and rotation distance are provisional. Do not command feeder movement with filament routed to the ERCF or toolhead yet.
- 2026-12-13: Klipper initialized the commissioning config on the actual boards and all 12 UART `IOIN` reads reported version `0x21`; all 12 feeder enable states were off.
- With no filament or Bowden tubes connected, left lane 1 (`bt_feed_0`) was commanded twice to move 2 mm at 2 mm/s, then 10 mm at 2 mm/s; the feeder was disabled after each move. The user did not see movement on the second short test. On the longer test, Klipper reported 10 mm commanded and `DRV_STATUS: 00090000 cs_actual=9`; this does not establish that the motor actually turned. Physical movement, direction, current, rotation distance, gate wiring, and automatic synchronization remain unverified.
- After the user reported no visible or felt motion on the longer test, left lane 1 was briefly enabled without commanded movement: `IOIN` showed the enable input active, `DRV_STATUS` reported `cs_actual=9 stst=1`, and `GSTAT` was zero. This confirms driver communication and enable state, not the motor wiring, torque, or mechanical movement. The feeder was disabled afterward.
- With loose filament loaded in left lane 1, the original 10 mm positive test pushed filament away from the outlet, and a 10 mm negative test pulled it toward the outlet. The direction pin was inverted in the local and active Pi configurations, Klipper was restarted, and the user confirmed that a repeated positive test now feeds toward the outlet. Actual feed distance remains uncalibrated. The feeder was disabled after each move.
- Left lanes 2 and 3 (`bt_feed_1` and `bt_feed_2`) also pushed filament toward the input on positive 10 mm tests. At the user's request, the remaining 11 direction pins were inverted to match lane 1 in the local and active Pi configurations, and Klipper was restarted with all feeders off. The user confirmed that corrected positive tests on both lanes pull toward their outlets.
- Left lane 4 (`bt_feed_3`) was tested with loose filament after the direction change; the user confirmed it pulled toward the outlet.
- Middle lane 1 (`bt_feed_4`) was tested with loose filament after the direction change; the user confirmed it pulled toward the outlet.
- Middle lane 2 (`bt_feed_5`) feeder likewise pulled toward its outlet. Its separate spool-wheel mechanism still needs rebuilding and was not operated during the feeder test.
- Middle lane 3 (`bt_feed_6`) was tested with loose filament; the user confirmed it pulled toward the outlet.
- Middle lane 4 (`bt_feed_7`) was tested with loose filament; the user confirmed it pulled toward the outlet.
- Right lane 1 (`bt_feed_8`) was tested with loose filament; the user confirmed it pulled toward the outlet.
- Right lane 2 (`bt_feed_9`) was tested with loose filament; the user confirmed it pulled toward the outlet.
- Right lane 3 (`bt_feed_10`) was tested with loose filament; the user confirmed it pulled toward the outlet.
- Right lane 4 (`bt_feed_11`) was tested with loose filament; the user confirmed it pulled toward the outlet. All 12 feeder directions have now been observed individually; feed distance remains uncalibrated.
- In isolated Klippy file-output mode, a simulated feeder on a second MCU followed a 5 mm manual source move, then remained at 5 mm after being detached and the source was commanded to 10 mm. This exercises the queue API only: it does not test actual CAN timing, physical motors, encoder homing, fault recovery, or automatic gate/mode selection.
- Confirm each BoxTurtle lane's physical connection to ERCF gates 0-11, installed stepper driver and motor specifications, sensor wiring, and filament paths before configuring feeder currents, directions, or synchronization. Check motor directions and stop, restart, and fault behavior with filament disconnected first; then calibrate each paired drive.
- The temporary wheel-test configuration was removed after testing. The printer is ready with the separate feeder commissioning config above active. The middle box lane 2 mechanism remains a physical rebuild item, not a software-disabled gate.

## Verified board facts (vendor manual, docs.isiks.tech/box-turtle/afc-lite/manual/)

- MCU STM32H723, 25 MHz crystal. USB-C is data only: **24 V + GND must be on the MX3.0 connector even for flashing.**
- `5V_SOURCE` switch: **BUCK for normal operation.** USB position is bench-flash only.
- DFU entry: hold BOOT, press+release RESET, release BOOT; confirm `lsusb` shows `0483:df11`.
- Klipper menuconfig (USB): STM32H723, **No bootloader**, 25 MHz crystal, USB on PA11/PA12, USB ids and startup GPIO blank.
- Flash: `make flash FLASH_DEVICE=0483:df11`; then `ls /dev/serial/by-id/*`.
- NOT verified: v1.0 vs v1.1 differences (check silkscreen/schematic before trusting pin map).
- Happy Hare stock pin map (per HH docs, must be checked against v1.1 schematic):
  gate0 en PA2 / rewind PA0 / fwd PA1; gate1 PA5/PA6/PA7; gate2 PB13/PB14/PB15; gate3 PD11/PD12/PD13.

## Procedure

Gates map to the work order. `[OP]` = operator physical step, `[GO]` = needs explicit approval.

1. Gate 0 on the Pi: record Klipper/Moonraker/HH versions, `git status`, run `tools/validate.sh`, make a timestamped backup (config + `mmu/` + `save_variables.cfg`).
2. Gate 1: read installed HH `mmu_espooler` code; confirm per-gate pins can use a second `[mcu bt1]`.
3. Build on the Pi: `cd ~/klipper && make clean && make menuconfig` (values above), `make`, record `git rev-parse HEAD`, `sha256sum out/klipper.bin`; save `.config` as `firmware/afc-lite-v1.1-usb.config`.
4. `[OP]` Only when told: plug the AFC-Lite USB-C into the Pi, 24 V on MX3.0, 5V_SOURCE = USB or BUCK with 24 V present, enter DFU. Agent runs `lsusb`; must show exactly one `0483:df11` and the existing Octopus/SB2040/MMB devices unchanged.
5. `[GO]` Flash with `make flash FLASH_DEVICE=0483:df11`. Verify `/dev/serial/by-id/usb-Klipper_stm32h723xx_*` appears.
6. `[OP]` Unplug, set 5V_SOURCE to BUCK, wire motors/sensors/24 V into the BoxTurtle, reconnect USB to the Pi. Confirm ready before any motor power.
7. Gate 3: branch `feat/boxturtle1-erfc-espooler`, add `[mcu bt1]` with the by-id path, HH eSpooler for gates 0-3 only, validate, `[GO]` deploy and restart.
8. Gate 4: per-lane `MMU_ESPOOLER GATE=n OPERATION=rewind BURST=1`, `assist BURST=1`, always `MMU_ESPOOLER ALLOFF=1`. Gate 5/6: functional and fault tests.

## Safe stop

`MMU_ESPOOLER ALLOFF=1`; if unresponsive, `M112` / cut 24 V to the BoxTurtle.

## Test matrix (all NOT RUN)

| Lane | Rewind | Assist | Stop | 10 cycles |
|---|---|---|---|---|
| 0 | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| 1 | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| 2 | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| 3 | NOT RUN | NOT RUN | NOT RUN | NOT RUN |

## Evidence (2026-10-27)

- Baseline: Klipper v0.13.0-697-g430a2a8a0, Moonraker v0.10.0-20, Happy Hare v4.0.0-1537-gc66216b7, Klippain v4.4.0-beta.1-3, printer `ready`. Baseline USB: Octopus `1d50:614e`, CAN adapter `1d50:606f`, no `0483:df11`.
- Backup: `~/backups/pre-boxturtle-20261027-223935.tar.gz` on the Pi, sha256 `b7a832ac1ee5537a07551e12a933f76f088d14f167d4d17896ae361350f43cf9`. Restore: extract over `~/printer_data`, then `tools/restore.sh services`.
- Firmware: `firmware/afc-lite-v1.1-usb.config`; built on the Pi with `make KCONFIG_CONFIG=~/afc-lite-build/.config OUT=~/afc-lite-build/out/`; `klipper.bin` 44448 bytes, sha256 `23aad3b567366f2942c5fcf68d01d2c563e19b3c6f4eb4673543ec08463045b0`.
- HH eSpooler (installed code, `extras/mmu/unit/mmu_espooler.py`): per-gate `respool_motor_pin_N`/`assist_motor_pin_N`/`enable_motor_pin_N`/`assist_trigger_pin_N`, unit key `espooler : <name>`; pins go through `setup_pin` so `bt1:PXn` on another MCU works; unconfigured gates are skipped.
- Suspect: enable pins use `setup_start_value(self.last_value, ...)` (a dict, truthy), so enable may start HIGH. Verify before motor tests.
- Pre-existing unrelated: validate.sh webcam FAILs (Brio not found).
- Flashed: `dfu-util -a 0 -d 0483:df11 -S 346033803033 -s 0x08000000:leave -D klipper.bin` (trailing "Error during download get_status" is the normal reboot-on-leave message). Re-enumerated as `1d50:614e stm32h723xx`; persistent path for `[mcu bt1]`: `/dev/serial/by-id/usb-Klipper_stm32h723xx_4D0028000A51333033333834-if00`. Octopus and CAN adapter unchanged. Not yet registered in Klipper.
- 2026-12-13: converted to CAN with the Katapult and Klipper builds below. Double reset entered Katapult; the Klipper flash verified and the board appeared as CAN UUID `54da73e737c5`, application Klipper. The printer remained shut down after a prior `unit0` communication loss.
- Mechanical check: lane 1 spool motor ran in the direction the operator described as feeding; the operator identified it as the far wheel on the middle box and reported it slightly seized. Inspect or rework before further operation.
- 2026-12-13 retest after mechanical work: middle box wheel 1 spun well; the operator continued adjustments.
- After further adjustment, a 60-second retest completed and the operator was satisfied with middle box wheel 1.
- Mechanical check: lane 2 spool motor ran for a five-second command; the operator identified it as wheel 2 on the middle box and reported that it spun only with assistance. Inspect or rework.
- 2026-12-13 retest after mechanical work: middle box wheel 2 did not run well; the operator adjusted it again.
- After further adjustments and retests, the operator reported that wheel 2 still binds when seated, possibly due to misshapen parts. Rebuild before relying on it; it has not been disabled in software.
- Mechanical check: lane 3 spool motor ran for a five-second command; the operator reported middle box wheel 3 worked without issues.
- Mechanical check: lane 4 spool motor ran for a five-second command; the operator reported middle box wheel 4 worked without issues.

## Second board (2026-12-12)

- Flashed the same saved binary, verified against the SHA-256 above, to DFU serial `345E337A3033` at `0x08000000`. The download completed; `dfu-util` reported the same get_status error on reboot.
- Re-enumerated as `/dev/serial/by-id/usb-Klipper_stm32h723xx_470026000A51333033333834-if00`. Printer remained ready; the board has not been configured or motor-tested.
- 2026-12-13: converted to CAN using Katapult and Klipper on PB8/PB9 at 1 Mbps, 25 MHz crystal, with the application at `0x08020000`. Katapult was installed through DFU; a double reset was needed to enter it. Klipper flash verified and the board appeared as CAN UUID `e502e28957a6`, application Klipper. The printer remained shut down after a prior `unit0` communication loss.
- Mechanical check: lane 1 spool motor ran for a five-second command; the operator reported wheel 1 worked perfectly.
- 2026-12-13 retest: right box wheel 1 ran perfectly.
- Mechanical check: lane 2 spool motor ran for a five-second command; the operator reported wheel 2 worked perfectly.
- 2026-12-13 retest: right box wheel 2 ran perfectly.
- Mechanical check: lane 3 spool motor ran for a five-second command; the operator reported wheel 3 worked perfectly.
- 2026-12-13 retest: right box wheel 3 ran perfectly.
- Mechanical check: lane 4 spool motor ran for a five-second command; the operator reported wheel 4 spun but needs work.
- 2026-12-13 retest: right box wheel 4 ran perfectly.

CAN builds on the Pi: `~/afc-lite-can-build-20261213/katapult/` (Katapult `v0.0.1-115-g3b973a4`, binary SHA-256 `52f9c281ccca2bcaf995cecaf2dfa95bec0c189a4e48c8cf97bb6381d5e63fc7`) and `~/afc-lite-can-build-20261213/klipper/` (Klipper `v0.13.0-697-g430a2a8a0`, binary SHA-256 `be4d7a7beace329fd2bc458a74533b2fea55555ed875f1d1504f25d7ab4a21e8`). Each directory contains its generated `.config` and `out/`.

The `.config` files for these CAN builds are saved as `firmware/afc-lite-v1.1-can.config` and `firmware/afc-lite-v1.1-can-katapult.config`.

## Third board (2026-12-12)

- Flashed the same verified binary to DFU serial `345833463033` at `0x08000000`. The download completed; `dfu-util` reported the same get_status error on reboot.
- Re-enumerated as `/dev/serial/by-id/usb-Klipper_stm32h723xx_130020000C51333033333834-if00`. Printer remained ready; the board has not been configured or motor-tested.
- 2026-12-13: converted to CAN with the same Katapult and Klipper builds above. Double reset entered Katapult; the Klipper flash verified and the board appeared as CAN UUID `226460898c6c`, application Klipper. The printer remained shut down after the prior `unit0` communication loss.
- Mechanical check: lane 1 spool motor ran for a five-second command; the operator identified it as the left box's first wheel and reported it worked without issues.
- 2026-12-13 retest after mechanical work: left box wheel 1 ran perfectly.
- Mechanical check: lane 2 spool motor ran for a five-second command; the operator reported left box wheel 2 is seized and needs rework.
- 2026-12-13 retest after mechanical work: left box wheel 2 ran perfectly.
- Mechanical check: lane 3 spool motor ran for a five-second command; the operator reported left box wheel 3 worked perfectly.
- 2026-12-13 retest after mechanical work: left box wheel 3 ran perfectly.
- Mechanical check: lane 4 spool motor ran for a five-second command; the operator reported left box wheel 4 worked perfectly.
- 2026-12-13 retest after mechanical work: left box wheel 4 ran perfectly.

## Session 2026-12-26 - lane to gate commissioning (cold)

- The boxes are now stacked. `bt_left` (lanes `bt_feed_0..3`) is the **bottom** box. Operator reports tubes run in order from the bottom: bottom to gates 0-3, middle 4-7, top 8-11. **`bt_right` (`bt_feed_8..11`) is now the MIDDLE box and `bt_middle` (`bt_feed_4..7`) is the TOP box** (operator watched the feeders). So gates 4-7 = feeders 8-11 and gates 8-11 = feeders 4-7. The binding wheel (feeder 5) is top lane 2 = **gate 9**, which stays disabled; gate 5 is usable.
- **0.3 A was too low:** the feeder stalled at 15-30 mm/s. At **0.6 A** it grabs and feeds. Now set for all lanes.
- **Spool wheels must turn with the feeder.** `mmu/staged/boxturtle_wheels_commissioning.cfg` (Pi: `mmu/base/zz_bt_wheels_commissioning.cfg`) adds the pins tested on 2026-12-13 plus `BT_FEED LANE= MOVE= SPEED= WHEEL=` and `BT_OFF`. Lane 5's wheel is left out on purpose.
- **`tools/bt_gate_test.py LANE GATE`** (run on the Pi) feeds until the encoder counts, does 3x100 mm with the feeder synced to `unit0_gear`, retracts, and parks.
- **The ERCF gear cannot reliably pull through an idle feeder:** 40 mm commanded, 30 mm measured. With the feeder synced: 97-98 mm per 100. Normal `MMU_LOAD`/prints do NOT sync the feeder yet, so do not use them with a BoxTurtle lane until that is built.
- Encoder resolution (0.9434) is the only distance reference here; no ruler check was made.
- **Selector crash (100 mm/s here was superseded by 40 mm/s, see 2026-12-27):** at 200 mm/s / 0.4 A the selector motor skipped (11-140 mm lost per long move; reproduced by comparing step counts between homings). 0.4 A also skipped at gate 11 at 60 mm/s and once at 100 mm/s. Now **0.5 A, 100 mm/s**: 7+ passes over all gates incl. 11 with 0.01 mm drift. Drag near gate 11 is still worth cleaning.
- **Wheel settings, universal for all lanes** (in `BT_FEED`/`_BT_WHEEL`, 100 mm/s, feeder 0.8 A):
  - Forward: full power for 0.35 s with the feeder starting 0.2 s in, then 50%. Starting a heavy spool needs far more torque than keeping it turning.
  - Rewind: 100%, feeder starts 0.25 s before the wheel, wheel stops 0.2 s early.
  - What failed: 23-40% stalls under a loaded spool; 85% constant forward throws loops; at 60 mm/s the wheel outruns the filament and grinds.
  - `MMU_TEST_MOVE` blocks until the move ends even with `WAIT=0`, so a wheel started after it runs too late.
  - Open: the wheels buzz (likely the 50 Hz software PWM).
- **Pickup:** `BT_FEED LANE=n MOVE=240 SPEED=8 WHEEL=0` while nudging the filament in, then `tools/bt_gate_test.py LANE GATE`.
- Lane 1 (gate 1): the Bowden had come off, then the tip caught at the gate inlet once. Twice it needed 250-300 mm to reach the encoder from park; cause unknown.

| Lane | Gate | Result |
|---|---|---|
| 0 (bottom 1) | 0 | PASS: final settings, forward 299/300, rewind 288/290 |
| 1 (bottom 2) | 1 | PASS: 299/300, 314/318 |
| 2 (bottom 3) | 2 | PASS: 297/300, 281/287. An earlier rewind read 224/316 at 75% wheel power, not repeated |
| 3 (bottom 4) | 3 | PASS: 298/300, 313/317 |
| 4 (top 1) | 8 | PASS: 294/300, 272/282 (most slip of the lanes so far) |
| 5 (top 2) | 9 | DISABLED: spool wheel binds, needs rebuild |
| 6 (top 3) | 10 | PASS on retry: 293/300, 298/311 (first try missed the gate: selector had lost steps) |
| 7 (top 4) | 11 | PASS: 295/300, 286/298 |
| 8 (middle 1) | 4 | PASS: 298/300, 292/294 |
| 9 (middle 2) | 5 | PASS: 298/300, 310/316 |
| 10 (middle 3) | 6 | PASS: 298/300, 312/316 |
| 11 (middle 4) | 7 | PASS: 298/300, 303/306 |

2026-12-27 follow-up:

- Selector: 100 mm/s lost 11-12 mm on every trip to gate 11 (7 of 7 passes that day, plus one 27 mm loss on a gate 10 path; it soaked clean the day
  before). 40 mm/s was clean: 3 trips to gate 11, then 4 passes of 8,2,11,4,10,1,11,5,11, worst drift 0.05 mm.
  `selector_move_speed` is now 40. Suspected cause is entry-tube side load at the far end (operator: holding the tubes
  down helps); not proven, and the tubes still need strain relief.
- Forward moves under 300 mm: no wheel lead, 80 ms kick, wheel off halfway, and the approach uses 100 mm steps. Full
  kicks on repeated 50 mm steps threw loose loops; only scaling the kick down was still too much.
- Only gate-level movement is validated. Feeders and wheels are not driven by MMU_LOAD, tool changes or prints yet.
- Forward cruise lowered from 50% to 30% (operator: kick is right, but normal forward moves overfeed). NOT YET TESTED.
- `[bt_follow]` (klipper_extras/bt_follow.py): the gate's feeder and wheel follow the ERCF gear and extruder. Cold gate
  load/unload passed. On by default since 2026-12-27, after two clean prints. Run `BT_FOLLOW ENABLE=0` before `tools/bt_gate_test.py`.
- First hot load (gate 0) reported "Loaded" but was not: an old broken filament piece blocked the extruder. Operator removed
  it; 170 mm then fed freely, but the extruder alone moved 0 mm of filament (encoder), so it is not gripping yet.
- OrcaSlicer CLI works if every profile JSON has `"from": "system"` and `"instantiation": "true"`.

### First print with everything in sync (2026-12-27)
- `thread_test_ring_ABS.gcode` from gate 0 completed: 70 layers, 31 min, 4665 mm, 164 wheel nudges, no pauses. The encoder total runs
  about 9 % above filament used; it counts retractions in both directions, so that is expected.
- **bt_follow bug, fixed:** the print-time wheel nudge was scheduled 0.2 s ahead of the MCU clock, behind motion Klipper had already
  flushed, and shut `bt_left` down ("Timer too close"). It now uses `register_lookahead_callback`, as SET_PIN does.
- **Do not test extruder grip with `MMU_TEST_MOVE MOTOR=extruder` while BT_FOLLOW is on:** the feeder stays attached to the idle gear
  and clamps the filament, so the encoder reads about 0. Use `MMU_SYNC_GEAR_MOTOR SYNC=1` and G1 E moves.
- The print started with filament already loaded. A clean automatic load from the gate to the nozzle was proven later the same day (next section).

### Exhaust coupler print, full cycle on gate 0 (2026-12-27)

- `exhaust_coupler_M5_ABS.gcode`: complete, 372 layers, 2 h 34 min printing, 24985 mm used, no pauses,
  FlowGuard 95-100% at the 15 min samples, 988 wheel nudges since the last Klipper restart.
- Happy Hare's automatic load on gate 0 is now proven: 999.4 mm moved, 974.5 mm measured, teal confirmed
  at the nozzle. Other gates have not been loaded to the nozzle.
- Automatic unload succeeded, with the same mild slip warning as after the ring (922.9 mm moved, 902.8 measured).
- The fan sleeve has a boss with a 4.5 mm radial hole for an M5 set screw.

## Lane LEDs and assisted loading (2026-12-27)

Cause of both problems: nothing on the Pi used the boxes' LEDs or switches. There was no neopixel or `[mmu_leds]`
section, and every `mmu_entry_switch_pin` was blank.

- `mmu/staged/boxturtle_leds_sensors.cfg` (Pi: `mmu/base/zz_bt_leds_sensors.cfg`): LEDs on PE14, 4 per box, GRBW, in gate
  order `bt_left`, `bt_right`, `bt_middle`; entry switches on PC5/PB0/PB1/PB2.
- **Entry switch polarity is `^!`** (ArmoredTurtle's `prep`). Happy Hare's AFC-Lite map lacks the `!` and reads backwards.
- LED meaning: green = parked at the ERCF gate, orange = filament present but not loaded, off = empty, breathing cyan =
  loading, the selected gate pulses.
- `printer.cfg` includes `mmu/base/mmu_*.cfg` twice, the second time after the `zz_` files. A blank option left in
  `mmu_hardware_unit0.cfg` therefore overrides the `zz_` one.
- Assisted load: entry switch closes -> Happy Hare runs `MMU_PRELOAD` -> `bt_follow` grips at 8 mm/s until the exit switch
  closes, feeds 100 mm steps until the ERCF encoder counts, backs up behind it -> Happy Hare homes and parks -> the feeder
  is released. Limits: 240 mm to grip, 1500 mm to arrive. On failure the gate goes orange; retry with `MMU_PRELOAD GATE=n`.
- It only runs when idle with nothing loaded in the toolhead. Filament inserted during a print just turns the gate
  orange; run `MMU_PRELOAD GATE=n` afterwards.
- The exit switches (PE8-PE11) are read by `bt_follow` only. Do not give them to Happy Hare as `mmu_exit`: it would
  treat filament at the BoxTurtle as already parked at the ERCF.
- Entry switches now also give runout detection while printing.
- Gate 9 has no entry switch configured, so it never autoloads (its wheel binds).
- After changing `bt_follow.py`, restart the klipper **service**; `RESTART` keeps the old module.
- The selected gate pulses dim orange when it is empty; other empty gates are off.
- **Unload: never pull a loaded lane by hand, that back-drives the feeder.** Use KlipperScreen > BoxTurtle > Unload lane, or
  `BT_UNLOAD GATE=n`. It runs `MMU_EJECT`, which `bt_follow` turns into a powered rewind (feeder and spool wheel, servo up)
  until the exit switch opens, plus 40 mm. The toolhead must be unloaded first, and both macros refuse during a print.
- **Lane distance:** the first loads and unloads measure exit switch to ERCF encoder, then the value stays. Each later run is compared
  with it: more than 15 mm off is reported as small, more than 50 mm as large, and three runs off the same way ask for the feeder distance
  wizard. The last 10 of each are kept. `BT_LANES` shows them, `BT_LANES GATE=n RESET=1` measures again (new tube),
  `BT_LANES GATE=n LENGTH=mm` sets it. A load now goes to 60 mm before the encoder in one move, and gives up 300 mm past the distance.
- Tube length (exit switch to ERCF encoder) is learned per lane and saved as `bt_lane_length_<feeder>`. The first unload of a lane
  goes in 50 mm steps; later ones do length minus park distance minus 60 mm in one move, then creep to the switch.
- Hands-on test, gate 1: rewind stopped on the switch after 1100 mm and the filament came out free; a fresh end was
  detected, gripped after 30 mm, parked, LED green. Learned length 1069 mm. So the exit switch works on that lane; the other
  lanes' exit switches read "filament" but have not been seen to open.
- Hands-on tests, one lane per box (gates 1, 4, 8): rewind and self-started load passed, each moving only its own lane's
  switches. The one-move rewind with a learned length passed on gates 1 and 8. Learned lengths: 1062, 826, 820 mm.
- Gate 8: the end stays at the entry switch after a rewind, even with spool wheel pulses. It is out of the gears and lifts out
  freely; the console says "pull it gently".
- Happy Hare ignores switch events for 0.5 s after each one, so filament pulled out and pushed straight back in was missed.
  `bt_follow` now reports an insert itself if the switch opened, has been closed 1.5 s and the gate is still empty.
- Not tried yet: hand insert on gates 0, 2, 3, 5, 6, 7, 10, 11, and a print with the entry switches active (they did not
  flicker during loads or rewinds).
- Logic tests: `python -m unittest tools/test_bt_follow_load.py`.
