from gi.repository import Gtk, Pango

from panels.bt_lanes import BOXES, lane_name, unused_gates
from panels.simple_core import SimplePanel
from panels.simple_state import can_prepare
from panels.simple_widgets import SpoolDot, lanes


def colour_words(name, material):
    """What tells one lane from the next: the spool's name without the maker's line and the material shown above it."""
    words = [word for word in name.split()
             if "\u2122" not in word and word.lower() not in {"polylite", "polyterra", "polymaker", material.lower()}]
    return " ".join(words) or name


class Panel(SimplePanel):
    """The twelve lanes laid out as the boxes are stacked. A tap on one opens what can be done with that lane."""

    def __init__(self, screen, title):
        super().__init__(screen, title or "Filament")
        self.off = unused_gates(getattr(self._printer, "config", None))
        self.gate = None        # lane whose sheet is open
        self.overview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        grid = Gtk.Grid(row_homogeneous=True, vexpand=True)
        self.lanes = {}
        for row, (box, first) in enumerate(BOXES):
            name = self.label(box, "simple-muted")
            name.set_hexpand(False)
            name.set_width_chars(7)
            grid.attach(name, 0, row, 1, 1)
            for column in range(4):
                grid.attach(self.make_lane(first + column), column + 1, row, 1, 1)
        self.overview.pack_start(grid, True, True, 0)
        self.note = self.label("", "simple-muted")
        self.overview.pack_start(self.note, False, False, 0)
        self.library = self.button("Spool library", "", lambda button: self.open_panel("spoolman", "Spool library"),
                                   icon="spoolman", icon_size=24)
        self.library.set_size_request(-1, 52)
        self.overview.pack_start(self.library, False, False, 0)
        self.body.pack_start(self.overview, True, True, 0)
        self.sheet = self.make_sheet()
        self.body.pack_start(self.sheet, True, True, 0)

    def make_lane(self, gate):
        button = Gtk.Button(hexpand=True, vexpand=True)
        button.set_can_focus(self._config.get_main_config().getboolean("keyboard_navigation", fallback=False))
        button.get_style_context().add_class("simple-panel")
        dot = SpoolDot(32)
        material = self.label("", "simple-button-title")
        name = self.label("", "simple-muted")
        name.get_style_context().add_class("simple-small")
        # The colour's name in words, over two lines: the dot alone does not tell a red from a green for everyone.
        name.set_line_wrap(True)
        name.set_line_wrap_mode(Pango.WrapMode.WORD)
        name.set_lines(2)
        for label in (material, name):
            label.set_max_width_chars(7)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        words.pack_start(material, False, False, 0)
        words.pack_start(name, False, False, 0)
        inside = Gtk.Box(spacing=8)
        inside.pack_start(dot, False, False, 0)
        inside.pack_start(words, True, True, 0)
        button.add(inside)
        button.connect("clicked", lambda widget: self.open_lane(gate))
        self.lanes[gate] = (button, dot, material, name)
        return button

    def make_sheet(self):
        sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sheet.set_no_show_all(True)
        head = Gtk.Box(spacing=16)
        self.sheet_dot = SpoolDot(56)
        head.pack_start(self.sheet_dot, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.sheet_title = self.label("", "simple-state")
        self.sheet_filament = self.label("", "simple-muted")
        words.pack_start(self.sheet_title, False, False, 0)
        words.pack_start(self.sheet_filament, False, False, 0)
        head.pack_start(words, True, True, 0)
        sheet.pack_start(head, False, False, 8)
        self.assign = self.button("Change spool", "Say which Spoolman spool is in this lane", self.choose_spool,
                                  "simple-primary", icon="spoolman")
        self.load = self.button("Preload", "Feed the lane up to the selector and park it",
                                lambda widget: self.run("BT_LOAD"), icon="load")
        self.unload = self.button("Eject", "Rewind onto the spool so it can be taken out",
                                  lambda widget: self.run("BT_UNLOAD", "Rewind {} onto its spool?"), icon="retract")
        for button in (self.assign, self.load, self.unload):
            button.set_size_request(-1, 68)
            sheet.pack_start(button, False, False, 0)
            button.get_child().show_all()
        self.sheet_note = self.label("", "simple-muted", True)
        sheet.pack_start(self.sheet_note, False, False, 0)
        for child in (head, self.sheet_note):
            child.show_all()
        return sheet

    def open_lane(self, gate):
        self.gate = gate
        self.overview.set_no_show_all(True)
        self.overview.hide()
        self.sheet.set_no_show_all(False)
        self.set_title(lane_name(gate))
        self.sheet.show()
        for child in self.sheet.get_children():
            child.show()
        self.render()
        self._screen.base_panel.control["back"].set_visible(True)

    def close_lane(self):
        self.gate = None
        self.sheet.hide()
        self.sheet.set_no_show_all(True)
        self.overview.set_no_show_all(False)
        self.overview.show_all()
        self.set_title("Filament")
        self._screen.base_panel.update_action_bar()

    def back(self):
        if self.gate is None:
            return False
        self.close_lane()
        return True

    def deactivate(self):
        if self.gate is not None:
            self.close_lane()
        super().deactivate()

    def choose_spool(self, widget):
        """KlipperScreen's lane page (panels/bt_filament.py), opened straight at this lane's spool list."""
        gate = self.gate
        self.open_panel("bt_filament", "Filament")
        page = self._screen.panels["bt_filament"]
        # The page is kept between visits, so its name is set here rather than when it was first built.
        page.title = lane_name(gate)
        self._screen.base_panel.set_title(page.title)
        page.one_lane = True
        page.show_page(gate)

    def movable(self):
        """Happy Hare moves a parked lane only while nothing is in the toolhead (_BT_IDLE_CHECK checks the same)."""
        status = self.status()
        mmu = status.get("mmu") or {}
        return (can_prepare(status) and mmu.get("action") == "Idle" and not mmu.get("operation")
                and mmu.get("filament") == "Unloaded")

    def run(self, macro, confirm=None):
        gate = self.gate
        if gate is None or gate in self.off or not self.movable():
            self._screen.show_popup_message("The lane cannot be moved right now.", 2)
            return
        params = {"script": f"{macro} GATE={gate}"}
        if confirm:
            self._screen._confirm_send_action(None, confirm.format(lane_name(gate)), "printer.gcode.script", params)
        else:
            self._screen._send_action(None, "printer.gcode.script", params)

    def render(self):
        super().render()
        status = self.status()
        mmu = status.get("mmu") or {}
        data = lanes(mmu, self.off)
        for gate, (button, dot, material, name) in self.lanes.items():
            lane = data[gate]
            dot.set(lane["color"], lane["empty"], False, lane["off"])
            self.text(material, "No feeder" if lane["off"] else "Empty" if lane["empty"] else
                      lane["material"] or "Unknown")
            self.text(name, "" if lane["off"] or lane["empty"] else colour_words(lane["name"], lane["material"]))
            button.set_tooltip_text(f"{lane_name(gate)}: {material.get_text()} {lane['name']}".strip())
            button.set_sensitive(not lane["off"])
            context = button.get_style_context()
            (context.add_class if lane["selected"] else context.remove_class)("simple-chosen")
        if self.gate is not None:
            lane = data[self.gate]
            self.sheet_dot.set(lane["color"], lane["empty"], False, lane["off"])
            self.text(self.sheet_title, "Empty" if lane["empty"] else
                      " ".join(p for p in (lane["material"], lane["name"]) if p) or "Unknown filament")
            spools = mmu.get("gate_spool_id") or []
            spool = spools[self.gate] if self.gate < len(spools) else -1
            self.text(self.sheet_filament, f"Spool {spool}" if spool > 0 else "No spool assigned")
        movable = self.movable()
        self.load.set_sensitive(movable)
        self.unload.set_sensitive(movable)
        self.library.set_sensitive(bool(self._printer.spoolman))
        busy = not can_prepare(status) or mmu.get("action") != "Idle" or bool(mmu.get("operation"))
        self.text(self.sheet_note, "" if movable else
                  "Moving filament is unavailable during prints and filament operations." if busy else
                  "Unload the nozzle first (Control, then Extrude) to move lanes.")
        if mmu.get("gate") in data:
            loaded = {"Loaded": "loaded to the nozzle", "Unloaded": "selected, nozzle empty"}.get(
                mmu.get("filament"), "selected")
            current = f"{lane_name(mmu['gate'])} is {loaded}. "
        else:
            current = ""
        self.text(self.note, current + "Tap a lane to change, preload or eject it.")
