# Printer guard

Watches the printer, repairs what is safe to repair, and explains the rest in plain words with the wizard or command that fixes it.

**State:** tested against a simulated printer (`tools/test_printer_guard.py`). No automatic repair and no vibration sweep has run on the
real printer yet. The vibration limits are provisional.

## Where it talks to you

| Where | What |
|---|---|
| KlipperScreen | open problems at the top of **Calibrate**, each with a button for its fix |
| Mainsail and KlipperScreen | a dialog, only when something needs you and nothing prints and no wizard runs |
| MMU pause dialog | Happy Hare's own dialog gets a "What to do" line |
| Shutdown screen | the reason in plain words below Klipper's message |
| Mini12864 | **Calibrate > Problems** |
| Console | every message. `PRINTER_GUARD` lists what is open, `FIX=<code>` starts the fix, `CLEAR=<code>` or `CLEAR=all` dismisses |
| Phone | optional: fill in `[notifier guard]` in `moonraker.conf`, then `notifier: guard` in `calibration_wizard.cfg` |

A problem disappears when its condition is gone, its wizard was completed, or the print was resumed. Minor ones expire after 10 minutes;
the others stay until you dismiss them. A dismissed lane problem stays away until it was gone once and comes back.

Where a picture helps, the Calibrate page also has **Show me**: a short 3D film of the repair (all of them: `/server/guide/`).

## What it repairs by itself

| Problem | Action | Limit |
|---|---|---|
| Probe readings scatter while levelling or meshing | lifts, wipes the nozzle, repeats the command. If it fails again: **hot clean** (below), homes Z and repeats once more | one of each per command, then the original error and the dialog. 3 repairs in a week are reported |
| A tool change fails in the MMU | Happy Hare unloads and loads again (`retry_tool_change_on_error: 1`) | once, then it pauses. 3 in a week are reported |
| Klipper cannot reach a board at start-up | Moonraker waits for the CAN bus, then does a firmware restart | twice quickly, then ever slower (up to every 5 minutes) until it answers |
| A board drops out while nothing is printing | firmware restart | at once 3 times an hour, after that every 5 minutes, with what to check |
| The CAN interface is down, stuck in bus-off, or was re-plugged | `can0-watch.timer` sets it up again within 30 s (`tools/system/`, install with `tools/restore.sh can0`) | - |
| Resonance shifted a little since the baseline | the filter follows for this print; the saved one returns afterwards | up to 8 % |

It **never** restarts after an emergency stop, a heater fault or any shutdown other than lost communication, never restarts
a lost board during a print, never resumes a paused print, never switches a heater on except the nozzle for a hot clean, and
never moves filament unless you press a button. A board that is hung or unpowered still needs a power cycle: no restart reaches it.

## Hot clean
Only after a probing command already failed, was wiped and failed again:
1. The head goes over the purge bucket and the nozzle heats to the loaded material's temperature, held between 220 and 250 °C.
2. Once there, it scrubs on the brush.
3. The target drops to the probing temperature (what was set before, at most 150 °C because Tap touches the bed), the part
   fan runs at full, and the scrubbing goes on until the nozzle has cooled.
4. Z is homed again and the command is repeated. The old nozzle target and fan speed are put back.

If the nozzle does not heat or cool in time, nothing is probed. `deep_clean: False` in `[printer_guard]` switches it off.

## What it recognises

- Probe, homing, levelling, heater, sensor, motor driver, board connection and MMU errors: the table is `klipper_extras/printer_guard/rules.py`.
  To add one, add a `rule(...)` with a piece of the real message, and that message to the test.
- BoxTurtle lane switches, only while idle: a switch that stays on after the filament is gone, two switches that contradict each other,
  flickering, and a loaded lane the MMU believes empty. The **Lane switches** wizard tests a lane and says which switch to move, and which way.

## Vibration check before a print (optional)

1. Calibrate belts and input shaper, then run the wizard **Quick check baseline** (`vibration_baseline`).
2. Switch it on there, in **Calibrate > Vibration**, on the Mini12864, or with `PRINTER_GUARD VIBRATION=1`.
   For a single print use `START_PRINT ... VIBRATION_CHECK=1` (or `=0`). `VIBRATION_CHECK` runs it by hand once the printer is homed.

It shakes about 20 s per axis around the known resonance, after homing and before the bed mesh, and compares with the baseline:

| Result | What happens |
|---|---|
| Unchanged (within 1.5 Hz or twice the repeatability) | nothing |
| Up to 8 % shifted | the filter follows for this print. Three in a row in one direction: suggests the input shaper wizard |
| More than 8 %, or 2.5 times stronger or weaker | the filter stays, and a belts, shaper and baseline calibration is suggested |
| Peak at the edge, sensor error, no or outdated baseline | the check is skipped with a message. **It never stops a print** |

A new belt or shaper calibration makes the baseline outdated. History is in `printer_health.json`.

## First runs, with someone at the printer

1. `VIBRATION_CHECK` by hand after the baseline: it should say "unchanged" twice in a row.
2. A print with the check on. Watch that the head stays clear of everything during the sweep at Z 50.
3. The wipe-and-retry only shows when the probe really scatters. Watch the first one.
