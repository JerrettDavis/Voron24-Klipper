# BoxTurtle 1 (AFC-Lite v1.1) – flash and install runbook

Status (2026-10-27): Pi reachable at 10.0.0.23 (DNS name pointed at a stale 10.0.0.151; host key fingerprint matched).
Gate 0/1 done, backup taken, firmware **built and flashed (2026-10-27 22:56)**. Source work order:
`boxturtle-erfc-agent-handoff.md` (BoxTurtle = upstream eSpooler for ERCF gates 0-3;
Happy Hare stays the only MMU manager, no AFC host software).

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
- Firmware: `firmware/afc-lite-v1.1-usb.config`; built on the Pi with `make KCONFIG_CONFIG=~/afc-lite-build/.config OUT=~/afc-lite-build/out/`; `klipper.bin` 44448 bytes, sha256 `23aad3b567366f2942c5fcf68d01d2c563e19b3c6f4eb4673543ec08463045b0`. Not flashed.
- HH eSpooler (installed code, `extras/mmu/unit/mmu_espooler.py`): per-gate `respool_motor_pin_N`/`assist_motor_pin_N`/`enable_motor_pin_N`/`assist_trigger_pin_N`, unit key `espooler : <name>`; pins go through `setup_pin` so `bt1:PXn` on another MCU works; unconfigured gates are skipped.
- Suspect: enable pins use `setup_start_value(self.last_value, ...)` (a dict, truthy), so enable may start HIGH. Verify before motor tests.
- Pre-existing unrelated: validate.sh webcam FAILs (Brio not found).
- Flashed: `dfu-util -a 0 -d 0483:df11 -S 346033803033 -s 0x08000000:leave -D klipper.bin` (trailing "Error during download get_status" is the normal reboot-on-leave message). Re-enumerated as `1d50:614e stm32h723xx`; persistent path for `[mcu bt1]`: `/dev/serial/by-id/usb-Klipper_stm32h723xx_4D0028000A51333033333834-if00`. Octopus and CAN adapter unchanged. Not yet registered in Klipper.
