from pathlib import PurePosixPath
import time

from gi.repository import Gtk

from panels.simple_core import SimplePanel
from panels.simple_state import ACTIVE, TERMINAL, can_prepare, completion_hint, phase, progress, remaining


class Panel(SimplePanel):
    def __init__(self, screen, title):
        super().__init__(screen, title or "Print")
        self.pending = None
        self.filename = None
        self.file_metadata = {}
        self.metadata_at = 0
        self.heading = self.label("Preparing print", "simple-title")
        self.body.pack_start(self.heading, False, False, 0)
        self.file_label = self.label("", "simple-muted")
        self.file_label.set_no_show_all(True)
        self.body.pack_start(self.file_label, False, False, 0)
        hero = Gtk.Box(spacing=16)
        self.image = self._gtk.Image("file", width=96, height=96)
        self.image.set_no_show_all(True)
        self.placeholder = self.image.get_pixbuf()
        self.image.set_size_request(160, 96)
        hero.pack_start(self.image, False, False, 0)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        self.percent = self.label("--", "simple-progress-number")
        self.percent.set_no_show_all(True)
        self.eta = self.label("", "simple-button-title", wrap=True)
        self.layer = self.label("", "simple-muted")
        self.layer.set_no_show_all(True)
        for label in (self.percent, self.eta, self.layer):
            info.pack_start(label, False, False, 0)
        hero.pack_start(info, True, True, 0)
        self.body.pack_start(hero, True, True, 0)
        self.bar = Gtk.ProgressBar()
        self.body.pack_start(self.bar, False, False, 0)
        self.body.pack_start(self.temperatures(), False, False, 0)
        self.body.pack_start(self.filament_button(compact=True), False, False, 0)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        self.primary = Gtk.Button(label="Pause", hexpand=True)
        self.primary.get_style_context().add_class("simple-primary")
        self.primary.connect("clicked", self.primary_action)
        self.cancel = Gtk.Button(label="Cancel print", hexpand=True)
        self.cancel.set_no_show_all(True)
        self.cancel.get_style_context().add_class("invalid")
        self.cancel.connect("clicked", self.cancel_action)
        actions.pack_start(self.primary, True, True, 0)
        actions.pack_start(self.cancel, True, True, 0)
        self.next_print = Gtk.Button(label="Choose another print", hexpand=True)
        self.next_print.set_no_show_all(True)
        self.next_print.get_style_context().add_class("simple-secondary")
        self.next_print.connect("clicked", self.choose_next)
        actions.pack_start(self.next_print, True, True, 0)
        self.body.pack_start(actions, False, False, 0)

    def primary_action(self, widget):
        state = self.status().get("print_stats", {}).get("state")
        if state == "error":
            self._screen.simple_ui.set_mode("advanced")
        elif state in TERMINAL:
            self._screen.state_ready(wait=False)
        elif state in ACTIVE and self.pending is None:
            self.send("printer.print.resume" if state == "paused" else "printer.print.pause",
                      "printing" if state == "paused" else "paused")

    def choose_next(self, widget):
        if can_prepare(self.status()):
            self.open_panel("gcodes", "Print")

    def cancel_action(self, widget):
        if self.status().get("print_stats", {}).get("state") not in ACTIVE or self.pending is not None:
            return
        buttons = [{"name": "Cancel print", "response": Gtk.ResponseType.OK, "style": "dialog-error"},
                   {"name": "Keep printing", "response": Gtk.ResponseType.CANCEL, "style": "dialog-info"}]
        self._gtk.Dialog("Cancel print", buttons, Gtk.Label(
            label="Stop this print? This cannot be undone.", wrap=True), self.cancel_confirmed)

    def cancel_confirmed(self, dialog, response):
        self._gtk.remove_dialog(dialog)
        if response == Gtk.ResponseType.OK and self.status().get("print_stats", {}).get("state") in ACTIVE:
            self.send("printer.print.cancel", "cancelled")

    def send(self, method, expected):
        self.pending = (expected, time.monotonic())
        self.render()
        if not self._screen._ws.send_method(method, {}, self.command_response):
            self.command_failed("Printer connection unavailable. The command was not sent.")

    def command_response(self, response, *args):
        if not isinstance(response, dict) or "error" in response or "result" not in response:
            error = response.get("error", {}) if isinstance(response, dict) else {}
            self.command_failed(str(error.get("message") or "The printer rejected the command.")
                                if isinstance(error, dict) else str(error))

    def command_failed(self, message):
        self.pending = None
        self._screen.show_popup_message(message, 3)
        self.render()

    def thumbnail(self, filename, pixbuf):
        if filename == self.filename and pixbuf is not None:
            self.image.set_from_pixbuf(pixbuf)

    def render(self):
        super().render()
        status = self.status()
        stats = status.get("print_stats", {})
        state = stats.get("state")
        if self.pending:
            expected, sent = self.pending
            if state == expected or state in TERMINAL:
                self.pending = None
            elif time.monotonic() - sent > 30:
                self.command_failed("The printer has not confirmed the change. Check Advanced controls.")
                return
        self.text(self.heading, "Waiting for printer" if self.pending else phase(status))
        filename = stats.get("filename") or ""
        self.text(self.file_label, PurePosixPath(filename).name)
        if filename != self.filename:
            self.filename = filename
            self.file_metadata = {}
            self.metadata_at = 0
            self.image.set_from_pixbuf(self.placeholder)
            self.load_image_async(filename, 160, 96, callback=lambda pixbuf, name=filename: self.thumbnail(name, pixbuf))
        value = progress(status)
        self.bar.set_fraction(value or 0)
        self.text(self.percent, "--" if value is None else f"{value * 100:.0f}%")
        if filename and time.monotonic() - self.metadata_at >= 3:
            self.file_metadata = self._files.get_file_info(filename)
            self.metadata_at = time.monotonic()
        metadata = self.file_metadata
        message = status.get("display_status", {}).get("message") or ""
        self.text(self.eta, completion_hint(status) if state == "complete" else
                  "Print stopped. Check the plate before starting again." if state == "cancelled" else
                  "Use Advanced controls to inspect and recover." if state == "error" else
                  message if phase(status) in {"Heat soaking", "Preparing print"} and message != "T0"
                  and message else remaining(status, metadata))
        info = stats.get("info") or {}
        self.text(self.layer, f"Layer {info['current_layer']} / {info['total_layer']}"
                  if info.get("current_layer") is not None and info.get("total_layer") else "")
        self.primary.set_label("Resume" if state == "paused" else "Advanced recovery" if state == "error" else
                               "Back home" if state in TERMINAL else "Pause")
        self.primary.set_sensitive(self.pending is None and state in ACTIVE | TERMINAL)
        self.cancel.set_sensitive(self.pending is None and state in ACTIVE)
        self.cancel.set_visible(state in ACTIVE)
        self.next_print.set_visible(state in {"complete", "cancelled"})
        self.next_print.set_sensitive(can_prepare(status))
        self.file_label.set_visible(not self.banner.get_visible())
        preparing = phase(status) in {"Preparing print", "Heat soaking"}
        self.percent.set_visible(not preparing)
        self.layer.set_visible(not self.banner.get_visible() and not preparing)
        self.image.set_visible(not self.banner.get_visible())
