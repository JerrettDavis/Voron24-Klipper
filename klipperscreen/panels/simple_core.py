import logging
import math
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from ks_includes.screen_panel import ScreenPanel
from panels.bt_lanes import lane_name
from panels.simple_state import attention, number, selected_filament
from panels.simple_widgets import token


def inset(box, side=10, ends=6):
    """Space inside a filled box. GTK paints a box's background inside its own margins, not around its CSS padding."""
    for child in box.get_children():
        child.set_margin_start(side)
        child.set_margin_end(side)
    children = box.get_children()
    if children:
        children[0].set_margin_top(ends)
        children[-1].set_margin_bottom(ends)


class SimplePanel(ScreenPanel):
    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title)
        self.timer = None
        self.waiting = False
        self.asked_at = 0
        self.extra = {}
        self.fault = ""
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, vexpand=True)
        self.body.get_style_context().add_class("simple-ui")
        self.content.add(self.body)
        self.banner = self.label("", "simple-alert", wrap=True)
        self.banner.set_no_show_all(True)
        self.body.pack_start(self.banner, False, False, 0)

    def label(self, text="", style=None, wrap=False):
        label = Gtk.Label(label=text, xalign=0, hexpand=True)
        if wrap:
            label.set_line_wrap(True)
            label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            label.set_lines(2)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        if style:
            label.get_style_context().add_class(style)
        return label

    @staticmethod
    def text(label, value):
        if label.get_text() != value:
            label.set_text(value)

    def button(self, title, subtitle, callback, style="simple-secondary", icon=None, icon_size=28):
        """A row: icon, then words. Without an icon or subtitle the words are centred."""
        button = Gtk.Button(hexpand=True)
        button.set_can_focus(self._config.get_main_config().getboolean("keyboard_navigation", fallback=False))
        button.get_style_context().add_class(style)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        centred = not icon and not subtitle
        name = self.label(title, "simple-button-title")
        if centred:
            name.set_xalign(0.5)
        words.pack_start(name, False, False, 0)
        if subtitle:
            words.pack_start(self.label(subtitle, "simple-muted"), False, False, 0)
        if icon:
            row = Gtk.Box(spacing=10, valign=Gtk.Align.CENTER)
            image = self._gtk.Image(icon, width=icon_size, height=icon_size)
            if image.get_pixbuf() is None:      # a stock theme without our glyph
                image = self._gtk.Image("settings", width=icon_size, height=icon_size)
            row.pack_start(image, False, False, 0)
            row.pack_start(words, True, True, 0)
            button.add(row)
        else:
            button.add(words)
        button.title_label = name
        button.connect("clicked", callback)
        return button

    def open_panel(self, name, title):
        self._screen.show_panel(name, title=title)

    def set_title(self, title):
        """The page name in the title bar, which is also where the printer's state is said on Home."""
        if self.title != title:
            self.title = title
            if getattr(self._screen.base_panel, "current_panel", None) is self:
                self._screen.base_panel.set_title(title)

    def devices_shown(self):
        status = self.status()
        return {"nozzle": status.get("toolhead", {}).get("extruder") or "extruder", "bed": "heater_bed",
                "chamber": next((key for key in status if key.split(" ")[-1].lower() == "chamber"), "")}

    def temperatures(self, destination="temperature"):
        """Three readings that double as the graph's legend; each opens temperature control."""
        row = Gtk.Box(spacing=4, homogeneous=True)
        self.temps = {}
        for name in ("Nozzle", "Bed", "Chamber"):
            button = Gtk.Button(hexpand=True)
            button.set_can_focus(self._config.get_main_config().getboolean("keyboard_navigation", fallback=False))
            button.get_style_context().add_class("simple-quiet")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START)
            box.set_size_request(72, -1)
            heading = Gtk.Box(spacing=6)
            key = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
            key.set_size_request(10, 3)
            key.connect("draw", self.draw_key, name.lower())
            heading.pack_start(key, False, False, 0)
            title = self.label(name, "simple-muted")
            title.get_style_context().add_class("simple-small")
            title.set_hexpand(False)
            heading.set_halign(Gtk.Align.START)
            heading.pack_start(title, False, False, 0)
            value = self.label("--", "simple-temperature-value")
            target = self.label("", "simple-muted")
            target.get_style_context().add_class("simple-small")
            for child in (heading, value, target):
                box.pack_start(child, False, False, 0)
            button.add(box)
            button.connect("clicked", lambda button: self.open_panel(destination, "Temperature"))
            self.temps[name] = (value, target)
            row.pack_start(button, True, True, 0)
        return row

    @staticmethod
    def draw_key(widget, context, series):
        context.set_source_rgb(*token(widget, series))
        context.rectangle(0, 0, widget.get_allocated_width(), widget.get_allocated_height())
        context.fill()

    def filament_button(self, destination="simple_filament", compact=False):
        """The selected lane: colour, name, material and whether the nozzle holds it."""
        button = Gtk.Button(hexpand=True)
        button.get_style_context().add_class("simple-quiet")
        button.set_can_focus(self._config.get_main_config().getboolean("keyboard_navigation", fallback=False))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        self.filament_name = self.label("Reading selected lane", "simple-button-title")
        self.filament_details = self.label("", "simple-muted")
        self.filament_nozzle = self.label("", "simple-muted")
        self.filament_compact = compact
        self.filament_color = None
        self.filament_swatch = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
        self.filament_swatch.set_size_request(20, 20)
        self.filament_swatch.connect("draw", self.draw_swatch)
        name_row = Gtk.Box(spacing=8)
        name_row.pack_start(self.filament_swatch, False, False, 0)
        name_row.pack_start(self.filament_name, True, True, 0)
        box.pack_start(name_row, False, False, 0)
        box.pack_start(self.filament_details, False, False, 0)
        if not compact:
            box.pack_start(self.filament_nozzle, False, False, 0)
        button.add(box)
        button.connect("clicked", lambda button: self.open_panel(destination, "Filament"))
        return button

    def draw_swatch(self, widget, context):
        context.arc(10, 10, 8, 0, 2 * math.pi)
        if self.filament_color:
            context.set_source_rgb(*(int(self.filament_color[index:index + 2], 16) / 255 for index in (0, 2, 4)))
            context.fill_preserve()
        border = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        context.set_source_rgba(border.red, border.green, border.blue, border.alpha)
        context.set_line_width(1.2)
        context.stroke()

    def status(self):
        status = dict(self._printer.data)
        status.update(self.extra)
        return status

    def activate(self):
        self.render()
        self.poll()
        if self.timer is None:
            self.timer = GLib.timeout_add_seconds(3, self.poll)

    def deactivate(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def process_update(self, action, data):
        if action in {"notify_status_update", "notify_active_spool_set", "notify_spoolman_status_changed"}:
            self.render()

    def poll(self):
        if self.waiting and time.monotonic() - self.asked_at < 6:
            self.render()
            return True
        if self.waiting:
            self.failed("Filament status timed out. Check the Classic screen.")
        self.asked_at = time.monotonic()
        self.waiting = True
        if not self._screen._ws.send_method("printer.objects.query",
                                            {"objects": {"mmu": None, "printer_guard": None}}, self.received):
            self.waiting = False
            self.failed("Printer connection unavailable.")
        self.render()
        return True

    def failed(self, message):
        if self.fault != message:
            logging.warning("Simple touchscreen: %s", message)
        self.extra = {"mmu": {}}
        self.fault = message

    def received(self, response, *args):
        self.waiting = False
        result = response.get("result") if isinstance(response, dict) else None
        status = result.get("status") if isinstance(result, dict) else None
        if not isinstance(status, dict) or "mmu" not in status:
            self.failed("Filament status unavailable. Check the Classic screen.")
        else:
            self.extra = status
            self.fault = ""
        self.render()

    def render(self):
        status = self.status()
        note = attention(status) or self.fault
        self.text(self.banner, note)
        self.banner.set_visible(bool(note))
        if hasattr(self, "temps"):
            devices = self.devices_shown()
            for name, (value_label, target_label) in self.temps.items():
                heater = status.get(devices[name.lower()]) or {}
                current, target = number(heater.get("temperature")), number(heater.get("target"))
                self.text(value_label, "--" if current is None else f"{current:.0f}°")
                # A sensor has no target to set; a heater says what it is aiming at, or that it is off.
                self.text(target_label, "" if "target" not in heater else
                          f"Set {target:.0f}°" if target else "Off")
        if hasattr(self, "graph"):
            self.graph.refresh()
        if hasattr(self, "filament_name"):
            filament = selected_filament(status.get("mmu") or {})
            lane = "" if filament["gate"] is None else lane_name(filament["gate"])
            self.text(self.filament_name, filament["name"])
            nozzle = filament["nozzle"]
            if filament["auto_load"] and not self.filament_compact:
                nozzle += ", loads at print start"
            self.text(self.filament_details, "  ".join(part for part in (lane, filament["details"]) if part))
            self.text(self.filament_nozzle, nozzle)
            if self.filament_color != filament["color"]:
                self.filament_color = filament["color"]
                self.filament_swatch.queue_draw()
            self.filament_swatch.set_tooltip_text(f'#{filament["color"]}' if filament["color"] else "Colour unknown")
