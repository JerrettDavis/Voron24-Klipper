from gi.repository import Gtk

from panels.simple_core import SimplePanel
from panels.simple_state import can_prepare, phase


class Panel(SimplePanel):
    def __init__(self, screen, title, items=None):
        super().__init__(screen, title or "Home")
        self.heading = self.label("Ready to print", "simple-title")
        self.body.pack_start(self.heading, False, False, 0)
        self.body.pack_start(self.temperatures(), False, False, 0)
        tasks = Gtk.Box(spacing=8, homogeneous=True)
        self.print_button = self.button("Print", "Choose a file from the printer",
                                       lambda button: self.open_panel("gcodes", "Print"), "simple-primary")
        tasks.pack_start(self.print_button, True, True, 0)
        tasks.pack_start(self.filament_button(), True, True, 0)
        self.body.pack_start(tasks, True, True, 0)
        secondary = Gtk.Box(spacing=8, homogeneous=True)
        secondary.pack_start(self.button("Prepare", "Warm the bed / home / cool down",
                                         lambda button: self.open_panel("simple_prepare", "Prepare")), True, True, 0)
        secondary.pack_start(self.button("Settings", "Appearance and touchscreen mode",
                                         lambda button: self.open_panel("simple_settings", "Settings")), True, True, 0)
        self.body.pack_start(secondary, False, False, 0)
        self.body.pack_start(self.label("Your print profile handles heating, heat soak and calibration.",
                                       "simple-muted"), False, False, 0)

    def render(self):
        super().render()
        status = self.status()
        self.text(self.heading, "Ready to print" if can_prepare(status) else phase(status))
        self.print_button.set_sensitive(can_prepare(status))
