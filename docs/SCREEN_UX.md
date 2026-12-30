# Everyday touchscreen UI

The custom themes are appearances. **Simple mode** changes the actual home, printing, filament, preparation and
settings workflows, with progressive disclosure instead of graphs, tuning controls and diagnostics on every page.
**Advanced mode** uses the untouched native KlipperScreen home and job panels and all its existing capabilities.

## Everyday flow

- First run introduces file selection, Spoolman assignments and automatic print preparation, with live printer and
  Spoolman connection indicators.
- Home has four tasks: **Print**, **Filament**, **Prepare** and **Settings**. Only nozzle, bed and chamber temperatures
  are shown; auxiliary sensors, graphs and tuning values remain in advanced mode.
  Print is the single dominant action; preparation is explicitly optional. The persistent left rail has original
  icons and labels for **Home**, **Machine**, **Files**, **Filament**, **Settings** and **Advanced**, with an active-view
  indicator. Home returns to current job status while printing or paused; Files reuses the native browser.
  Machine opens the existing confirmed preparation controls. The six destinations keep the same positions across
  Simple-mode views. Native Back appears below them inside deeper native panels, and native alerts and the
  shutdown/emergency-stop control remain available. The safety control stays anchored at the bottom.
- Print opens the existing native file browser and print confirmation. No second upload, slicing or print-start
  implementation is introduced. The existing START_PRINT/END_PRINT, heat soak and Happy Hare checks still own the job.
- The print screen shows the model thumbnail, progress, an explicitly approximate remaining time, layer, selected
  filament and three temperatures. Preparing, heat soaking, paused, failed, cancelled and complete states are distinct.
  Pause/resume use native Moonraker print methods; cancel requires confirmation. Errors are visible, not treated as success.
  Attention states retain the job name and available layer information while prioritizing the reason and recovery
  actions over the thumbnail. A filament-fault pause names the lane/spool and makes **Fix in Advanced** primary.
  **Resume after fixing** remains secondary and is unavailable while Happy Hare reports a lock, runout or operation.
  A normal user pause retains the primary Resume action.
  Completion gives bed-cooling guidance and a native **Choose another print** action; a failed print offers
  **Advanced recovery**, without issuing a printer command. Unknown bed temperatures are never described as safe.
  Cancel is visually subordinate, names the job in its native confirmation, and defaults to **Keep printing**.
  Missing thumbnails use the native neutral file glyph, never an invented model preview.
- Filament shows the selected physical lane and its actual Happy Hare gate-map/Spoolman material and colour.
  Actual colours use a bordered swatch; names stay readable even for black or dark filaments.
  Blank `active_filament` data never substitutes Generic PLA. Existing BoxTurtle load/unload and Spoolman assignment
  panels remain the source of truth. Movement controls are disabled during prints.
  Spool assignment and nozzle state are separate facts. An empty nozzle is normal after END_PRINT; an assigned,
  available lane explains that the print profile loads it at print start. **Manual load/unload** are optional and
  also disabled while a filament operation is active.
- Prepare offers confirmed ABS bed warming (100 C, matching the checked-in ABS profile), homing and heater shutdown.
  It never starts a print or runs heat soak automatically. Commands are checked again at confirmation time to prevent
  preparation after a print has started.
- Settings offers native theme selection and full settings. **Advanced** in the sidebar switches to full native controls;
  **Simple** returns without restarting services or issuing printer commands.
  Advanced in the rail is the persistent mode switch; Settings does not duplicate it. Advanced mode restores the
  native sidebar, with a Simple return control. Switching views closes the keyboard and resets the screen/lock timers,
  but sends no heater, movement or print commands.

UI mode and completion of the introduction persist independently of the theme, in
`klipperscreen/ui-state.json` inside the printer configuration. The file is ignored by Git but included in recovery archives.
Unreadable settings produce a visible warning and select stock advanced controls.

## Design committee

The three-round verdict below applies to the earlier guided-UI revision, not a certification of every subsequent
visual change.

Three independent reviewers assessed the original actual captures for visual finish, everyday usability and
documented commercial-printer interaction patterns. Their initial verdict was **a promising prototype, not yet
commercial-ready**. The agreed refinements were clearer assignment/nozzle language, one dominant home action,
purposeful original task icons, less distracting navigation, and useful completion/recovery guidance.
The revised implementation addresses those gaps without altering the native Advanced panels or copying vendor assets.

After three rounds, the committee found **no remaining critical Simple-mode design defects**. The visual reviewer
judged it commercially credible and visually ready; the usability reviewer judged it a commercially credible beta
for this known machine. Final refinements retained paused-job context, made fault recovery primary and cancellation
subordinate, and verified the native confirmation's Keep printing default. Its message is centered for better balance.
These are design judgments, not production certification: navigation and mode persistence were exercised on the device,
but a new live print/pause/runout/recovery cycle was not performed for this review.

Pattern references, not claims of equivalent hardware features or formal commercial certification:

- [Bambu Lab A1 screen operation](https://wiki.bambulab.com/en/A1/screen-operation): filament selection and load/unload.
- [Creality K2 filament operations](https://wiki.creality.com/en/k2-flagship-series/k2/spool-holder-filament):
  explicit load/unload terminology and operation feedback.
- [Prusa Pro HT90 touchscreen menu](https://help.prusa3d.com/article/lcd-menu-ht90_726409):
  everyday print actions with detailed controls behind More.

## Modern visual direction

The current revision removes neon outlines, corner brackets and coloured tile edges. Graphite surfaces, consistent
14px corners, quieter navigation and the already-installed NanumSquare typeface establish hierarchy without ornamental
frames. A solid, high-contrast primary action replaces the outlined control; its original icon uses matching dark ink.
Smaller task icons, restrained typography and round true-colour spool swatches keep the screen clear at 800x480.
The other three original themes use this same visual system with soft apricot, sage and blue accents.

Two returning reviewers judged the refresh genuinely more modern. The usability review identified that bare-text
secondary controls were too easy to mistake for captions; they now retain quiet tonal containers, including Cancel
and the sidebar mode switch. Supporting text is slightly larger, and disabled controls retain distinct dimmed states.
The follow-up usability review found no remaining deployment blocker in the revised home, paused and filament previews.
These were static design reviews, not a new live runout/recovery cycle.

This is a presentation change: Simple/Advanced switching, native confirmations, fault recovery, Spoolman assignments
and printer macros retain their existing behavior. Stock appearance and full native Advanced controls remain available.

## Actual touchscreen captures

These are captures from the deployed printer, not layout mockups. The print screen shows the completed camera-mount
job; no new print was started to take these images.

**Simple home**

![Simple home](screen-ux/home.png)

**Machine**

![Machine controls](screen-ux/machine.png)

**Files (native browser)**

![Native file browser](screen-ux/files.png)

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

## Active-state validation previews

These are real native GTK widgets rendered at 800x480 with **simulated printer data**, including the actual
KlipperScreen rail and add-on. They are not live print captures: no print was started, paused or cancelled to
produce them. Active printing, long pause reasons, heat soaking, completion, cancellation and errors are checked
at the native resolution, including at least 48px visible touch targets.

**Printing (simulated data)**

![Printing validation preview](screen-ux/printing-preview.png)

**Paused (simulated data)**

![Paused validation preview](screen-ux/paused-preview.png)

**Native cancellation confirmation (simulated data, Keep printing is the default)**

![Cancellation confirmation validation preview](screen-ux/cancel-preview.png)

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
