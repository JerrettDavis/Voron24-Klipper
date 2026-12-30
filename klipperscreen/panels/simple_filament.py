from gi.repository import Gtk

from panels.simple_core import SimplePanel
from panels.simple_state import can_prepare


class Panel(SimplePanel):
    def __init__(self, screen, title):
        super().__init__(screen, title or "Filament")
        self.body.pack_start(self.label("Filament", "simple-title"), False, False, 0)
        self.body.pack_start(self.filament_button("bt_filament"), True, True, 0)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        self.load = self.button("Manual load", "Choose a BoxTurtle lane",
                                lambda button: self.open_panel("bt_load", "Load filament"),
                                "simple-secondary", icon="load", icon_size=32)
        self.unload = self.button("Manual unload", "Return filament to its spool",
                                  lambda button: self.open_panel("bt_unload", "Unload filament"),
                                  "simple-secondary", icon="retract", icon_size=32)
        actions.pack_start(self.load, True, True, 0)
        actions.pack_start(self.unload, True, True, 0)
        self.body.pack_start(actions, False, False, 0)
        self.body.pack_start(self.button("Manage spools", "Assign Spoolman filaments to the physical lanes",
                                         lambda button: self.open_panel("bt_filament", "Manage spools"),
                                         "simple-primary", icon="spool"),
                             False, False, 0)
        self.note = self.label("", "simple-muted", wrap=True)
        self.body.pack_start(self.note, False, False, 0)

    def render(self):
        super().render()
        status = self.status()
        mmu = status.get("mmu") or {}
        idle = can_prepare(status) and mmu.get("action") == "Idle" and not mmu.get("operation")
        self.load.set_sensitive(idle)
        self.unload.set_sensitive(idle)
        self.text(self.note, "Print profiles load filament automatically. Manual controls are optional." if idle else
                  "Manual movement is unavailable during prints or filament operations." if mmu.get("action") else
                  "Filament status unavailable. Check Advanced controls.")
