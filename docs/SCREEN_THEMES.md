# KlipperScreen themes

For task-focused layouts, progressive disclosure and a full native advanced mode, see [Everyday touchscreen UI](SCREEN_UX.md).

Four original visual themes cover the native interface: home and print screens, BoxTurtle and calibration panels,
file lists, settings, dialogs, keyboards, sliders and notifications. They share KlipperScreen's controls and behavior;
they are not replacement applications or copied manufacturer interfaces.

- **Orange Twist:** soft apricot actions on warm graphite.
- **Green Fusion:** sage-green actions on quiet dark surfaces.
- **Creative Mix:** soft blue and lilac accents on slate.
- **Digital Spell:** paper-white actions, graphite surfaces and restrained cool accents.
- **KlipperScreen:** an alias for the untouched stock Z-bolt theme. All other installed stock themes also remain available.

These names identify our own designs. No manufacturer logos, product artwork, proprietary icons or signature layouts are included.
The custom icons are original line drawings. Less-common controls use the installed stock KlipperScreen icons.
Real spool colours are not remapped to the theme accent; warnings and errors keep separate text and colours.

## Screenshots

These images archive the earlier visual revision. The current themes replace its neon framing and coloured
lower edges with quiet surfaces, consistent rounded geometry and a solid primary action. See the
[current deployed touchscreen captures](SCREEN_UX.md#actual-touchscreen-captures) for the modern revision.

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

The preferred modern appearance is **Digital Spell**. To revert, select **KlipperScreen** or **Z-bolt (default)**.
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
