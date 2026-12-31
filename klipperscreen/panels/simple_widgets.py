# Drawn pieces shared by the everyday pages: temperature trace, progress line and the BoxTurtle lane map.
# Not a page itself. Colours come from the active theme; the fallbacks keep the stock themes readable.
import math
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib, Gtk, Pango, PangoCairo

from panels.bt_lanes import BOXES

FALLBACK = {"text": "#eeeeee", "muted": "#aaaaaa", "line": "#444444", "accent": "#99aacc", "raised": "#333333",
            "surface": "#222222", "axis": "#8a8a92", "nozzle": "#e39b76", "bed": "#7caeda", "chamber": "#9dc398"}
WINDOW = 600    # seconds of temperature history in the small traces


def token(widget, name):
    found, color = widget.get_style_context().lookup_color(name)
    if found:
        return color.red, color.green, color.blue
    value = FALLBACK[name]
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


def motion():
    settings = Gtk.Settings.get_default()
    return settings is None or settings.get_property("gtk-enable-animations")


def visible_rgb(color):
    """A filament colour as a fill that can still be seen on the dark surface (black filament stays dark grey)."""
    rgb = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    light = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    if light < 0.46:
        mix = (0.46 - light) / (1 - light)
        rgb = [c + (1 - c) * mix for c in rgb]
    return tuple(rgb)


def small_text(widget, context, text, x, y, color, size=13, right=False):
    layout = widget.create_pango_layout(text)
    description = Pango.FontDescription("Geist")
    description.set_absolute_size(size * Pango.SCALE)
    layout.set_font_description(description)
    width, height = layout.get_pixel_size()
    context.set_source_rgb(*color)
    context.move_to(x - width if right else x, y - height / 2)
    PangoCairo.show_layout(context, layout)


class TempGraph(Gtk.DrawingArea):
    """Ten minutes of nozzle, bed and chamber. Targets are dashed. No frame, three guide lines at most."""

    def __init__(self, printer, devices):
        super().__init__(hexpand=True, vexpand=True)
        self.printer = printer
        self.devices = devices      # callable: {"nozzle": "extruder", "bed": "heater_bed", "chamber": "..."}
        self.drawn_at = 0.0
        self.connect("draw", self.draw)

    def refresh(self):
        """Status updates arrive several times a second; the history grows once a second."""
        if time.monotonic() - self.drawn_at >= 1:
            self.drawn_at = time.monotonic()
            self.queue_draw()

    def series(self, device, section):
        values = self.printer.get_temp_store(device, section, WINDOW) if device else False
        return list(values) if isinstance(values, list) else []

    def draw(self, widget, context):
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        traces = []
        for key, device in self.devices().items():
            traces.append((key, self.series(device, "temperatures"), self.series(device, "targets")))
        values = [v for _, temps, targets in traces for v in (*temps, *targets) if isinstance(v, (int, float))]
        if not values:
            small_text(widget, context, "No temperature history yet", 0, height / 2, token(widget, "muted"), 13)
            return
        top = 50 * max(1, math.ceil((max(values) * 1.08) / 50))
        left, right, upper, lower = 0, width - 48, 8, height - 20

        def y_of(value):
            return lower - (lower - upper) * max(0, min(value, top)) / top

        line, muted = token(widget, "line"), token(widget, "muted")
        context.set_line_width(1)
        for value in (0, top / 2, top):
            y = round(y_of(value)) + 0.5
            context.set_source_rgb(*line)
            context.move_to(left, y)
            context.line_to(right, y)
            context.stroke()
            small_text(widget, context, f"{value:.0f}°", width, y, muted, right=True)
        small_text(widget, context, "10 min ago", left, height - 9, muted)
        small_text(widget, context, "now", right, height - 9, muted, right=True)
        for key, temps, targets in traces:
            color = token(widget, key)
            self.trace(context, targets, color, left, right, y_of, dashed=True)
            self.trace(context, temps, color, left, right, y_of)
        # Each line also carries its initial, so it can be told apart without its colour.
        taken = []
        for key, temps, _ in sorted(traces, key=lambda t: -(t[1][-1] if t[1] and isinstance(t[1][-1], (int, float)) else 0)):
            if not temps or not isinstance(temps[-1], (int, float)):
                continue
            y = max([y_of(temps[-1]), *(other + 14 for other in taken)])
            taken.append(y)
            small_text(widget, context, key[0].upper(), right + 4, min(y, lower), token(widget, key), 14)

    @staticmethod
    def trace(context, values, color, left, right, y_of, dashed=False):
        step = (right - left) / (WINDOW - 1)
        start = right - step * (len(values) - 1)
        context.set_source_rgba(*color, 0.55 if dashed else 1)
        context.set_line_width(1.2 if dashed else 2)
        context.set_dash([4, 4] if dashed else [])
        drawing = False
        for index, value in enumerate(values):
            # An absent sample or a switched-off target breaks the line.
            if not isinstance(value, (int, float)) or dashed and value <= 0:
                drawing = False
                continue
            x, y = start + index * step, y_of(value)
            if drawing:
                context.line_to(x, y)
            else:
                context.move_to(x, y)
                drawing = True
        context.stroke()
        context.set_dash([])


class ProgressLine(Gtk.DrawingArea):
    """Print progress in the colour of the filament being printed. Glides to a new value instead of jumping."""

    def __init__(self, height=8):
        super().__init__(hexpand=True)
        self.set_size_request(-1, height)
        self.fraction = 0.0
        self.shown = 0.0
        self.color = None
        self.tick = None
        self.connect("draw", self.draw)
        self.connect("destroy", self.stop)

    def set(self, fraction, color):
        fraction = min(1.0, max(0.0, fraction or 0.0))
        if fraction == self.fraction and color == self.color:
            return
        self.fraction, self.color = fraction, color
        if not motion() or not self.get_mapped() or fraction < self.shown:
            self.stop()
            self.shown = fraction
        elif self.tick is None:
            self.tick = GLib.timeout_add(33, self.glide)
        self.queue_draw()

    def glide(self):
        self.shown += (self.fraction - self.shown) * 0.25
        done = abs(self.fraction - self.shown) < 0.002
        if done:
            self.shown = self.fraction
            self.tick = None
        self.queue_draw()
        return not done

    def stop(self, *args):
        if self.tick is not None:
            GLib.source_remove(self.tick)
            self.tick = None

    def draw(self, widget, context):
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        for length, color in ((width, token(widget, "raised")),
                              (width * self.shown, visible_rgb(self.color) if self.color else token(widget, "accent"))):
            if length <= 0:
                continue
            length = max(length, height)
            radius = height / 2
            context.new_sub_path()
            context.arc(radius, radius, radius, math.pi / 2, 3 * math.pi / 2)
            context.arc(length - radius, radius, radius, 3 * math.pi / 2, math.pi / 2)
            context.close_path()
            context.set_source_rgb(*color)
            context.fill()


class SpoolDot(Gtk.DrawingArea):
    """One lane: the real filament colour; a ring when empty, a stroke when the lane has no feeder."""

    def __init__(self, size=24):
        super().__init__(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.set_size_request(size, size)
        self.size = size
        self.state = (None, True, False, False)
        self.connect("draw", self.draw)

    def set(self, color, empty=False, selected=False, off=False):
        state = (color, empty, selected, off)
        if state != self.state:
            self.state = state
            self.queue_draw()

    def draw(self, widget, context):
        color, empty, selected, off = self.state
        middle = self.size / 2
        radius = middle - 4
        context.set_line_width(1.5)
        if off:
            context.set_source_rgb(*token(widget, "axis"))
            context.arc(middle, middle, radius, 0, 2 * math.pi)
            context.stroke()
            context.move_to(middle - radius * 0.7, middle + radius * 0.7)
            context.line_to(middle + radius * 0.7, middle - radius * 0.7)
            context.stroke()
        elif empty or not color:
            context.set_source_rgb(*token(widget, "axis"))
            context.set_dash([3, 3])
            context.arc(middle, middle, radius - 0.5, 0, 2 * math.pi)
            context.stroke()
            context.set_dash([])
        else:
            context.arc(middle, middle, radius, 0, 2 * math.pi)
            context.set_source_rgb(*(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)))
            context.fill_preserve()
            # A hairline keeps black and very dark filament visible without changing its colour.
            context.set_source_rgb(*token(widget, "muted"))
            context.set_line_width(1.8)
            context.stroke()
            context.set_source_rgb(*token(widget, "muted"))
            context.arc(middle, middle, radius * 0.28, 0, 2 * math.pi)
            context.fill()
        if selected:
            context.set_source_rgb(*token(widget, "text"))
            context.set_line_width(2)
            context.arc(middle, middle, middle - 1.2, 0, 2 * math.pi)
            context.stroke()


def lanes(mmu, off):
    """What the lane pictures need for each of the twelve gates, from Happy Hare's gate map."""
    result = {}
    for _box, first in BOXES:
        for gate in range(first, first + 4):
            def at(field, default):
                values = mmu.get(field) or []
                return values[gate] if gate < len(values) else default
            color = str(at("gate_color", "")).lstrip("#")[:6]
            color = color if len(color) == 6 and all(c in "0123456789abcdefABCDEF" for c in color) else None
            status = at("gate_status", -1)
            spool = at("gate_spool_id", -1)
            empty = status == 0 or status == -1 and not (isinstance(spool, int) and spool > 0)
            result[gate] = {"color": color, "empty": empty, "off": gate in off, "selected": mmu.get("gate") == gate,
                            "material": str(at("gate_material", "")), "name": str(at("gate_filament_name", ""))}
    return result


class LaneMap(Gtk.Box):
    """The three BoxTurtles as they are stacked, four lanes each."""

    def __init__(self, dot=24):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        self.dots = {}
        for box, first in BOXES:
            row = Gtk.Box(spacing=4)
            name = Gtk.Label(label=box, xalign=0)
            name.set_width_chars(7)
            name.get_style_context().add_class("simple-muted")
            name.get_style_context().add_class("simple-small")
            row.pack_start(name, False, False, 0)
            for gate in range(first, first + 4):
                self.dots[gate] = SpoolDot(dot)
                row.pack_start(self.dots[gate], False, False, 0)
            self.pack_start(row, False, False, 0)

    def update(self, data):
        for gate, dot in self.dots.items():
            lane = data[gate]
            dot.set(lane["color"], lane["empty"], lane["selected"], lane["off"])
