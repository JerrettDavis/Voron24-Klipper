from gi.repository import Gtk

from panels.simple_core import SimplePanel
from panels.simple_state import can_prepare


class Panel(SimplePanel):
    def __init__(self, screen, title):
        super().__init__(screen, title or "Prepare")
        self.body.pack_start(self.label("Prepare the printer", "simple-title"), False, False, 0)
        self.body.pack_start(self.temperatures("temperature"), False, False, 0)
        self.actions = []
        for title, subtitle, command in (
            ("Warm ABS bed", "100 C bed only; the print handles nozzle heating and heat soak",
             "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=100"),
            ("Home axes", "Clear the build plate before the printer moves", "G28"),
            ("Cool down", "Turn off all heaters", "TURN_OFF_HEATERS"),
        ):
            button = self.button(title, subtitle, lambda widget, script=command: self.confirm(widget, script))
            self.actions.append(button)
            self.body.pack_start(button, True, True, 0)
        self.note = self.label("", "simple-muted")
        self.body.pack_start(self.note, False, False, 0)

    def confirm(self, widget, command):
        if not can_prepare(self.status()):
            self._screen.show_popup_message("Preparation controls are unavailable during a print or printer fault.", 2)
            return
        buttons = [{"name": "Continue", "response": Gtk.ResponseType.OK, "style": "dialog-info"},
                   {"name": "Go back", "response": Gtk.ResponseType.CANCEL, "style": "dialog-info"}]
        message = ("Clear the build plate. Home all axes?" if command == "G28" else
                   "Warm the bed to 100 C for ABS?" if "TARGET=100" in command else "Turn off all heaters?")
        self._gtk.Dialog("Prepare", buttons, Gtk.Label(label=message, wrap=True), self.confirmed, command)

    def confirmed(self, dialog, response, command):
        self._gtk.remove_dialog(dialog)
        if response != Gtk.ResponseType.OK:
            return
        if not can_prepare(self.status()):
            self._screen.show_popup_message("The printer is no longer idle. No preparation command was sent.", 2)
            return
        self._screen._send_action(None, "printer.gcode.script", {"script": command})

    def render(self):
        super().render()
        idle = can_prepare(self.status())
        for button in self.actions:
            button.set_sensitive(idle)
        self.text(self.note, "Preparation controls are unavailable while printing." if not idle
                  else "No axes move and no heaters turn on without your confirmation.")
