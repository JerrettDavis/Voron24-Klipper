# Everyday touchscreen UI

The custom themes are appearances. **Simple mode** changes the actual home, printing, filament, preparation and
settings workflows, with progressive disclosure instead of graphs, tuning controls and diagnostics on every page.
**Advanced mode** uses the untouched native KlipperScreen home and job panels and all its existing capabilities.

## Everyday flow

- First run introduces file selection, Spoolman assignments and automatic print preparation, with live printer and
  Spoolman connection indicators.
- Home has four tasks: **Print**, **Filament**, **Prepare** and **Settings**. Only nozzle, bed and chamber temperatures
  are shown; auxiliary sensors, graphs and tuning values remain in advanced mode.
- Print opens the existing native file browser and print confirmation. No second upload, slicing or print-start
  implementation is introduced. The existing START_PRINT/END_PRINT, heat soak and Happy Hare checks still own the job.
- The print screen shows the model thumbnail, progress, an explicitly approximate remaining time, layer, selected
  filament and three temperatures. Preparing, heat soaking, paused, failed, cancelled and complete states are distinct.
  Pause/resume use native Moonraker print methods; cancel requires confirmation. Errors are visible, not treated as success.
  Attention states prioritize the reason and recovery actions over the thumbnail, filename and secondary layer information.
- Filament shows the selected physical lane and its actual Happy Hare gate-map/Spoolman material and colour.
  Actual colours use a bordered swatch; names stay readable even for black or dark filaments.
  Blank `active_filament` data never substitutes Generic PLA. Existing BoxTurtle load/unload and Spoolman assignment
  panels remain the source of truth. Movement controls are disabled during prints.
- Prepare offers confirmed ABS bed warming (100 C, matching the checked-in ABS profile), homing and heater shutdown.
  It never starts a print or runs heat soak automatically. Commands are checked again at confirmation time to prevent
  preparation after a print has started.
- Settings offers native theme selection and full settings. **Advanced** in the sidebar switches to full native controls;
  **Simple mode** returns without restarting services or issuing printer commands.

UI mode and completion of the introduction persist independently of the theme, in
`klipperscreen/ui-state.json` inside the printer configuration. The file is ignored by Git but included in recovery archives.
Unreadable settings produce a visible warning and select stock advanced controls.

## Actual touchscreen captures

These are captures from the deployed printer, not layout mockups. The print screen shows the completed camera-mount
job; no new print was started to take these images.

**Simple home**

![Simple home](screen-ux/home.png)

**Completed print**

![Completed print](screen-ux/completed-print.png)

**Full native advanced mode**

![Advanced mode](screen-ux/advanced.png)

**Guided first run**

![First run](screen-ux/welcome.png)

**Filament**

![Filament](screen-ux/filament.png)

**Settings**

![Settings](screen-ux/settings.png)

## Installation and fallback

`tools/install-extras.sh` copies the panels, layout CSS and `addons/simple_ui.py`. It requires the installed
KlipperScreen's native `_load_addons` hook and refuses unsupported versions rather than modifying upstream code.
`enable_addons: True` in `[main]` enables the integration. Restart only KlipperScreen, while the printer is idle.
No Klipper, Moonraker, Happy Hare or firmware upgrade is needed.

To keep the application running but show the full native UI, select **Advanced**. To disable the integration entirely,
set `enable_addons: False` in `[main]`, remove any saved `#~# enable_addons = ...` override, and restart only KlipperScreen.
Select **KlipperScreen** or **Z-bolt** for the stock appearance. UI and appearance fallbacks are separate.

The add-on routes only native `main_menu` and `job_status` panel loading and suppresses automatic opening of extrusion
controls on pause in simple mode. It leaves upstream files, native file confirmation, alerts, emergency stop and
advanced panels intact. Re-running the installer restores the integration after an upstream reinstall.

## Validation

```text
python -m unittest discover -s tools -p test_simple_ui.py
python -m unittest discover -s tools -p test_screen_themes.py
```

GTK interaction and layout checks must also run in the printer's existing KlipperScreen environment at 800x480,
using simulated printer requests so no test heats, homes, pauses or cancels the real machine.
On the Pi, use `DISPLAY=:0 ~/.KlipperScreen-env/bin/python -m unittest discover -s tools -p 'test_simple*.py'`.
