# The BoxTurtle lanes on KlipperScreen, laid out like the real boxes: top box on top. Not a page itself; bt_load, bt_unload and
# bt_filament are (KlipperScreen keeps one page per file). Installed to ~/KlipperScreen/panels/ by tools/install-extras.sh.
import logging
import os
import pathlib
import re
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, GLib, Gtk, Pango

from ks_includes.screen_panel import ScreenPanel
from ks_includes.svg_gradient import apply_filament_gradient, filament_colors_from_dict

BOXES = (("Top", 8), ("Middle", 4), ("Bottom", 0))      # as they are stacked; the number is the ERCF gate of lane 1
FIELDS = ["gate_status", "gate_spool_id", "gate_material", "gate_filament_name", "gate_vendor", "gate_color", "gate", "filament",
          "spoolman_support"]
NO_COLOR = "555555"


def lane_name(gate):
    return next(f"{box} {gate - first + 1}" for box, first in BOXES if first <= gate < first + 4)


def unused_gates(config):
    """Gates without a feeder: -1 in [bt_follow] lanes."""
    lanes = ((config or {}).get("bt_follow") or {}).get("lanes", "")
    numbers = [s.strip() for s in re.split(r"[,\n]", str(lanes)) if s.strip()]
    return {gate for gate, feeder in enumerate(numbers) if feeder == "-1"}


def spool_title(spool):
    f = spool.get("filament") or {}
    words = [(f.get("vendor") or {}).get("name"), f.get("name")]
    return " ".join(w for w in words if w) or f"Spool {spool['id']}"


def grams(spool):
    left = (spool or {}).get("remaining_weight")
    return "" if left is None else f"{max(0, left):.0f} g"


class LanePanel(ScreenPanel):
    needs_idle = True       # its buttons move filament

    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title, **kwargs)
        self.timer = None
        self.waiting = False
        self.asked_at = 0.
        self.mmu = {}
        self.spools = None      # {id: spool} from Spoolman, None = not known
        self.icons = {}
        self.svg = None
        self.off = unused_gates(getattr(self._printer, "config", None))
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, hexpand=True, vexpand=True)
        self.note = Gtk.Label(wrap=True, no_show_all=True)
        self.grid = Gtk.Grid(row_homogeneous=True, column_homogeneous=True, column_spacing=5, row_spacing=5, vexpand=True)
        self.lanes = {}
        for row, (_box, first) in enumerate(BOXES):
            for column in range(4):
                self.grid.attach(self.make_lane(first + column), column, row, 1, 1)
        self.box.add(self.note)
        self.box.add(self.grid)
        self.content.add(self.box)

    def make_lane(self, gate):
        image, name = Gtk.Image(), Gtk.Label(xalign=0.)
        about = Gtk.Label(xalign=0., wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=3, ellipsize=Pango.EllipsizeMode.END)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        words.add(name)
        words.add(about)
        inside = Gtk.Box(spacing=6)
        inside.add(image)
        inside.add(words)
        button = Gtk.Button(hexpand=True, vexpand=True)
        button.add(inside)
        button.get_style_context().add_class(f"color{gate // 4 + 1}")
        button.connect("clicked", lambda b: gate in self.off or self.pressed(b, gate))
        self.lanes[gate] = {"button": button, "image": image, "name": name, "about": about, "shown": None}
        return button

    # ---- reading the printer ---------------------------------------------------------
    def activate(self):
        self.poll()
        self.read_spools()
        if self.timer is None:
            self.timer = GLib.timeout_add(1000, self.poll)

    def deactivate(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def poll(self):
        # a lost reply must not stop the page for good
        if not self.waiting or time.monotonic() - self.asked_at > 5.:
            self.waiting = bool(self._screen._ws.send_method("printer.objects.query", {"objects": {"mmu": FIELDS}}, self.received))
            self.asked_at = time.monotonic()
        return True

    def received(self, result, *args):
        self.waiting = False
        status = result.get("result", {}).get("status") if isinstance(result, dict) else None
        if status is not None:
            self.mmu = status.get("mmu") or {}
            self.refresh()

    def read_spools(self):
        if self._printer.spoolman:
            self._screen.spoolman_api.load_all_spools(callback=self.got_spools)

    def got_spools(self, spools):
        self.spools = None if spools is None else {s["id"]: s for s in spools}
        self.refresh()

    def printing(self):
        return self._printer.get_stat("print_stats", "state") in ("printing", "paused")

    # ---- drawing -----------------------------------------------------------------------
    def icon(self, colors, size):
        key = (tuple(colors), size)
        if key not in self.icons:
            if self.svg is None:
                styles = pathlib.Path(self._gtk.themedir).parent.parent
                own = os.path.join(self._gtk.themedir, "spool.svg")
                self.svg = pathlib.Path(own if os.path.isfile(own) else styles / "spool.svg").read_text()
            try:
                loader = GdkPixbuf.PixbufLoader()
                loader.connect("size-prepared", lambda l, w, h: l.set_size(int(w * size / h), int(size)))
                loader.write(apply_filament_gradient(self.svg, list(colors)).encode())
                loader.close()
                self.icons[key] = loader.get_pixbuf()
            except GLib.Error:
                logging.exception("bt_lanes: cannot draw a spool in %s", colors)
                self.icons[key] = None
        return self.icons[key]

    def lane(self, gate):
        """What is known about a lane: colours, a line of text, and whether it holds a Spoolman spool."""
        def at(field, default):
            values = self.mmu.get(field) or []
            return values[gate] if gate < len(values) else default
        sid = at("gate_spool_id", -1)
        spool = (self.spools or {}).get(sid) if sid > 0 else None
        color = str(at("gate_color", "")).strip("#")[:6]
        colors = [color] if re.fullmatch(r"[0-9a-fA-F]{6}", color) else [NO_COLOR]
        words = " ".join(w for w in (at("gate_material", ""), at("gate_filament_name", "")) if w)
        if spool:
            f = spool.get("filament") or {}
            if f.get("color_hex") or f.get("multi_color_hexes"):
                colors = [c[:6] for c in filament_colors_from_dict(f)]
            words = " ".join(w for w in (f.get("material"), f.get("name")) if w) or words
        text = [words] if words else []
        if sid > 0 and self.spools is not None and not spool:
            # Happy Hare cannot read any lane from Spoolman while one names a spool that is gone
            text = [f"spool {sid} is no longer in Spoolman"]
        if at("gate_status", -1) == 0:
            text.append("empty")
        elif spool and grams(spool):
            text.append(grams(spool))
        return {"id": sid, "colors": colors, "text": "\n".join(text), "words": words, "empty": at("gate_status", -1) == 0}

    def message(self):
        """A line above the lanes, and whether the buttons work."""
        if not self.mmu:
            return "Reading the printer...", False
        if self.needs_idle and self.printing():
            return "Not while a print is active", False
        return "", True

    def refresh(self):
        note, usable = self.message()
        self.note.set_label(note)
        self.note.set_visible(bool(note))
        size = int(self._gtk.font_size * 3)
        for gate, w in self.lanes.items():
            off = gate in self.off
            lane = self.lane(gate)
            now = (off, lane["text"], tuple(lane["colors"]))
            if now != w["shown"]:
                w["shown"] = now
                w["name"].set_markup(f"<b>{lane_name(gate)}</b>")
                w["about"].set_markup(f"<small>{GLib.markup_escape_text('not in use' if off else lane['text'])}</small>")
                w["image"].set_from_pixbuf(self.icon([NO_COLOR] if off else lane["colors"], size))
            w["button"].set_sensitive(usable and not off)

    def run(self, script, confirm=None):
        params = {"script": script}
        if confirm:
            self._screen._confirm_send_action(None, confirm, "printer.gcode.script", params)
        else:
            self._screen._send_action(None, "printer.gcode.script", params)

    def pressed(self, button, gate):
        raise NotImplementedError
