# Everyday touchscreen UI

A KlipperScreen add-on, a set of panels and four themes for the 800x480 TFT50. KlipperScreen itself is not modified.
Colours, type and icons are described in [KlipperScreen themes](SCREEN_THEMES.md).

## Layout

One rail on the left, the same everywhere: **Home**, **Control**, **Filament**, **Files**, **More**, then Back (only on
pages below those), the notification bell, and power. Power becomes the emergency stop during a print and on any page
that can move the machine.

| Page | What is on it |
|---|---|
| Home | Latest file with Print and All files; nozzle, bed and chamber with a 10-minute graph; all 12 lanes and the selected filament |
| Control | Move, Extrude, Limits; Temperature, Fan, LEDs, Pins; Warm bed for ABS, Home all axes, Cool down (each confirmed) |
| Filament | The three BoxTurtles as stacked. A tap opens that lane: Change spool, Preload, Eject. Spool library below |
| Files | KlipperScreen's file browser. Closed while a print is running or paused |
| More | Calibrate (Guided setup, Probe offset, Bed Mesh, Input Shaper), print tools, system pages |

While printing, Home is the job page: state, file, thumbnail, percentage, time left, layer, temperatures with graph,
filament, and Pause, Adjust, Skip object, Cancel. A finished job offers Done, Cool down and Choose another print.

The hubs are built from KlipperScreen's own menus, so an entry added to the menu configuration appears on them.
**Appearance > Classic screen** returns to KlipperScreen's stock screens; **New UI** in the rail comes back.

## Recovering a paused print

A filament fault keeps the job page, names the lane and reason, and offers **Fix filament**:

1. **Unlock** (`MMU_UNLOCK`)
2. **Load again** (`MMU_LOAD_RETRY`, from `mmu_recovery.cfg`), or **mark it loaded** (`MMU_RECOVER LOADED=1`)

Each step is confirmed. **Resume** stays off until Happy Hare's `print_state` is no longer `pause_locked`, it is idle,
and it reports filament in the nozzle. An ordinary pause just shows Resume.

**This flow has not been run against a real fault.** It was built from the installed Happy Hare source and tested with
simulated status. Watch the first one.

`mmu_recovery.cfg` now also refuses `MMU_LOAD_RETRY` while printing. That takes effect at the next Klipper restart.

## Safety rules the screen keeps

- No file can be started while a print is running or paused (Klipper would replace a paused job).
- The rail is disabled on the shutdown/error page, so it cannot hide Firmware Restart.
- In the print question, Cancel holds the focus, Print is the wide button and Delete sits apart.
- Lanes move only when idle with the nozzle empty. `Preload` parks a lane at the selector, it does not load the nozzle.

## Motion

Button states ease over 140 ms, pages fade in, and the progress line glides. **Appearance > Animation** turns all of
it off, including the calibration guide clips.

## Review

Four independent review agents (visual design; task flow; accessibility and touch; motion and code) reviewed real GTK
renders and the source over three to four rounds until each reported nothing blocking. That is a design review, not a
test on hardware.

Left open:

- The print question does not warn when the file's material differs from the loaded lane.
- No "save Z offset" button after adjusting during a print, and no gantry-level tile.
- KlipperScreen's own pages (Move, Extrude, Temperature, Adjust, print question) are restyled, not redesigned.
- Rail and switch targets (about 9x7 mm) are small for gloves; guide clips have no pause button.

## Captures

Taken on the printer, idle:

![Home](screen-ux/home.png)
![Control](screen-ux/control.png)
![Filament](screen-ux/filament.png)
![One lane](screen-ux/lane.png)
![More](screen-ux/more.png)
![Appearance](screen-ux/settings.png)
![Temperature](screen-ux/temperature.png)
![Files](screen-ux/files.png)
![Print question](screen-ux/print-confirm.png)

Rendered by the same GTK with **simulated** printer data; nothing was printed, paused or heated:

![Printing](screen-ux/printing-preview.png)
![Paused on a runout](screen-ux/paused-preview.png)
![Recovery steps](screen-ux/recovery-preview.png)
![Complete](screen-ux/completed-preview.png)
![Cancel question](screen-ux/cancel-preview.png)
![First run](screen-ux/welcome.png)

## Install, disable, check

`tools/install-extras.sh` copies the add-on, panels, themes and the Geist font. It needs KlipperScreen's `_load_addons`
hook and `enable_addons: True` in `[main]`. Restart only KlipperScreen, with the printer idle. To disable the add-on,
set `enable_addons: False` (also remove any saved `#~# enable_addons` line) and restart KlipperScreen.
Which screens are shown is remembered in `klipperscreen/ui-state.json` (ignored by git).

```text
python -m unittest discover -s tools -p test_simple_ui.py       # anywhere
tools/render_screens.sh  <user@printer> <out dir> [theme]       # GTK tests and renders, simulated data
tools/snapshot_screens.sh <user@printer> <out dir>              # captures from a second, throwaway KlipperScreen
```

The snapshot tool only opens pages. It deliberately skips KlipperScreen's Input Shaper page, which reads the
accelerometer as soon as it opens.
