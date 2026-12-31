from pathlib import PurePosixPath

from gi.repository import Gtk, Pango

from panels.bt_lanes import unused_gates
from panels.simple_core import SimplePanel, inset
from panels.simple_state import can_prepare, number, phase
from panels.simple_widgets import LaneMap, TempGraph, lanes


def duration(seconds):
    seconds = number(seconds)
    if not seconds:
        return ""
    minutes = max(1, round(seconds / 60))
    return f"{minutes // 60} h {minutes % 60:02d} min" if minutes >= 60 else f"{minutes} min"


class Panel(SimplePanel):
    def __init__(self, screen, title, items=None):
        super().__init__(screen, "Ready")
        self.off = unused_gates(getattr(self._printer, "config", None))
        self.file = None
        self.thumb_for = None
        self.thumb_asked = None

        top = Gtk.Box(spacing=8)
        top.pack_start(self.job_card(), False, False, 0)
        climate = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        climate.get_style_context().add_class("simple-panel")
        climate.pack_start(self.temperatures(), False, False, 0)
        self.graph = TempGraph(self._printer, self.devices_shown)
        graph_touch = Gtk.EventBox()
        graph_touch.set_visible_window(False)
        graph_touch.add(self.graph)
        graph_touch.connect("button-release-event",
                            lambda *args: self.open_panel("temperature", "Temperature"))
        climate.pack_start(graph_touch, True, True, 0)
        inset(climate)
        top.pack_start(climate, True, True, 0)
        self.body.pack_start(top, True, True, 0)

        filament = Gtk.Box(spacing=8)
        filament.get_style_context().add_class("simple-panel")
        lane_button = Gtk.Button()
        lane_button.get_style_context().add_class("simple-quiet")
        lane_button.set_can_focus(False)
        self.lane_map = LaneMap()
        lane_button.add(self.lane_map)
        lane_button.connect("clicked", lambda button: self.open_panel("simple_filament", "Filament"))
        filament.pack_start(lane_button, False, False, 0)
        filament.pack_start(self.filament_button(), True, True, 0)
        self.body.pack_start(filament, False, False, 0)

    def job_card(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("simple-panel")
        card.set_size_request(328, -1)
        card.set_hexpand(False)
        self.file_kind = self.label("Latest upload", "simple-muted")
        self.file_kind.get_style_context().add_class("simple-small")
        self.image = self._gtk.Image("file", width=64, height=64)
        self.placeholder = self.image.get_pixbuf()
        self.image.set_size_request(120, 120)
        self.file_name = self.label("No files uploaded yet", "simple-button-title")
        self.file_name.set_line_wrap(True)
        self.file_name.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.file_name.set_lines(3)
        self.file_name.set_max_width_chars(16)
        self.file_meta = self.label("", "simple-muted")
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        for child in (self.file_kind, self.file_name, self.file_meta):
            words.pack_start(child, False, False, 0)
        row = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
        row.pack_start(self.image, False, False, 0)
        row.pack_start(words, True, True, 0)
        card.pack_start(row, True, True, 0)
        actions = Gtk.Box()
        self.print_button = self.button("Print", "", self.print_latest, "simple-primary")
        self.browse = self.button("All files", "", lambda button: self.open_panel("gcodes", "Files"))
        actions.pack_start(self.print_button, True, True, 0)
        actions.pack_start(self.browse, True, True, 0)
        card.pack_start(actions, False, False, 0)
        inset(card)
        return card

    def latest_file(self):
        """The file of the job that just ended, else the newest upload."""
        files = self._files.files
        stats = self.status().get("print_stats", {})
        if stats.get("filename") in files and stats.get("state") in {"complete", "cancelled"}:
            return stats["filename"], "Last print"
        uploads = [name for name in files
                   if name.lower().endswith((".gcode", ".gco", ".g")) and not name.startswith(".")]
        if not uploads:
            return None, "Latest upload"
        return max(uploads, key=lambda name: files[name].get("modified") or 0), "Latest upload"

    def print_latest(self, widget):
        if not can_prepare(self.status()):
            return
        if self.file is None:
            self.open_panel("gcodes", "Files")
            return
        # KlipperScreen's own confirmation, with its thumbnail and its print call.
        self.open_panel("gcodes", "Files")
        page = self._screen.panels["gcodes"]
        page.return_after_dialog = True
        page.confirm_print(None, self.file)

    def thumbnail(self, filename, pixbuf):
        if filename == self.file and pixbuf is not None:
            self.image.set_from_pixbuf(pixbuf)

    def render(self):
        super().render()
        status = self.status()
        ready = can_prepare(status)
        self.set_title("Check printer" if self.banner.get_visible() else "Ready" if ready else phase(status))
        name, kind = self.latest_file()
        self.file = name
        self.text(self.file_kind, kind)
        self.text(self.file_name, PurePosixPath(name).stem if name else "No files uploaded yet")
        info = self._files.get_file_info(name) if name else {}
        parts = (duration(info.get("estimated_time")), str(info.get("filament_type") or "").split(";")[0])
        self.text(self.file_meta, ", ".join(part for part in parts if part))
        if name != self.thumb_for:
            self.thumb_for = name
            self.image.set_from_pixbuf(self.placeholder)
        # One request per version of a file: a failing download must not be retried on every status update.
        version = (name, info.get("modified"))
        if name and version != self.thumb_asked and self._files.has_thumbnail(name):
            self.thumb_asked = version
            self.load_image_async(name, 120, 120, callback=lambda pixbuf, shown=name: self.thumbnail(shown, pixbuf))
        self.print_button.title_label.set_text("Print" if name else "Choose a file")
        self.print_button.set_sensitive(ready)
        self.lane_map.update(lanes(status.get("mmu") or {}, self.off))
