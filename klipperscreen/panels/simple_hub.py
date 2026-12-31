# A grouped page of everything KlipperScreen can open. Not a page itself; simple_control and simple_more are.
# The entries come from KlipperScreen's own menus, so their enable conditions and any menu added in KlipperScreen.conf
# keep working: during a print the print menu is used, and an entry nobody has grouped still appears under "Other".
import json
import logging

from gi.repository import Gtk

from panels.simple_core import SimplePanel

COLUMNS = 3
# Group of each native panel. Filament panels have their own page.
CONTROL = (("Motion", ("move", "extrude", "limits")),
           ("Heat and air", ("temperature", "fan", "led", "power", "pins")))
MORE = (("Calibrate", ("cal_wizard", "zcalibrate", "bed_level", "bed_mesh", "input_shaper")),
        ("Print tools", ("fine_tune", "exclude", "gcode_macros", "console", "camera")),
        ("System", ("simple_settings", "settings", "network", "system", "updater", "lock_screen", "ks_confirm_save {}")))
ELSEWHERE = {"gcodes", "bt_load", "bt_unload", "bt_filament", "spoolman",
             "notifications"}     # the bell in the rail
NAMES = {"cal_wizard": "Guided setup", "zcalibrate": "Probe offset", "system": "System info", "settings": "All settings", "gcode_macros": "Macros",
         "fine_tune": "Adjust", "exclude": "Skip object", "bed_level": "Level bed"}
SHORTCUTS = {"simple_settings": ("Appearance", "monitor")}
ICONS = {"cal_wizard": "z-tilt", "input_shaper": "shaper"}


class HubPanel(SimplePanel):
    groups = ()

    def __init__(self, screen, title):
        super().__init__(screen, title)
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.scroll = self._gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_vexpand(True)
        self.scroll.add(self.rows)
        self.body.pack_start(self.scroll, True, True, 0)
        self.shown = None
        self.built_for = None
        self.entries = {}

    def menu_key(self):
        """What the menus depend on while a page is open."""
        status = self.status()
        return (status.get("print_stats", {}).get("state"), status.get("webhooks", {}).get("state"),
                bool(self._printer.spoolman))

    def menu_entries(self, data):
        printing = self.status().get("print_stats", {}).get("state") in {"printing", "paused"}
        menu = "__print" if printing else "__main"
        found = {}

        def walk(items, seen=()):
            for item in items:
                key, entry = next(iter(item.items()))
                if not entry or not self.enabled(entry.get("enable", "True"), data):
                    continue
                panel, method = entry.get("panel"), entry.get("method")
                if panel or method:
                    identity = panel or ("ks_confirm_save {}" if method == "ks_confirm_save"
                                         else f"{method} {entry.get('params')}")
                    found.setdefault(identity, entry)
                elif key not in seen:
                    walk(self._config.get_menu_items(menu, key), (*seen, key))

        walk(self._config.get_menu_items(menu))
        return found

    def enabled(self, condition, data):
        if condition in ("True", "False"):
            return condition == "True"
        if condition == "{{ moonraker_connected }}":
            return self._screen.state.connected
        try:
            return self._screen.env.from_string(condition).render(data) == "True"
        except Exception:
            logging.exception("Touchscreen menu: cannot evaluate %s", condition)
            return False

    def sections(self, found, data):
        """(heading, [(identity, name, icon)]) for this page."""
        def describe(identity):
            if identity in SHORTCUTS:
                return (identity, *SHORTCUTS[identity])
            entry = found[identity]
            name = NAMES.get(identity) or self._screen.env.from_string(entry["name"]).render(data)
            return identity, name, ICONS.get(identity) or entry.get("icon") or "settings"

        result = [(heading, [describe(panel) for panel in panels if panel in found or panel in SHORTCUTS])
                  for heading, panels in self.groups]
        if self.groups is MORE:
            grouped = {panel for groups in (CONTROL, MORE) for _, panels in groups for panel in panels}
            result.append(("Other", [describe(i) for i in found if i not in grouped | ELSEWHERE]))
        return [(heading, items) for heading, items in result if items]

    def build(self):
        key = self.menu_key()
        if key == self.built_for:
            return
        self.built_for = key
        # Expensive on a printer with hundreds of macros (some 60 ms), so read once per change, never per update.
        data = self._printer.get_printer_status_data()
        found = self.menu_entries(data)
        sections = self.sections(found, data)
        self.entries = found
        if sections == self.shown:
            return
        self.shown = sections
        for child in self.rows.get_children():
            child.destroy()
        self.tiles = {}
        for heading, items in sections:
            row = Gtk.Box(spacing=8)
            title = Gtk.Label(label=heading.replace(" and ", " and\n"), xalign=0, yalign=0, valign=Gtk.Align.START)
            title.set_size_request(104, -1)
            title.get_style_context().add_class("simple-muted")
            title.get_style_context().add_class("simple-section")
            row.pack_start(title, False, False, 0)
            grid = Gtk.Grid(column_homogeneous=True, hexpand=True)
            for index, (identity, name, icon) in enumerate(items):
                tile = self.button(name, "", self.pressed, "simple-secondary", icon=icon)
                tile.identity = identity
                tile.set_size_request(-1, 52)
                self.tiles[identity] = tile
                grid.attach(tile, index % COLUMNS, index // COLUMNS, 1, 1)
            for empty in range(len(items), COLUMNS):
                grid.attach(Gtk.Box(), empty, 0, 1, 1)
            row.pack_start(grid, True, True, 0)
            self.rows.pack_start(row, False, False, 0)
        self.rows.show_all()

    def deactivate(self):
        self.built_for = None      # pick up whatever changed while the page was away
        super().deactivate()

    def pressed(self, widget):
        identity = widget.identity
        if identity == "lock_screen":
            self._screen.show_panel("lock_screen")
            return
        if identity in SHORTCUTS:
            self.open_panel(identity, SHORTCUTS[identity][0])
            return
        entry = self.entries[identity]
        if entry.get("panel"):
            self.open_panel(entry["panel"], widget.title_label.get_text())
        elif entry["method"] == "ks_confirm_save":
            self._screen.confirm_save(widget)
        else:
            try:
                params = json.loads(self._screen.env.from_string(entry.get("params") or "{}").render(
                    self._printer.get_printer_status_data()))
            except ValueError:
                logging.exception("Touchscreen menu: bad parameters for %s", identity)
                self._screen.show_popup_message("This menu entry has unreadable parameters.", 3)
                return
            if entry.get("confirm"):
                self._screen._confirm_send_action(widget, entry["confirm"], entry["method"], params)
            else:
                self._screen._send_action(widget, entry["method"], params)

    def render(self):
        super().render()
        self.build()
