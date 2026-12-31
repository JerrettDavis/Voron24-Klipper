from gi.repository import Gtk

from panels.simple_core import SimplePanel


class Panel(SimplePanel):
    """Shown once: what is where, and whether the two things the screen depends on are connected."""

    def __init__(self, screen, title, items=None):
        super().__init__(screen, "Welcome")
        intro = self.label("Where things are", "simple-state")
        self.body.pack_start(intro, False, False, 0)
        for name, detail, icon in (
            ("Home", "Print the latest file, watch temperatures, see your lanes", "main"),
            ("Control and Filament", "Motion, heat and the twelve BoxTurtle lanes", "control"),
            ("More", "Calibration, system and settings", "more"),
        ):
            row = Gtk.Box(spacing=16)
            row.pack_start(self._gtk.Image(icon, width=32, height=32), False, False, 0)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.pack_start(self.label(name, "simple-button-title"), False, False, 0)
            box.pack_start(self.label(detail, "simple-muted"), False, False, 0)
            row.pack_start(box, True, True, 0)
            self.body.pack_start(row, True, True, 0)
        self.connections = {}
        for name in ("Printer", "Spoolman"):
            self.connections[name] = self.label("", "simple-ok")
            self.body.pack_start(self.connections[name], False, False, 0)
        start = self.button("Get started", "", lambda button: screen.simple_ui.set_mode("simple", onboarded=True),
                            "simple-primary")
        start.set_size_request(-1, 56)
        self.body.pack_start(start, False, False, 0)

    def render(self):
        super().render()
        connected = {"Printer": self.status().get("webhooks", {}).get("state") == "ready",
                     "Spoolman": bool(self._printer.spoolman)}
        for name, label in self.connections.items():
            online = connected[name]
            context = label.get_style_context()
            context.remove_class("simple-ok" if not online else "simple-warn")
            context.add_class("simple-ok" if online else "simple-warn")
            self.text(label, f"{name} connected" if online else f"{name} not connected")
