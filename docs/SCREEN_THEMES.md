# KlipperScreen themes

For task-focused layouts, progressive disclosure and a full native advanced mode, see [Everyday touchscreen UI](SCREEN_UX.md).

Four original visual themes cover the native interface: home and print screens, BoxTurtle and calibration panels,
file lists, settings, dialogs, keyboards, sliders and notifications. They share KlipperScreen's controls and behavior;
they are not replacement applications or copied manufacturer interfaces.

- **Orange Twist:** warm orange, graphite surfaces, pronounced lower edges and compact rounded corners.
- **Green Fusion:** soft green, clean dark cards and wider rounded corners.
- **Creative Mix:** cool blue and lilac accents with structured dark panels.
- **Digital Spell:** cyan and violet, near-black surfaces, angular corners and restrained static highlights.
- **KlipperScreen:** an alias for the untouched stock Z-bolt theme. All other installed stock themes also remain available.

These names identify our own designs. No manufacturer logos, product artwork, proprietary icons or signature layouts are included.
The custom icons are original line drawings. Less-common controls use the installed stock KlipperScreen icons.
Real spool colours are not remapped to the theme accent; warnings and errors keep separate text and colours.

## Screenshots

**Digital Spell:** captured from the live printer touchscreen after theme installation, before the Simple-mode UX work.

![Digital Spell on the printer](screen-themes/digital-spell-live.png)

The following are representative GTK previews with sample data, not live native panel captures.
They illustrate the themes' controls and colours, not a replacement panel layout.

**Orange Twist**

![Orange Twist preview](screen-themes/orange-twist-preview.png)

**Green Fusion**

![Green Fusion preview](screen-themes/green-fusion-preview.png)

**Creative Mix**

![Creative Mix preview](screen-themes/creative-mix-preview.png)

## Install and select

Run `tools/install-extras.sh` on the Pi. It installs theme files and icon links without restarting any service or
changing the selected theme. `tools/install-extras.sh --check` verifies them as part of `tools/validate.sh`.
After first installation, restart **only KlipperScreen**, preferably while the printer is idle, to discover the new entries.

In KlipperScreen, open **Settings > Icon Theme** and select any of the five names above. This is a full interface theme,
despite the upstream setting's name. Changes use KlipperScreen's native live-switch callback and persist through its settings.
There is no dependency on an external browser, network font or animation service.

For the preferred retro-futuristic look, select **Digital Spell**. To revert, select **KlipperScreen** or **Z-bolt (default)**.
If a custom theme prevents the UI from opening, set `theme: z-bolt` in `[main]` of `KlipperScreen.conf`,
remove any saved `#~# theme = ...` override, then restart only KlipperScreen.

The custom directories and the stock alias do not modify upstream code or the stock theme. Re-run the installer after
an upstream reinstall to restore them. Recovery archives include the generated themes in the config repository;
`install-extras.sh` reinstalls them during restore.

## Maintain

`tools/make_screen_themes.py` contains the palette, full CSS and original glyph definitions. Regenerate checked-in assets with:

```text
python tools/make_screen_themes.py
python -m unittest discover -s tools -p test_screen_themes.py
```

Normal and muted text, primary accents and warning/error text are checked for at least 4.5:1 contrast on their intended surfaces.
Validate CSS and render SVGs with the printer's GTK 3 runtime before deploying palette or widget changes.
