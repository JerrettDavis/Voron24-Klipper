from gi.repository import Gtk

from panels.simple_core import SimplePanel


class Panel(SimplePanel):
    def __init__(self, screen, title, items=None):
        super().__init__(screen, "Welcome")
        self.body.pack_start(self.label("A simpler way to print", "simple-title"), False, False, 0)
        self.body.pack_start(self.label("Everyday tasks up front. Full control when you need it.", "simple-muted"),
                             False, False, 0)
        connection = Gtk.Box(spacing=8, homogeneous=True)
        self.connections = {}
        for name in ("Printer", "Spoolman"):
            badge = Gtk.Box(spacing=8)
            badge.get_style_context().add_class("simple-status")
            icon = self._gtk.Image("info", width=24, height=24)
            label = self.label("", "simple-muted")
            badge.pack_start(icon, False, False, 0)
            badge.pack_start(label, True, True, 0)
            self.connections[name] = (badge, icon, label)
            connection.pack_start(badge, True, True, 0)
        self.body.pack_start(connection, False, False, 0)
        for title, subtitle, icon in (
            ("1 / Choose a print", "Browse the files already uploaded from OrcaSlicer.", "printer"),
            ("2 / Check your filament", "See the actual BoxTurtle lane and Spoolman assignment.", "spool"),
            ("3 / Let the profile prepare", "Filament loads automatically; macros handle heating and heat soak.", "settings"),
        ):
            row = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER)
            row.pack_start(self._gtk.Image(icon, width=40, height=40), False, False, 0)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.pack_start(self.label(title, "simple-button-title"), False, False, 0)
            box.pack_start(self.label(subtitle, "simple-muted"), False, False, 0)
            row.pack_start(box, True, True, 0)
            self.body.pack_start(row, True, True, 0)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        actions.pack_start(self.button("Start simple mode", "", lambda button: screen.simple_ui.set_mode(
            "simple", onboarded=True), "simple-primary"), True, True, 0)
        actions.pack_start(self.button("Use advanced controls", "", lambda button: screen.simple_ui.set_mode("advanced")),
                           True, True, 0)
        self.body.pack_start(actions, False, False, 0)

    def render(self):
        super().render()
        connected = {"Printer": self.status().get("webhooks", {}).get("state") == "ready",
                     "Spoolman": bool(self._printer.spoolman)}
        for name, (badge, icon, label) in self.connections.items():
            online = connected[name]
            context = badge.get_style_context()
            context.remove_class("simple-ok" if not online else "simple-warning")
            context.add_class("simple-ok" if online else "simple-warning")
            icon.set_from_pixbuf(self._gtk.PixbufFromIcon("complete" if online else "warning", 24, 24))
            self.text(label, f"{name} connected" if online else f"{name} unavailable / Use Advanced")
