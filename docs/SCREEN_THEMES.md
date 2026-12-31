# KlipperScreen themes

One design system in four accent colours, for every KlipperScreen page. Layout and task flow are in
[Everyday touchscreen UI](SCREEN_UX.md).

| Theme | Accent |
|---|---|
| Digital Spell (default) | steel blue |
| Orange Twist | sand |
| Green Fusion | sage |
| Creative Mix | lavender |
| KlipperScreen | alias for the untouched stock Z-bolt theme |

- Neutral greys separate regions; no shadows and no coloured edges. Buttons are flat with a 6 px radius.
- The primary action is a lighter grey, never white. The accent marks selection, focus and switches.
- Saturated colour is kept for data: filament colours, nozzle/bed/chamber traces (also labelled N, B, C) and faults,
  which always carry words.
- Type is [Geist](../klipperscreen/fonts/LICENSE.txt) (OFL). Icons are [Lucide](../klipperscreen/icons/LICENSE.txt)
  (ISC) plus a few printer glyphs drawn on the same grid. Both are in the repo; nothing is fetched at run time.

![Digital Spell](screen-themes/digital-spell-preview.png)
![Orange Twist](screen-themes/orange-twist-preview.png)
![Green Fusion](screen-themes/green-fusion-preview.png)
![Creative Mix](screen-themes/creative-mix-preview.png)

These are renders with simulated printer data.

## Install and select

`tools/install-extras.sh` installs themes, fonts and icon links without restarting anything;
`tools/install-extras.sh --check` verifies them. Restart only KlipperScreen, with the printer idle, then pick a theme
under **More > Appearance**. If a theme ever stops the screen from opening, set `theme: z-bolt` in `[main]` of
`KlipperScreen.conf`, remove any saved `#~# theme` line, and restart KlipperScreen.

## Maintain

`tools/make_screen_themes.py` holds the palette, the CSS and the icon map. It refuses to generate text colours below
4.5:1 contrast. Regenerate and check:

```text
python tools/make_screen_themes.py
python -m unittest discover -s tools -p test_screen_themes.py
```

The installer test in that file runs only on Linux. Render on the printer (`tools/render_screens.sh`) before
deploying palette or widget changes.
