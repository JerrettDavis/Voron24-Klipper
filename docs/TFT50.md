# BTT Pi TFT50 V2.1

The TFT50 uses the Raspberry Pi 4 DSI display connector. KlipperScreen runs
on the Pi and connects to Moonraker at 127.0.0.1:7125. It does not require
flashing the printer MCUs or the firmware for BTT's separate serial TFT range.

## Configuration

- `KlipperScreen.conf` names the local printer Voron24.
- `moonraker.conf` adds KlipperScreen to the update manager.
- Pi OS: Debian 12 Bookworm, kernel 6.12.87+rpt-rpi-v8 at setup time.
- KlipperScreen installed from the official repository, initial revision
  `911c75bf`, using X11, a systemd service, and the existing NetworkManager.

The Pi boot configuration is `/boot/firmware/config.txt`. Automatic detection
did not expose a DSI connector or touchscreen. The following explicit overlay
was tested under `[all]`, retaining `dtoverlay=vc4-kms-v3d`:

```ini
display_auto_detect=0
dtoverlay=vc4-kms-dsi-7inch
```

This is the Raspberry Pi compatible 800x480 DSI panel driver; its name refers
to the original Pi display, not the physical size of the TFT50.

**Current boot configuration:** the explicit overlay test was reverted to the
original configuration (`display_auto_detect=1`, no explicit DSI panel overlay)
after cable reseating and a restart produced a continuous DSI LP0/LP1 contention
error storm. The tested configuration is saved on the Pi at
`/home/jd/tft50-config.forced-overlay-test`. Do not force the panel driver again
without resolving the display link or obtaining evidence of a driver mismatch.

## Verification on 2026-10-19

After installation and reboot:

- KlipperScreen, Klipper, and Moonraker services are active; Klipper is ready.
- Moonraker reports KlipperScreen `v0.4.7-198-g911c75bf`, valid, pristine,
  current with upstream, with no update-manager warnings.
- KlipperScreen connects to Voron24 and renders its main menu with live
  temperatures in an 800x480 X11 framebuffer (captured and visually checked).
- The explicit overlay exposes `card1-DSI-1`, reporting 800x480.
- Physical display and touch are **not verified working**: kernel reports
  backlight enable error `-5` and touchscreen probe error `-5`. A direct
  brightness write also returns I/O error. Reads from candidate touch addresses
  `0x14`, `0x38`, and `0x5d` on the display I2C bus 10 all return I/O error.
- Pi reports `throttled=0x0`.

The V2.1 board has three buttons, labelled `Light+`, `DIR`, and `Light-`,
as confirmed by the vendor's V2.1 board drawing. The older V2.0 manual describes
a brightness knob and power indicator and must not be used for these controls.
The vendor's V2.1 product images show DSI-only operation. Do not add a separate
5V supply based on the requirements of a different Pi display.
Next: try `Light+`, then inspect the ribbon with power off if communication
still fails. A forced DRM connector does not prove physical screen detection.

At the 19:45 restart after the user reseated the ribbon, the DSI bus reported
LP0/LP1 contention errors and display control requests changed from I/O errors
to timeouts. There was still no touchscreen input device. Klipper remained ready.
The explicit overlay was reverted and the Pi rebooted to stop forcing this link.
SSH did not return within two minutes of the reboot request; a physical power
cycle was requested. Recovery and physical display operation remain pending.

At 19:55 after a physical restart, SSH recovered and Klipper reported ready.
The original automatic display configuration was confirmed restored, with no
DSI connector or touch input detected. A temporary runtime `i2c0 pins_44_45`
overlay exposed the display control bus as `/dev/i2c-22`. Reads at `0x45`,
`0x38`, `0x14`, and `0x5d` all timed out, even without the panel driver loaded.
The temporary overlay was removed; `dtoverlay -l` reported no runtime overlays.
Pi reported `throttled=0x0`. Display link, ribbon orientation/type, and the
physical panel still require investigation.

## Backups and diagnostics

Pre-change backups on the Pi:

- `/home/jd/tft50-config.txt.before`
- `/home/jd/tft50-cmdline.txt.before`
- `/boot/firmware/config.txt.tft50-before`
- `/home/jd/moonraker.conf.tft50-before`

Installer output: `/home/jd/tft50-install.log`.

```bash
systemctl status KlipperScreen --no-pager
journalctl -u KlipperScreen -b --no-pager -n 80
ls /sys/class/drm
cat /proc/bus/input/devices
```

If the DSI controller cannot communicate with the panel after enabling the
overlay, power off before checking ribbon seating, contact orientation,
the DSI connector, and screen power. A software connector alone does not
prove that the physical panel responds or touch works.

To restore the boot configuration, copy its backup back to
`/boot/firmware/config.txt` and reboot while the printer is idle.

References: [KlipperScreen installation](https://klipperscreen.readthedocs.io/en/latest/Installation/),
[BTT display hardware](https://github.com/bigtreetech/BIGTREETECH-TouchScreenHardware),
[V2.1 vendor product page and board drawings](https://biqu.equipment/products/bigtreetech-pi-tft43-v2-0-screen-board),
[Raspberry Pi display documentation](https://www.raspberrypi.com/documentation/accessories/display.html).
