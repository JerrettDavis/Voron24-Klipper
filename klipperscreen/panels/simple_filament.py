from gi.repository import Gtk

from panels.simple_core import SimplePanel
from panels.simple_state import can_prepare


class Panel(SimplePanel):
    def __init__(self, screen, title):
        super().__init__(screen, title or "Filament")
        self.body.pack_start(self.label("Filament", "simple-title"), False, False, 0)
        self.body.pack_start(self.filament_button("bt_filament"), True, True, 0)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        self.load = self.button("Load", "Choose a BoxTurtle lane",
                                lambda button: self.open_panel("bt_load", "Load filament"))
        self.unload = self.button("Unload", "Return filament to its spool",
                                  lambda button: self.open_panel("bt_unload", "Unload filament"))
        actions.pack_start(self.load, True, True, 0)
        actions.pack_start(self.unload, True, True, 0)
        self.body.pack_start(actions, False, False, 0)
        self.body.pack_start(self.button("Manage spools", "Assign Spoolman filaments to the physical lanes",
                                         lambda button: self.open_panel("bt_filament", "Manage spools")),
                             False, False, 0)
        self.note = self.label("", "simple-muted", wrap=True)
        self.body.pack_start(self.note, False, False, 0)

    def render(self):
        super().render()
        idle = can_prepare(self.status())
        self.load.set_sensitive(idle)
        self.unload.set_sensitive(idle)
        self.text(self.note, "Load and unload are available when the printer is idle." if not idle
                  else "Spool colours and materials come from Spoolman, not the screen theme.")
