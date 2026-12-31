from gi.repository import Gtk

from panels.simple_hub import CONTROL, HubPanel
from panels.simple_state import can_prepare

ACTIONS = (
    ("Warm bed for ABS", "SET_HEATER_TEMPERATURE HEATER=heater_bed TARGET=100", "Warm the bed to 100 °C for ABS?"),
    ("Home all axes", "G28", "Clear the build plate. Home all axes?"),
    ("Cool down", "TURN_OFF_HEATERS", "Turn off all heaters?"),
)


class Panel(HubPanel):
    groups = CONTROL

    def __init__(self, screen, title):
        super().__init__(screen, title or "Control")
        row = Gtk.Box()
        self.actions = []
        for name, command, _ in ACTIONS:
            button = self.button(name, "", lambda widget, script=command: self.confirm(widget, script))
            button.set_size_request(-1, 56)
            self.actions.append(button)
            row.pack_start(button, True, True, 0)
        self.body.pack_start(row, False, False, 0)
        self.note = self.label("", "simple-muted")
        self.note.set_no_show_all(True)
        self.body.pack_start(self.note, False, False, 0)

    def confirm(self, widget, command):
        if not can_prepare(self.status()):
            self._screen.show_popup_message("Preparation controls are unavailable during a print or printer fault.", 2)
            return
        buttons = [{"name": "Go back", "response": Gtk.ResponseType.CANCEL, "style": "dialog-secondary"},
                   {"name": "Continue", "response": Gtk.ResponseType.OK, "style": "dialog-primary"}]
        message = next(question for _, script, question in ACTIONS if script == command)
        self._gtk.Dialog("Control", buttons, Gtk.Label(label=message, wrap=True), self.confirmed, command)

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
        self.text(self.note, "" if idle else "Heating and homing shortcuts return when the printer is idle.")
        self.note.set_visible(not idle)
