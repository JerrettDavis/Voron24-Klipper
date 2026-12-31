# KlipperScreen > BoxTurtle > Filament: which Spoolman spool is in which lane. Tap a lane, tap a spool.
import json
from collections import Counter

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from ks_includes.svg_gradient import filament_colors_from_dict
from panels.bt_lanes import NO_COLOR, LanePanel, grams, lane_name, spool_title


def material(spool):
    return (spool.get("filament") or {}).get("material") or ""


def unreadable(spool):
    """Happy Hare sends names inside a quoted G-code parameter; a quotation mark in one makes Klipper refuse all lanes."""
    return any(c in f"{spool_title(spool)}{material(spool)}" for c in "'\"\\")


class Panel(LanePanel):
    needs_idle = False      # only bookkeeping, also fine during a print

    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title or "Filament", **kwargs)
        self.choosing = None        # gate whose spool is being chosen
        self.one_lane = False       # opened for one lane by another page, to which it then returns
        self.only = None            # material shown in the list
        self.failed = False
        self.asked_spools = False
        self.page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, hexpand=True, vexpand=True)

    def activate(self):
        self.show_page(None)
        super().activate()

    def message(self):
        if self.mmu and self.mmu.get("spoolman_support") == "off":
            return "Spoolman is switched off in mmu/base/mmu.cfg (spoolman_support)", False
        if not self._printer.spoolman:
            return "Spoolman is not connected. Check the address in moonraker.conf and that the server is running", False
        note, usable = super().message()
        if not note and self.failed:
            note = "Spoolman does not answer"
        return note or "Tap a lane to choose its spool", usable

    def process_update(self, action, data):
        if action == "notify_spoolman_status_changed":
            self._printer.spoolman = bool(data.get("spoolman_connected"))
            self.read_spools()
            self.refresh()

    def read_spools(self):
        self.asked_spools = bool(self._printer.spoolman)
        super().read_spools()

    def got_spools(self, spools):
        self.asked_spools = False
        self.failed = spools is None
        super().got_spools(spools)
        if self.choosing is not None:
            self.draw_spools()

    def pressed(self, button, gate):
        self.show_page(gate)
        self.read_spools()          # the weights change, and new spools may have been added

    def deactivate(self):
        if self.one_lane:
            self.title = "Filament"     # or the lane's name would head the page for all lanes next time
        self.one_lane = False
        super().deactivate()

    def back(self):
        if self.choosing is None or self.one_lane:
            return False
        self.show_page(None)
        return True

    def show_page(self, gate):
        self.choosing, self.only = gate, None
        for child in self.content.get_children():
            self.content.remove(child)
        self.content.add(self.box if gate is None else self.page)
        if gate is not None:
            self.draw_spools()
        self.content.show_all()

    # ---- the list of spools --------------------------------------------------------------
    def button(self, label, style, callback, icon=None):
        b = self._gtk.Button(icon, label, style, self._gtk.bsidescale, Gtk.PositionType.LEFT, 1)
        b.set_vexpand(False)
        b.set_size_request(-1, int(self._gtk.font_size * 3))
        b.connect("clicked", callback)
        return b

    def where(self, spool):
        """Lane or printer that has this spool now."""
        ids = self.mmu.get("gate_spool_id") or []
        if spool["id"] in ids:
            return f"in {lane_name(ids.index(spool['id']))}"
        extra = spool.get("extra") or {}
        if (extra.get("active_tray") or '""') != '""':
            return "in a Bambu tray"        # noted by SpoolmanSync
        try:
            printer, gate = json.loads(extra.get("printer_name") or '""'), int(extra.get("mmu_gate_map") or -1)
        except (TypeError, ValueError):
            return ""
        return f"in {printer}" if printer and gate >= 0 else ""

    def draw_spools(self):
        for child in self.page.get_children():
            self.page.remove(child)
        lane = self.lane(self.choosing)
        head = Gtk.Box(spacing=5)
        now = lane["words"] or (f"spool {lane['id']}" if lane["id"] > 0 else "no spool chosen")
        title = Gtk.Label(xalign=0., hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        title.set_markup(f"<big><b>{lane_name(self.choosing)}</b></big>  {GLib.markup_escape_text(now)}")
        head.add(title)
        actions = [("Refresh", "color1", lambda b: (self.read_spools(), self.draw_spools()))]
        if lane["id"] > 0 or lane["words"]:
            actions.append(("No spool", "color2", lambda b: self.choose(0)))
        for label, style, callback in actions:
            b = self.button(label, style, callback)
            b.set_hexpand(False)
            b.set_size_request(int(self._gtk.content_width * .18), int(self._gtk.font_size * 3))
            head.add(b)
        self.page.add(head)

        spools = list((self.spools or {}).values())
        if not spools:
            text = ("Reading Spoolman..." if self.asked_spools else "Spoolman does not answer. Tap Refresh to try again."
                    if self.spools is None else "There are no spools in Spoolman yet. Add them on its web page.")
            self.page.add(Gtk.Label(label=text, wrap=True, vexpand=True))
            self.page.show_all()
            return
        kinds = [k for k, _n in Counter(material(s) for s in spools if material(s)).most_common(5)]
        if len(kinds) > 1:
            bar = Gtk.Box(spacing=5, homogeneous=True)
            for kind in [None] + kinds:
                bar.add(self.button(kind or "All", "color3" if kind == self.only else "color4",
                                    lambda b, k=kind: self.filter(k)))
            self.page.add(bar)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        # last used first, then the newest
        for spool in sorted(spools, key=lambda s: (s.get("last_used") or "", s["id"]), reverse=True):
            if self.only in (None, material(spool)):
                rows.add(self.spool_row(spool, spool["id"] == lane["id"]))
        scroll = self._gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)
        scroll.add(rows)
        self.page.add(scroll)
        self.page.show_all()

    def spool_row(self, spool, current):
        f = spool.get("filament") or {}
        colors = [c[:6] for c in filament_colors_from_dict(f)] if f.get("color_hex") or f.get("multi_color_hexes") else [NO_COLOR]
        details = [d for d in (material(spool), grams(spool) and f"{grams(spool)} left", self.where(spool)) if d]
        words = Gtk.Label(xalign=0., hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        words.set_markup(f"<b>{GLib.markup_escape_text(spool_title(spool))}</b>\n"
                         f"<small>{GLib.markup_escape_text('  ·  '.join(details))}</small>")
        inside = Gtk.Box(spacing=10)
        inside.add(Gtk.Image.new_from_pixbuf(self.icon(colors, int(self._gtk.font_size * 2.4))))
        inside.add(words)
        inside.add(Gtk.Label(label=f"#{spool['id']}"))
        b = Gtk.Button(hexpand=True)
        b.add(inside)
        b.get_style_context().add_class("color3" if current else "color4")
        b.connect("clicked", lambda w: self.choose(spool["id"]))
        return b

    def filter(self, kind):
        self.only = kind
        self.draw_spools()

    def choose(self, spool_id):
        spool = (self.spools or {}).get(spool_id)
        if spool and unreadable(spool):
            self._screen.show_popup_message(
                "The name of this spool has a quotation mark or apostrophe, which the MMU cannot read. Rename it in Spoolman.")
            return
        self.run(f"SPOOL_SET GATE={self.choosing} SPOOLID={spool_id}")
        self.show_page(None)
        if self.one_lane:
            self._screen._menu_go_back()
