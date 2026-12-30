from gi.repository import Gtk

from panels.simple_core import SimplePanel
from panels.simple_state import can_prepare, phase


class Panel(SimplePanel):
    def __init__(self, screen, title, items=None):
        super().__init__(screen, title or "Home")
        self.heading = self.label("Printer ready", "simple-title")
        self.body.pack_start(self.heading, False, False, 0)
        self.body.pack_start(self.temperatures(), False, False, 0)
        tasks = Gtk.Box(spacing=8, homogeneous=True)
        self.print_button = self.button("Print", "Browse uploaded files",
                                       lambda button: self.open_panel("gcodes", "Print"), "simple-primary",
                                       icon="printer", icon_size=64)
        tasks.pack_start(self.print_button, True, True, 0)
        tasks.pack_start(self.filament_button(), True, True, 0)
        self.body.pack_start(tasks, True, True, 0)
        secondary = Gtk.Box(spacing=8, homogeneous=True)
        secondary.pack_start(self.button("Prepare", "Optional manual controls",
                                         lambda button: self.open_panel("simple_prepare", "Prepare"),
                                         "simple-secondary", icon="bed", icon_size=32), True, True, 0)
        secondary.pack_start(self.button("Settings", "Appearance and preferences",
                                         lambda button: self.open_panel("simple_settings", "Settings"),
                                         "simple-secondary", icon="settings", icon_size=32), True, True, 0)
        self.body.pack_start(secondary, False, False, 0)
        self.body.pack_start(self.label("Orca profiles handle filament loading, heating and heat soak.",
                                       "simple-muted"), False, False, 0)

    def render(self):
        super().render()
        status = self.status()
        self.text(self.heading, "Check printer" if self.banner.get_visible() else
                  "Printer ready" if can_prepare(status) else phase(status))
        self.print_button.set_sensitive(can_prepare(status))
