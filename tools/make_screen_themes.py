#!/usr/bin/env python3
"""Generate the KlipperScreen themes: one design system, four accent hues. No upstream theme code is copied.

Colour has one job per role, so nothing is loud by accident:
  bg < rail/surface < raised < press   neutral greys that separate regions without borders or shadows
  action                               the primary button: a lighter grey, never white
  accent                               selection, focus, switches; quiet and desaturated
  nozzle / bed / chamber               data, the same in the graph, its legend and the temperature page
  success / warning / error            state, always with words beside it
Saturated colour is left for the things that really are coloured: the filament in the lanes.

Icons come from klipperscreen/icons (Lucide, ISC) plus the printer-specific glyphs below, drawn on the same 24px grid.
"""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / "klipperscreen" / "icons"
NEUTRAL = {
    "bg": "#161618", "rail": "#111113", "surface": "#1F1F22", "raised": "#2A2A2E", "press": "#38383E",
    "line": "#333338", "action": "#484850", "action-press": "#55555E",
}
THEMES = {
    "Digital Spell": {**NEUTRAL, "accent": "#AAB9CF"},
    "Orange Twist": {**NEUTRAL, "accent": "#D8A87E"},
    "Green Fusion": {**NEUTRAL, "accent": "#97C1A5"},
    "Creative Mix": {**NEUTRAL, "accent": "#ADAFDA"},
}
COLORS = {
    "text": "#E8E8EA", "muted": "#A9A9B0", "axis": "#8A8A92", "trough": "#3A3A41", "action-text": "#F4F4F5",
    "success": "#8CC79C", "success-bg": "#1E2D23",
    "warning": "#E2B865", "warning-bg": "#322A1A",
    "error": "#EC8A8E", "error-bg": "#361F21",
    "nozzle": "#E39B76", "bed": "#7CAEDA", "chamber": "#9DC398",
    "series4": "#BFA5D4", "series5": "#D3C07C", "series6": "#80C2C0",
}
SERIES = {
    "extruder": ["nozzle", "series5", "series4", "series6", "error"],
    "bed": ["bed"],
    "sensor": ["chamber", "series4", "series5", "series6", "muted"],
    "fan": ["series6", "series4", "series5", "muted"],
}
RADIUS = "6px"

CSS = """
* { color: @text; font-family: "Geist", "NanumSquare", "DejaVu Sans"; text-shadow: none; box-shadow: none;
    -gtk-icon-shadow: none; outline-width: 0; }
window, junction, list, list row, treeview.view, scrolledwindow, viewport, textview, textview text,
.content, .system-program-grid { background-color: @bg; }
label { color: @text; }

.title_bar { background-color: @bg; border: 0; min-height: 40px; }
.title_bar label { font-weight: 500; color: @muted; }
.action_bar { background-color: @rail; border: 0; }

/* Buttons: one shape, one quiet fill. Touch feedback is :active; :focus is only drawn for keyboard users. */
button, button.color1, button.color2, button.color3, button.color4, button.status, button.file-list {
    background-image: none; background-color: @surface; border: 1px solid transparent; border-radius: RADIUS;
    min-height: 44px; min-width: 44px; margin: 3px; padding: 6px 8px;
    transition: background-color 140ms ease-out, border-color 140ms ease-out;
}
button:hover, button.color1:hover, button.color2:hover, button.color3:hover, button.color4:hover {
    background-color: @raised;
}
button:active, button:checked, button.active, .button_active, .active image {
    background-color: @press; transition-duration: 0ms;
}
button label { font-weight: 500; }
button:disabled, button.color1:disabled, button.color2:disabled, button.color3:disabled, button.color4:disabled {
    background-color: alpha(@surface, 0.5); border-color: transparent; opacity: 1;
}
button:disabled label, button.color1:disabled label, button.color2:disabled label,
button.color3:disabled label, button.color4:disabled label { color: @axis; }

.action_bar button { margin: 2px 6px; padding: 4px 2px; background-color: transparent; }
.action_bar button:hover { background-color: @surface; }
.action_bar button:active { background-color: @press; }
.action_bar button label { color: @muted; }
.action_bar button.simple-mode-toggle { background-color: @surface; }
.action_bar button:disabled { opacity: 0.6; }
.simple-sidebar button.simple-nav { background-color: transparent; }
.simple-sidebar button.simple-nav:checked { background-color: @press; }
.simple-sidebar button.simple-nav:checked label { color: @text; font-weight: 600; }
.simple-sidebar button.simple-nav:active { background-color: @press; }

/* The stock coloured undersides and left edges are removed: position and words carry the meaning. */
button.color1, button.color2, button.color3, button.color4, .dialog-error, .dialog-warning, .dialog-info,
.dialog-primary, .dialog-secondary, .dialog-default { border-width: 1px; border-style: solid; border-color: transparent; }
.graph_label, button.graph_label { border-left-width: 1px; border-left-color: transparent; padding-left: 6px; }
button.update { background-color: @success-bg; border: 1px solid transparent; }
button.update label { color: @success; }
button.invalid { background-color: @error-bg; border: 1px solid transparent; }
button.invalid label { color: @error; }

frame, .frame-item, .updater-item { background-color: @surface; border: 0; border-radius: RADIUS; }
.frame-item { padding: 6px 10px; margin: 2px 0; }
separator { background-color: @line; min-height: 1px; min-width: 1px; margin: 4px 8px; }
list row:selected, treeview.view:selected { background-color: @raised; }
entry, spinbutton, combobox button {
    background-color: @surface; color: @text; border: 1px solid @line; border-radius: RADIUS;
    min-height: 44px; padding: 4px 12px;
}
entry:focus, spinbutton:focus { border-color: @accent; }
entry selection, textview text selection { background-color: @press; color: @text; }
menu, menuitem, popover { background-color: @raised; color: @text; border-color: @line; border-radius: RADIUS; }
menuitem:hover { background-color: @press; }
popover button, .dialog button { min-height: 52px; padding: 6px 16px; }
.dialog { background-color: @bg; border: 0; border-radius: 0; padding: 8px 12px; margin: 0; }
.dialog button { background-color: @raised; margin-top: 8px; }
.dialog button:active { background-color: @press; }
.dialog button.dialog-primary, .dialog button.dialog-info { background-color: @action; }
.dialog button.dialog-primary label, .dialog button.dialog-info label { color: @action-text; }
.dialog button.dialog-error { background-color: @error-bg; }
.dialog button.dialog-error label { color: @error; }
.dialog button.dialog-error.dialog-quiet { background-color: transparent; }
.dialog button:focus { border-color: @accent; }

switch, treeview.view check {
    background-color: @raised; border: 1px solid @line; border-radius: 16px; min-height: 32px; min-width: 60px;
}
switch:checked, treeview.view check:checked { background-color: alpha(@accent, 0.45); border-color: transparent; }
switch slider { background-image: none; background-color: @muted; border-radius: 15px; min-width: 30px; min-height: 30px; }
switch:checked slider { background-color: @text; }
switch image { color: transparent; -gtk-icon-source: none; min-width: 0; }
scale { min-height: 44px; }
trough { background-color: @trough; border: 0; border-radius: 4px; min-height: 8px; }
trough highlight, trough progress { background-color: @accent; border: 0; border-radius: 4px; min-height: 8px; }
scale trough slider { background-image: none; background-color: @text; border: 0; border-radius: 15px;
    min-height: 30px; min-width: 30px; }
scrollbar, scrollbar trough { background-color: transparent; border: 0; }
scrollbar slider, .heater-list scrollbar slider { background-color: @press; border-radius: 3px; min-width: 6px; min-height: 40px; }

.horizontal_togglebuttons { background-color: @surface; border: 0; border-radius: 0; min-height: 44px; }
.horizontal_togglebuttons:first-child { border-radius: RADIUS 0 0 RADIUS; }
.horizontal_togglebuttons:last-child { border-radius: 0 RADIUS RADIUS 0; border: 0; }
.horizontal_togglebuttons_active { background-color: @action-press; }
/* The chosen heater or step decides what a press will do, so it gets a ring all round, not only a lighter fill. */
button.button_active, button.horizontal_togglebuttons_active {
  border-color: @accent; box-shadow: inset 0 0 0 1px @accent;
}
.horizontal_togglebuttons_active label { color: @text; font-weight: 600; }
.keyboard_pad, .numpad_key, .numpad_button { background-color: @raised; border-color: transparent; border-radius: RADIUS; }
.keyboard_pad { min-height: 36px; padding: 2px; margin: 2px; }
.numpad_key, .numpad_button { margin: 2px; }
textview, textview text { font-family: "DejaVu Sans Mono"; }
.printing-progress-text, .printing-info-secondary, .time { font-family: "Geist", "NanumSquare", "DejaVu Sans"; }
.print-info, .printing-status, textview .time { color: @muted; font-style: normal; }
.printing-progress-text { color: @text; font-weight: 600; }
.spoolman_low { color: @warning; }

.message_popup { background-color: @raised; border: 1px solid @line; border-radius: RADIUS; }
.message_popup_echo, .message_popup_echo button { background-color: @success-bg; border-color: transparent; }
.message_popup_echo label { color: @success; }
.message_popup_warning, .message_popup_warning button, .warning { background-color: @warning-bg; border-color: transparent; }
.message_popup_warning label, .warning label { color: @warning; }
.message_popup_error, .message_popup_error button, .error, .message { background-color: @error-bg; border-color: transparent; }
.message_popup_error label, .error label, .message label { color: @error; }
.message button { background-color: @raised; padding: 8px 12px; }
.message button label { color: @text; }

/* Our own pages */
.simple-ui .simple-muted { color: @muted; }
.simple-ui .simple-panel { background-color: @surface; border-radius: RADIUS; }
.simple-ui button.simple-primary { background-color: @action; }
.simple-ui button.simple-primary label { color: @action-text; }
.simple-ui button.simple-primary:active { background-color: @action-press; }
.simple-ui button.simple-primary:disabled { background-color: alpha(@surface, 0.5); }
.simple-ui button.simple-primary:disabled label { color: @axis; }
.simple-ui button.simple-secondary { background-color: @raised; }
.simple-ui button.simple-secondary:active { background-color: @press; }
.simple-ui button.simple-quiet { background-color: transparent; }
.simple-ui button.simple-quiet:active { background-color: @raised; }
.simple-ui button.simple-panel:active { background-color: @raised; }
.simple-ui button.simple-danger label { color: @error; }
.simple-ui button.simple-chosen { background-color: @press; border-color: alpha(@accent, 0.7); }
.simple-ui .simple-alert { background-color: @warning-bg; border-radius: RADIUS; }
.simple-ui .simple-alert label, .simple-ui label.simple-alert { color: @warning; }
.simple-ui label.simple-ok { color: @success; }
.simple-ui label.simple-warn { color: @warning; }
.screensaver, .screensaver button, .screensaver button:hover, .screensaver button:focus, .screensaver button:active {
    background-color: black; border: 0; }
"""

# Last in the file, so no colour or state rule above can hide where the keyboard is.
FOCUS = """button:focus, switch:focus, scale:focus slider { border: 2px solid alpha(@accent, 0.8); }
"""

# Glyphs Lucide lacks, on its 24px grid.
CUSTOM = {
    "nozzle": '<path d="M7 3h10v7H7z"/><path d="M9 10v3h6v-3"/><path d="m9 13 3 4 3-4"/><path d="M12 20v1"/>',
    "hotbed": '<path d="M3 17h18v3H3z"/><path d="M8 13c-1.6-2.2 1.6-3.800 0-6"/><path d="M12 13c-1.6-2.200 1.600-3.800 0-6"/>'
              '<path d="M16 13c-1.600-2.200 1.600-3.800 0-6"/>',
    "printer3d": '<path d="M4 21V3h16v18"/><path d="M4 8h16"/><path d="M10 8v3h4V8"/><path d="m11 11 1 2 1-2"/>'
                 '<path d="M8 21v-4h8v4"/><path d="M2 21h20"/>',
    "spoolside": '<ellipse cx="7" cy="12" rx="3" ry="9"/><path d="M7 3h10c1.700 0 3 4 3 9s-1.300 9-3 9H7"/>'
                 '<path d="M7 11v2"/>',
}
# KlipperScreen icon name -> source glyph. Names not listed (positional bed-level diagrams, the Klipper logo) stay stock.
ICON_MAP = {
    "archived": "archive", "arrow-down": "arrow-down", "arrow-left": "chevron-left", "arrow-right": "chevron-right",
    "arrow-up": "arrow-up", "back": "chevron-left", "backspace": "delete", "battery-0": "battery",
    "battery-100": "battery-full", "battery-25": "battery-low", "battery-50": "battery-medium",
    "battery-75": "battery-medium", "battery-charging": "battery-charging", "battery-unknown": "battery-warning",
    "bed": "hotbed", "bed-level": "frame", "bed-mesh": "grid-3x3", "camera": "camera", "cancel": "circle-x",
    "ccw": "rotate-ccw", "clock": "clock", "complete": "circle-check", "console": "square-terminal",
    "cool-down": "snowflake", "custom-script": "braces", "cw": "rotate-cw", "decrease": "minus", "delete": "trash-2",
    "edit": "pencil", "emergency": "octagon-alert", "extrude": "arrow-down-to-line", "extruder": "nozzle",
    "fan": "fan", "fan-on": "fan", "file": "file-box", "files": "folder-open", "filament": "disc-3",
    "fine-tune": "sliders-horizontal", "folder": "folder", "hashtag": "hash", "heat-up": "thermometer",
    "heater": "heater", "home": "house", "hourglass": "hourglass", "increase": "plus", "info": "info",
    "light": "lightbulb", "load": "arrow-down-to-line", "lock": "lock", "main": "house", "motor-off": "power-off",
    "move": "move", "network": "network", "notifications": "bell", "notifications_active": "bell-dot",
    "notifications_important": "bell-ring", "pause": "pause", "printer": "printer3d", "refresh": "refresh-cw",
    "resume": "play", "retract": "arrow-up-from-line", "sd": "hard-drive", "settings": "settings",
    "shuffle": "shuffle", "shutdown": "power", "spoolman": "spoolside", "stop": "square", "toolchanger": "repeat",
    "warning": "triangle-alert", "wifi_excellent": "wifi", "wifi_good": "wifi-high", "wifi_fair": "wifi-low",
    "wifi_weak": "wifi-zero", "z-closer": "chevrons-down-up", "z-farther": "chevrons-up-down", "z-tilt": "ruler",
    "control": "move-3d", "more": "layout-grid", "print": "play",
    "exclude": "circle-slash-2", "shaper": "activity", "classic": "shuffle", "macros": "braces", "updater": "refresh-cw", "power": "power", "monitor": "monitor",
}
# A second mark in the lower right corner tells apart icons that would otherwise be identical.
LETTERED = {"home-x": ("house", "X"), "home-y": ("house", "Y"), "home-z": ("house", "Z"),
            "flow+": ("droplet", "+"), "flow-": ("droplet", "\u2212"), "speed+": ("gauge", "+"), "speed-": ("gauge", "\u2212"),
            **{f"extruder-{n}": ("nozzle", str(n)) for n in range(12)}}
TINTED = {"file": "muted", "folder": "muted", "warning": "warning", "emergency": "error", "complete": "success"}


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


def contrast(foreground, background):
    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def shapes(source):
    """The inner elements of a glyph."""
    if source in CUSTOM:
        return CUSTOM[source]
    text = (ICONS / f"{source}.svg").read_text(encoding="utf-8")
    return " ".join(line.strip() for line in text[text.index(">", text.index("<svg")) + 1:text.rindex("</svg>")].split("\n")
                    if line.strip())


def svg(source, ink, mark=None):
    label = ""
    body = shapes(source)
    if mark is not None:
        body = f'<g transform="scale(0.82)">{body}</g>'
        label = (f'<text x="24" y="23.5" text-anchor="end" font-size="10" font-weight="bold" font-family="DejaVu Sans" '
                 f'fill="{ink}" stroke="none">{mark}</text>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 24 24">'
            f'<g fill="none" stroke="{ink}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
            f'{body}{label}</g></svg>\n')


def spool_svg(ink):
    """A spool seen from the front; KlipperScreen puts the real filament colour into --filament-color."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 24 24">'
            '<path style="fill:var(--filament-color)" d="M12 3.5a8.500 8.500 0 1 0 .001 0zM12 8.500a3.500 3.500 0 1 1-.001 0z"/>'
            f'<circle cx="12" cy="12" r="9.800" fill="none" stroke="{ink}" stroke-width="1.6"/>'
            f'<circle cx="12" cy="12" r="3.400" fill="none" stroke="{ink}" stroke-width="1.6"/></svg>\n')


def generate(output):
    output = Path(output)
    for name, theme in THEMES.items():
        for background in ("bg", "rail", "surface", "raised"):
            for foreground in ("text", "muted", "nozzle", "bed", "chamber"):
                if contrast(COLORS[foreground], theme[background]) < 4.5:
                    raise ValueError(f"{name}: {foreground} on {background} fails contrast")
        for background in ("action", "action-press"):
            if contrast(COLORS["action-text"], theme[background]) < 4.5:
                raise ValueError(f"{name}: text on {background} fails contrast")
        folder = output / name
        images = folder / "images"
        images.mkdir(parents=True, exist_ok=True)
        colors = {**COLORS, **theme}
        colors.update({"color1": theme["accent"], "color2": theme["accent"], "color3": theme["accent"],
                       "color4": theme["accent"], "text-inv": theme["bg"], "active": theme["press"],
                       "echo": COLORS["success"], "lines": COLORS["axis"], "switch-scale-bg": theme["accent"]})
        definitions = "\n".join(f"@define-color {key} {value};" for key, value in colors.items())
        # KlipperScreen appends a left-border colour per temperature row; the name takes that colour instead.
        legend = []
        for category, names in SERIES.items():
            for index, color in enumerate(names):
                selector = {"extruder": f".graph_label_extruder{index or ''}", "bed": ".graph_label_heater_bed"}.get(
                    category, f".graph_label_{category}_{index + 1}")
                legend.append(f"button{selector} label {{ color: @{color}; }}\nbutton{selector} {{ border-left-color: transparent; }}")
        (folder / "style.css").write_text(
            f"/* {name}: generated by tools/make_screen_themes.py; edit that, not this. */\n{definitions}\n"
            + CSS.replace("RADIUS", RADIUS) + "\n".join(legend) + "\n" + FOCUS, encoding="utf-8", newline="\n")
        options = {"graph_colors": {category: {"colors": [colors[c][1:] for c in names], "state": 0}
                                    for category, names in SERIES.items()}}
        (folder / "style.conf").write_text(json.dumps(options, indent=2) + "\n", encoding="utf-8", newline="\n")
        for icon, source in ICON_MAP.items():
            ink = COLORS[TINTED.get(icon, "text")]
            (images / f"{icon}.svg").write_text(svg(source, ink), encoding="utf-8", newline="\n")
        for icon, (source, mark) in LETTERED.items():
            (images / f"{icon}.svg").write_text(svg(source, COLORS["text"], mark), encoding="utf-8", newline="\n")
        (images / "spool.svg").write_text(spool_svg(COLORS["muted"]), encoding="utf-8", newline="\n")
        # Glyphs of an earlier revision that nothing asks for any more.
        wanted = {f"{icon}.svg" for icon in (*ICON_MAP, *LETTERED, "spool")}
        for old in images.glob("*.svg"):
            if not old.is_symlink() and old.name not in wanted and re.fullmatch(r"(keyboard|\w+-action)\.svg", old.name):
                old.unlink()
    return list(THEMES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=ROOT / "klipperscreen" / "themes")
    args = parser.parse_args()
    print("Generated: " + ", ".join(generate(args.output)))
