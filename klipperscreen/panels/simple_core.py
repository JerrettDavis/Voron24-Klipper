import logging
import math
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango

from ks_includes.screen_panel import ScreenPanel
from panels.bt_lanes import lane_name
from panels.simple_state import attention, number, selected_filament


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

    def button(self, title, subtitle, callback, style="simple-card", icon=None, icon_size=40):
        button = Gtk.Button(hexpand=True)
        button.get_style_context().add_class(style)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        box.pack_start(self.label(title, "simple-button-title"), False, False, 0)
        if subtitle:
            box.pack_start(self.label(subtitle, "simple-muted", True), False, False, 0)
        if icon:
            row = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
            action = (self._gtk.PixbufFromIcon(f"{icon}-action", icon_size, icon_size)
                      if style == "simple-primary" else None)
            image = Gtk.Image.new_from_pixbuf(action) if action is not None else self._gtk.Image(
                icon, width=icon_size, height=icon_size)
            row.pack_start(image, False, False, 0)
            row.pack_start(box, True, True, 0)
            button.add(row)
        else:
            button.add(box)
        button.connect("clicked", callback)
        return button

    def open_panel(self, name, title):
        self._screen.show_panel(name, title=title)

    def temperatures(self, destination="simple_prepare"):
        row = Gtk.Box(spacing=8, homogeneous=True)
        self.temps = {}
        for name in ("Nozzle", "Bed", "Chamber"):
            button = self.button(name, "--", lambda button: self.open_panel(destination, "Temperature"),
                                 "simple-temperature")
            labels = button.get_child().get_children()
            self.temps[name] = labels[1]
            labels[1].get_style_context().add_class("simple-temperature-value")
            row.pack_start(button, True, True, 0)
        return row

    def filament_button(self, destination="simple_filament", compact=False):
        button = Gtk.Button(hexpand=True)
        button.get_style_context().add_class("simple-card")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        self.filament_heading = self.label("Filament", "simple-button-title")
        self.filament_name = self.label("Reading selected lane", wrap=True)
        self.filament_details = self.label("", "simple-muted")
        self.filament_nozzle = self.label("", "simple-muted", wrap=not compact)
        self.filament_compact = compact
        self.filament_color = None
        self.filament_swatch = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
        self.filament_swatch.set_size_request(22, 22)
        self.filament_swatch.connect("draw", self.draw_swatch)
        name_row = Gtk.Box(spacing=8)
        name_row.pack_start(self.filament_swatch, False, False, 0)
        name_row.pack_start(self.filament_name, True, True, 0)
        heading = Gtk.Box(spacing=8)
        heading.pack_start(self._gtk.Image("spool", width=28, height=28), False, False, 0)
        heading.pack_start(self.filament_heading, True, True, 0)
        box.pack_start(heading, False, False, 0)
        box.pack_start(name_row, False, False, 0)
        if compact:
            heading.set_no_show_all(True)
            heading.hide()
            self.filament_name.set_line_wrap(False)
            details = Gtk.Box(spacing=12, homogeneous=True)
            details.pack_start(self.filament_details, True, True, 0)
            details.pack_start(self.filament_nozzle, True, True, 0)
            box.pack_start(details, False, False, 0)
        else:
            box.pack_start(self.filament_details, False, False, 0)
            box.pack_start(self.filament_nozzle, False, False, 0)
        button.add(box)
        button.connect("clicked", lambda button: self.open_panel(destination, "Filament"))
        return button

    def draw_swatch(self, widget, context):
        context.arc(11, 11, 9, 0, 2 * math.pi)
        if self.filament_color:
            context.set_source_rgb(*(int(self.filament_color[index:index + 2], 16) / 255 for index in (0, 2, 4)))
            context.fill_preserve()
        border = widget.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        context.set_source_rgba(border.red, border.green, border.blue, border.alpha)
        context.set_line_width(1.5)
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
            self.failed("Filament status timed out. Check Advanced controls.")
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
            self.failed("Filament status unavailable. Check Advanced controls.")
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
            devices = {"Nozzle": status.get("toolhead", {}).get("extruder") or "extruder", "Bed": "heater_bed"}
            devices["Chamber"] = next((key for key in status if key.split(" ")[-1].lower() == "chamber"), "")
            for name, label in self.temps.items():
                heater = status.get(devices[name]) or {}
                current, target = number(heater.get("temperature")), number(heater.get("target"))
                value = "--" if current is None else f"{current:.0f} C"
                if target:
                    value += f" / {target:.0f}"
                self.text(label, value)
        if hasattr(self, "filament_name"):
            filament = selected_filament(status.get("mmu") or {})
            self.text(self.filament_heading, "Filament" if filament["gate"] is None
                      else f"Filament / {lane_name(filament['gate'])}")
            self.text(self.filament_name, filament["name"])
            self.text(self.filament_details, filament["details"])
            nozzle = filament["nozzle"]
            if filament["auto_load"] and not self.filament_compact:
                nozzle += " / Loads at print start"
            self.text(self.filament_nozzle, nozzle)
            if self.filament_color != filament["color"]:
                self.filament_color = filament["color"]
                self.filament_swatch.queue_draw()
            self.filament_swatch.set_tooltip_text(f'#{filament["color"]}' if filament["color"] else "Colour unknown")
