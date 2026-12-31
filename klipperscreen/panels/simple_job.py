from pathlib import PurePosixPath
import time

from gi.repository import Gtk

from panels.bt_lanes import lane_name
from panels.simple_core import SimplePanel
from panels.simple_state import (ACTIVE, TERMINAL, can_prepare, can_resume_recovered, completion_hint, number,
                                 pause_needs_recovery, phase, progress, remaining, selected_filament)
from panels.simple_widgets import ProgressLine, TempGraph


class Panel(SimplePanel):
    def __init__(self, screen, title):
        super().__init__(screen, "Print")
        self.pending = None
        self.filename = None
        self.rail_state = None
        self.file_metadata = {}
        self.thumb_asked = False
        self.metadata_at = 0
        self.file_label = self.label("", "simple-button-title")
        self.file_label.set_no_show_all(True)
        self.body.pack_start(self.file_label, False, False, 0)

        hero = Gtk.Box(spacing=12)
        self.image = self._gtk.Image("file", width=72, height=72)
        self.placeholder = self.image.get_pixbuf()
        self.image.set_size_request(168, -1)
        self.image.get_style_context().add_class("simple-panel")
        hero.pack_start(self.image, False, False, 0)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        info.set_size_request(184, -1)
        self.percent = self.label("--", "simple-progress-number")
        self.percent.set_no_show_all(True)
        self.eta = self.label("", "simple-button-title", wrap=True)
        self.eta.set_max_width_chars(18)
        self.eta.set_lines(4)
        self.layer = self.label("", "simple-muted")
        self.layer.set_no_show_all(True)
        for label in (self.percent, self.eta, self.layer):
            info.pack_start(label, False, False, 0)
        hero.pack_start(info, False, False, 0)
        climate = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        climate.set_size_request(286, -1)
        climate.pack_start(self.temperatures(), False, False, 0)
        self.graph = TempGraph(self._printer, self.devices_shown)
        climate.pack_start(self.graph, True, True, 0)
        hero.pack_start(climate, True, True, 0)
        self.body.pack_start(hero, True, True, 0)

        self.bar = ProgressLine()
        self.body.pack_start(self.bar, False, False, 0)
        self.body.pack_start(self.filament_button(compact=True), False, False, 0)

        actions = Gtk.Box()
        self.primary = self.button("Pause", "", self.primary_action, "simple-primary")
        self.resume_fixed = self.button("Resume", "", self.resume_after_fix)
        self.resume_fixed.set_no_show_all(True)
        self.adjust = self.button("Adjust", "", lambda widget: self.open_panel("fine_tune", "Adjust"))
        self.adjust.set_no_show_all(True)
        self.skip = self.button("Skip object", "", lambda widget: self.open_panel("exclude", "Skip object"))
        self.skip.set_no_show_all(True)
        self.cancel = self.button("Cancel print", "", self.cancel_action)
        self.cancel.get_style_context().add_class("simple-danger")
        self.cancel.set_no_show_all(True)
        self.cool = self.button("Cool down", "", self.cool_down)
        self.cool.set_no_show_all(True)
        self.next_print = self.button("Choose another print", "", self.choose_next)
        self.next_print.set_no_show_all(True)
        actions.pack_start(self.primary, True, True, 0)
        for button in (self.resume_fixed, self.adjust, self.skip, self.cool, self.next_print, self.cancel):
            actions.pack_start(button, True, True, 0)
        for button in (self.resume_fixed, self.adjust, self.skip, self.cool, self.next_print, self.cancel, self.primary):
            button.set_size_request(-1, 56)
            button.get_child().show_all()
        self.body.pack_start(actions, False, False, 0)

    def primary_action(self, widget):
        status = self.status()
        state = status.get("print_stats", {}).get("state")
        if state == "error":
            self.open_panel("console", "Console")
        elif state == "paused" and (pause_needs_recovery(status) or self.fault):
            self.open_panel("simple_recover", "Fix filament")
        elif state in TERMINAL:
            self._screen.state_ready(wait=False)
        elif state in ACTIVE and self.pending is None:
            self.send("printer.print.resume" if state == "paused" else "printer.print.pause",
                      "printing" if state == "paused" else "paused")

    def resume_after_fix(self, widget):
        if self.pending is None and not self.fault and can_resume_recovered(self.status()):
            self.send("printer.print.resume", "printing")
        else:
            self._screen.show_popup_message("Fix the filament before resuming.", 2)

    def cool_down(self, widget):
        if can_prepare(self.status()):
            self._screen._confirm_send_action(None, "Turn off all heaters?", "printer.gcode.script",
                                              {"script": "TURN_OFF_HEATERS"})

    def choose_next(self, widget):
        if can_prepare(self.status()):
            self.open_panel("gcodes", "Print")

    def cancel_action(self, widget):
        if self.status().get("print_stats", {}).get("state") not in ACTIVE or self.pending is not None:
            return
        buttons = [{"name": "Keep printing", "response": Gtk.ResponseType.CANCEL, "style": "dialog-info"},
                   {"name": "Cancel print", "response": Gtk.ResponseType.OK, "style": "dialog-error"}]
        filename = PurePosixPath(self.status().get("print_stats", {}).get("filename") or "").name or "this print"
        dialog = self._gtk.Dialog("Cancel print", buttons, Gtk.Label(
            label=f"Stop {filename}?\nThis cannot be undone.", wrap=True, vexpand=True, valign=Gtk.Align.CENTER),
            self.cancel_confirmed)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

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
        recovery = state == "paused" and (pause_needs_recovery(status) or bool(self.fault))
        if recovery:
            mmu = status.get("mmu") or {}
            filament = selected_filament(mmu)
            lane = lane_name(filament["gate"]) if filament["gate"] is not None else "Lane unknown"
            spool = f"Spool {filament['spool_id']}" if filament["spool_id"] else "No spool assigned"
            reason = (mmu.get("reason_for_pause") or stats.get("message") or self.fault
                      or "Filament needs attention")
            short = reason.splitlines()[0].split(". ", 1)[0]
            if len(short) > 48:
                short = short[:45].rstrip() + "..."
            advice = ("Filament is ready. Check the nozzle, then resume." if can_resume_recovered(status)
                      else "Fix the filament before resuming.")
            self.text(self.banner, f"{lane}, {spool.lower()}: {short}\n{advice}")
            self.banner.set_tooltip_text(reason)
            self.banner.show()
        else:
            self.banner.set_tooltip_text(None)
        if self.pending:
            expected, sent = self.pending
            if state == expected or state in TERMINAL:
                self.pending = None
            elif time.monotonic() - sent > 30:
                self.command_failed("The printer has not confirmed the change. Check the printer.")
                return
        self.set_title("Waiting for printer" if self.pending else phase(status))
        filename = stats.get("filename") or ""
        self.text(self.file_label, PurePosixPath(filename).name or "Job filename unavailable")
        if filename != self.filename:
            self.filename = filename
            self.file_metadata = {}
            self.metadata_at = 0
            self.image.set_from_pixbuf(self.placeholder)
            self.thumb_asked = False
        # The file list can still be empty on the first update, so ask when the thumbnail is known, and once.
        if filename and not self.thumb_asked and self._files.has_thumbnail(filename):
            self.thumb_asked = True
            self.load_image_async(filename, 164, 150, callback=lambda pixbuf, name=filename: self.thumbnail(name, pixbuf))
        value = progress(status)
        self.bar.set(value, selected_filament(status.get("mmu") or {})["color"])
        self.text(self.percent, "--" if value is None else f"{value * 100:.0f}%")
        if filename and time.monotonic() - self.metadata_at >= 3:
            self.file_metadata = self._files.get_file_info(filename)
            self.metadata_at = time.monotonic()
        metadata = self.file_metadata
        message = status.get("display_status", {}).get("message") or ""
        self.text(self.eta, remaining(status, metadata)
                  if recovery else completion_hint(status) if state == "complete" else
                  "Print stopped. Check the plate before starting again." if state == "cancelled" else
                  "The log says why. Check the printer first." if state == "error" else
                  message if phase(status) in {"Heat soaking", "Preparing print"} and message != "T0"
                  and message else remaining(status, metadata))
        info = stats.get("info") or {}
        self.text(self.layer, f"Layer {info['current_layer']} of {info['total_layer']}"
                  if info.get("current_layer") is not None and info.get("total_layer") else "")
        self.primary.title_label.set_text("Fix filament" if recovery else "Resume" if state == "paused" else
                                          "See the log" if state == "error" else
                                          "Done" if state in TERMINAL else "Pause")
        self.primary.set_sensitive(self.pending is None and state in ACTIVE | TERMINAL)
        self.cancel.set_sensitive(self.pending is None and state in ACTIVE)
        self.cancel.set_visible(state in ACTIVE)
        self.resume_fixed.set_visible(recovery)
        self.resume_fixed.set_sensitive(self.pending is None and not self.fault and can_resume_recovered(status))
        self.next_print.set_visible(state in {"complete", "cancelled"})
        self.next_print.set_sensitive(can_prepare(status))
        self.file_label.set_visible(bool(filename) or state in ACTIVE | TERMINAL)
        preparing = phase(status) in {"Preparing print", "Heat soaking"}
        self.percent.set_visible(not preparing)
        heating = any(number((status.get(name) or {}).get("target")) for name in ("heater_bed", "extruder"))
        self.cool.set_visible(state in {"complete", "cancelled"} and heating)
        self.layer.set_visible(bool(self.layer.get_text()) and not preparing)
        # A pause keeps the same picture as the print, so the eye does not have to find things again.
        # The rail only redraws when a page opens; a print that starts or ends under this one must reach it too.
        if state != self.rail_state:
            self.rail_state = state
            self._screen.base_panel.update_action_bar()
        live = state in ACTIVE and not recovery
        self.adjust.set_visible(live)
        self.skip.set_visible(live and len(status.get("exclude_object", {}).get("objects") or []) > 1)
