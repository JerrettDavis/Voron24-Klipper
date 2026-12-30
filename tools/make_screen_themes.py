#!/usr/bin/env python3
"""Generate original, self-contained KlipperScreen themes. No upstream theme code is copied."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEMES = {
    "Orange Twist": {
        "bg": "#121416", "surface": "#222529", "active": "#303338", "border": "#3C4046",
        "primary": "#F2B77C", "secondary": "#ECD4BC", "radius": "14px", "edge": "1px",
        "shadow": "0 1px 2px rgba(0, 0, 0, 0.12)", "stroke": "2.2",
    },
    "Green Fusion": {
        "bg": "#111614", "surface": "#212825", "active": "#303A34", "border": "#3D4942",
        "primary": "#A6D8B7", "secondary": "#CADDD1", "radius": "14px", "edge": "1px",
        "shadow": "0 1px 2px rgba(0, 0, 0, 0.12)", "stroke": "2.2",
    },
    "Creative Mix": {
        "bg": "#12161C", "surface": "#222933", "active": "#303A47", "border": "#414B59",
        "primary": "#A9C7EA", "secondary": "#D0CBE6", "radius": "14px", "edge": "1px",
        "shadow": "0 1px 2px rgba(0, 0, 0, 0.12)", "stroke": "2.2",
    },
    "Digital Spell": {
        "bg": "#101216", "surface": "#1E2229", "active": "#2C323D", "border": "#3B424E",
        "primary": "#DCE6F5", "secondary": "#B7CBEC", "radius": "14px", "edge": "1px",
        "shadow": "0 1px 2px rgba(0, 0, 0, 0.12)", "stroke": "2.2",
    },
}
COLORS = {
    "text": "#F3F7FC", "muted": "#B6C3D2", "success": "#A3E6BF", "success-bg": "#1B3D31",
    "warning": "#FFD17A", "warning-bg": "#50341B", "error": "#FFB5BE", "error-bg": "#4A1E2A",
}

CSS = """
* { color: @text; font-family: "NanumSquare", "DejaVu Sans"; text-shadow: none; }
window, junction, list, list row, treeview.view, scrolledwindow, viewport,
textview, textview text, .content, .system-program-grid { background-color: @bg; }
label { color: @text; }
.title_bar { background-color: @bg; border-bottom: 1px solid alpha(@border, 0.35); }
.title_bar label { font-weight: 400; }
.action_bar { background-color: @bg; border-right: 0; }
button, button.color1, button.color2, button.color3, button.color4 {
    background-image: none;
    background-color: @surface;
    border: 1px solid transparent;
    border-radius: RADIUS;
    min-height: 44px;
    min-width: 44px;
    margin: 4px;
    padding: 6px 8px;
    box-shadow: SHADOW;
}
button:hover, button:focus, button.color1:focus, button.color2:focus,
button.color3:focus, button.color4:focus { border-color: @primary; background-color: @active; }
button:active, button:checked, button.active, .button_active,
.horizontal_togglebuttons_active { background-color: @active; border-color: @primary; }
button:disabled, button.color1:disabled, button.color2:disabled,
button.color3:disabled, button.color4:disabled {
    background-color: @bg; border: 1px solid transparent; opacity: 0.65; box-shadow: none;
}
button:disabled label, button.color1:disabled label, button.color2:disabled label,
button.color3:disabled label, button.color4:disabled label { color: @muted; }
button.status, button.file-list, .printing-info button { background-color: @surface; }
.action_bar button { padding: 4px; background-color: transparent; box-shadow: none; }
.action_bar button:hover, .action_bar button:focus { background-color: @surface; border-color: transparent; }
.action_bar button:active { background-color: @active; }
.action_bar button.simple-mode-toggle { background-color: @surface; }
.action_bar button.simple-mode-toggle:active { background-color: @active; }
.simple-sidebar button.simple-nav { background-color: transparent; border-color: transparent; }
.simple-sidebar button.simple-nav:checked {
    background-color: @surface; border-color: transparent; border-left-color: @primary;
}
.simple-sidebar button.simple-nav:hover { background-color: alpha(@surface, 0.4); }
.simple-sidebar button.simple-nav:focus { background-color: @active; border-right-color: @muted; }
.simple-sidebar button.simple-nav:checked:hover, .simple-sidebar button.simple-nav:checked:focus {
    background-color: @surface;
}
button.update { background-color: @success-bg; border-color: @success; }
button.update label { color: @success; }
button.invalid { background-color: @error-bg; border-color: @error; }
button.invalid label { color: @error; }
.active image { background-color: transparent; }
frame, .frame-item, .updater-item {
    background-color: @surface; border-bottom: 1px solid @border; border-radius: RADIUS;
}
.frame-item { padding: 4px 6px; }
list row:selected, treeview.view:selected { background-color: @active; }
entry, spinbutton, combobox button {
    background-color: @surface; color: @text; border: 1px solid @border;
    border-radius: RADIUS; min-height: 44px; padding: 4px 8px;
}
entry:focus, spinbutton:focus, combobox button:focus { border-color: @primary; }
entry selection, textview text selection { background-color: @primary; color: @bg; }
menu, menuitem, popover {
    background-color: @surface; color: @text; border-color: @border; border-radius: RADIUS;
}
menuitem:hover { background-color: @active; }
popover button, .dialog button { min-height: 44px; padding: 6px 12px; }
.dialog {
    background-color: @surface; border: 1px solid @border;
    border-radius: RADIUS; padding: 8px 12px; margin: 8px;
}
switch, treeview.view check {
    background-color: @surface; border: 1px solid @border; border-radius: RADIUS; min-height: 36px;
}
switch:checked, treeview.view check:checked { background-color: @primary; border-color: @primary; color: @bg; }
switch slider { background-image: none; background-color: @muted; border-radius: RADIUS; }
switch:checked slider { background-color: @bg; }
scale { min-height: 44px; }
trough { background-color: @surface; border: 1px solid @border; border-radius: RADIUS; min-height: 12px; }
trough highlight, trough progress {
    background-color: @primary; border: 0; border-radius: RADIUS; min-height: 12px;
}
scale trough slider { background-image: none; background-color: @primary; border: 2px solid @bg; min-height: 28px; min-width: 28px; }
scrollbar, scrollbar trough { background-color: @bg; border: 0; }
scrollbar slider { background-color: @border; border-radius: RADIUS; min-width: 16px; }
separator { background-color: @border; }
.horizontal_togglebuttons { border-color: @border; border-radius: RADIUS; min-height: 44px; }
.horizontal_togglebuttons_active label { color: @primary; }
.keyboard_pad, .numpad_key, .numpad_button { background-color: @surface; border-color: @border; }
.keyboard_pad { min-height: 36px; padding: 2px; margin: 2px; }
textview, textview text {
    font-family: "DejaVu Sans Mono";
}
.printing-progress-text, .printing-info-secondary, .time { font-family: "NanumSquare", "DejaVu Sans"; }
.print-info, .printing-status, textview .time { color: @muted; }
.printing-status { font-style: normal; }
.printing-progress-text { color: @primary; font-weight: 600; }
.printing-status-label { color: @text; }
.spoolman_low { color: @warning; }
.message_popup {
    background-color: @surface; border: 2px solid @primary; border-radius: RADIUS;
}
.message_popup_echo, .message_popup_echo button { background-color: @success-bg; border-color: @success; }
.message_popup_echo label { color: @success; }
.message_popup_warning, .message_popup_warning button, .warning {
    background-color: @warning-bg; border-color: @warning;
}
.message_popup_warning label, .warning label { color: @warning; }
.message_popup_error, .message_popup_error button, .error, .message {
    background-color: @error-bg; border-color: @error;
}
.message_popup_error label, .error label, .message label { color: @error; }
.message button { background-color: @surface; border-color: @error; padding: 8px 12px; }
.message button label { color: @text; }
.simple-ui .simple-muted { color: @muted; }
.simple-ui button.simple-primary { background-color: @primary; border-color: transparent; }
.simple-ui button.simple-primary label { color: @bg; }
.simple-ui button.simple-primary .simple-muted { color: @bg; }
.simple-ui .simple-progress-number { color: @text; }
.simple-ui .simple-alert { background-color: @warning-bg; color: @warning; border-radius: RADIUS; }
.simple-ui button.simple-card { background-color: @surface; }
.simple-ui button.simple-secondary { background-color: @surface; box-shadow: none; }
.simple-ui button.simple-secondary:hover, .simple-ui button.simple-secondary:focus,
.simple-ui button.simple-secondary:active { background-color: @active; border-color: @primary; }
.simple-ui button.simple-primary:active { background-color: @primary; opacity: 0.9; }
.simple-ui button.simple-danger label { color: @error; }
.dialog button.dialog-info { border-color: @primary; }
.simple-ui .simple-ok { background-color: @success-bg; border-radius: RADIUS; }
.simple-ui .simple-ok label { color: @success; }
.simple-ui .simple-warning { background-color: @warning-bg; border-radius: RADIUS; }
.simple-ui .simple-warning label { color: @warning; }
.screensaver, .screensaver button, .screensaver button:hover,
.screensaver button:focus, .screensaver button:active { background-color: black; border: 0; box-shadow: none; }
"""

GLYPHS = {
    "home": '<path d="M10 29 32 10 54 29M17 25v29h30V25M27 54V36h10v18"/>',
    "back": '<path d="m29 14-18 18 18 18M12 32h42"/>',
    "printer": '<path d="M14 54V10h36v44M14 20h36M32 20v12M27 32h10v8H27ZM32 40v5M20 50h24"/>',
    "extruder": '<path d="M18 9h28v24H18ZM23 33v8h18v-8M26 41l6 12 6-12M24 16h16M24 24h16"/>',
    "bed": '<path d="m10 36 22-10 22 10-22 11ZM10 43l22 10 22-10M22 10c-6 6 6 6 0 12M32 6c-6 6 6 6 0 12M42 10c-6 6 6 6 0 12"/>',
    "bed-mesh": '<path d="m8 32 24-18 24 18-24 18ZM16 26l24 18M24 20l24 18M16 38l24-18M24 44l24-18"/>',
    "bed-level": '<path d="M10 13v38h44V13M19 23h26M19 41h26M32 17v30M26 29l6 6 6-6"/>',
    "spool": '<circle cx="32" cy="32" r="23"/><circle cx="32" cy="32" r="7"/><path d="M32 9v16M32 39v16M9 32h16M39 32h16"/>',
    "load": '<path d="M18 11h28v16H18M32 30v24m-9-9 9 9 9-9M23 18h18"/>',
    "retract": '<path d="M18 37h28v16H18M32 34V10m-9 9 9-9 9 9M23 46h18"/>',
    "move": '<path d="M32 8v48M8 32h48M25 15l7-7 7 7M25 49l7 7 7-7M15 25l-7 7 7 7M49 25l7 7-7 7"/>',
    "settings": '<path d="M10 16h44M10 32h44M10 48h44"/><circle cx="23" cy="16" r="5"/><circle cx="42" cy="32" r="5"/><circle cx="28" cy="48" r="5"/>',
    "fan": '<circle cx="32" cy="32" r="5"/><path d="M29 27C12 17 20 5 30 11c7 4 6 11 4 16M37 32c17-10 23 4 13 10-7 4-12 0-15-6M29 37c0 20-15 18-15 6 0-8 6-11 12-11"/>',
    "camera": '<rect x="8" y="18" width="48" height="34" rx="6"/><path d="m19 18 5-8h16l5 8"/><circle cx="32" cy="35" r="10"/><path d="M46 25h3"/>',
    "pause": '<rect x="17" y="12" width="10" height="40" rx="2"/><rect x="37" y="12" width="10" height="40" rx="2"/>',
    "resume": '<path d="m20 12 32 20-32 20Z"/>',
    "cancel": '<rect x="10" y="10" width="44" height="44" rx="5"/><path d="m22 22 20 20M42 22 22 42"/>',
    "warning": '<path d="m32 8 25 46H7ZM32 23v14M32 45v1"/>',
    "info": '<circle cx="32" cy="32" r="23"/><path d="M32 28v17M32 18v1"/>',
    "complete": '<circle cx="32" cy="32" r="23"/><path d="m18 32 9 9 20-20"/>',
    "refresh": '<path d="M51 26a20 20 0 1 0-2 18M51 12v14H37"/>',
    "shutdown": '<path d="M32 7v25M19 16a22 22 0 1 0 26 0"/>',
    "folder": '<path d="M8 17h18l6 7h24v29H8Z"/>',
    "console": '<rect x="8" y="12" width="48" height="40" rx="5"/><path d="m18 24 8 8-8 8M34 42h12"/>',
    "keyboard": '<rect x="6" y="15" width="52" height="34" rx="4"/><path d="M14 25h3m7 0h3m7 0h3m7 0h3M14 33h3m7 0h3m7 0h3m7 0h3M20 41h24"/>',
}
ALIASES = {
    "spoolman": "spool", "extrude": "load", "fine-tune": "settings", "fan-on": "fan",
    "print": "resume", "backspace": "back", "arrow-left": "back", "main": "home",
}


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


def contrast(foreground, background):
    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def svg(glyph, theme, number=None):
    ink = theme.get("icon", COLORS["text"])
    number_label = ""
    if number is not None:
        number_label = f'<text x="51" y="58" font-size="16" font-family="DejaVu Sans" fill="{ink}" stroke="none">{number}</text>'
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
        f'<g fill="none" stroke="{ink}" stroke-width="{theme["stroke"]}" '
        f'stroke-linecap="round" stroke-linejoin="round">{glyph}{number_label}</g></svg>\n'
    )


def generate(output):
    output = Path(output)
    for name, theme in THEMES.items():
        for background in ("bg", "surface", "active"):
            for foreground in ("text", "muted"):
                if contrast(COLORS[foreground], theme[background]) < 4.5:
                    raise ValueError(f"{name}: {foreground} on {background} fails contrast")
        if contrast(theme["bg"], theme["primary"]) < 4.5:
            raise ValueError(f"{name}: primary action text fails contrast")
        folder = output / name
        images = folder / "images"
        images.mkdir(parents=True, exist_ok=True)
        colors = {**COLORS, **{key: value for key, value in theme.items() if value.startswith("#")}}
        colors.update({
            "color1": theme["primary"], "color2": theme["secondary"], "color3": COLORS["success"],
            "color4": COLORS["warning"], "text-inv": theme["bg"], "echo": COLORS["success"],
            "lines": theme["border"], "switch-scale-bg": theme["primary"],
        })
        definitions = "\n".join(f"@define-color {key} {value};" for key, value in colors.items())
        body = CSS.replace("RADIUS", theme["radius"]).replace("EDGE", theme["edge"]).replace("SHADOW", theme["shadow"])
        (folder / "style.css").write_text(
            f"/* {name}: original Voron24 theme; generated by tools/make_screen_themes.py. */\n"
            + definitions + "\n" + body, encoding="utf-8", newline="\n",
        )
        graph = [theme["primary"], theme["secondary"], COLORS["success"], COLORS["warning"], COLORS["error"]]
        options = {"graph_colors": {
            "extruder": {"colors": [c[1:] for c in graph], "state": 0},
            "bed": {"colors": [theme["primary"][1:]], "state": 0},
            "fan": {"colors": [COLORS["success"][1:], theme["secondary"][1:]], "state": 0},
            "sensor": {"colors": [c[1:] for c in graph[1:]], "state": 0},
        }}
        (folder / "style.conf").write_text(json.dumps(options, indent=2) + "\n", encoding="utf-8", newline="\n")
        for icon, glyph in GLYPHS.items():
            semantic = {"warning": "warning", "cancel": "error", "shutdown": "error", "complete": "success"}
            icon_theme = {**theme, "icon": COLORS[semantic[icon]]} if icon in semantic else theme
            (images / f"{icon}.svg").write_text(svg(glyph, icon_theme), encoding="utf-8", newline="\n")
        for icon in ("printer", "spool"):
            (images / f"{icon}-action.svg").write_text(
                svg(GLYPHS[icon], {**theme, "icon": theme["bg"]}), encoding="utf-8", newline="\n")
        for icon, original in ALIASES.items():
            (images / f"{icon}.svg").write_text(svg(GLYPHS[original], theme), encoding="utf-8", newline="\n")
        for number in range(12):
            (images / f"extruder-{number}.svg").write_text(svg(GLYPHS["extruder"], theme, number), encoding="utf-8", newline="\n")
    return list(THEMES)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=ROOT / "klipperscreen" / "themes")
    args = parser.parse_args()
    print("Generated: " + ", ".join(generate(args.output)))
