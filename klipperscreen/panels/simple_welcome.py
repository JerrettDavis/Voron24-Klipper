from gi.repository import Gtk

from panels.simple_core import SimplePanel


class Panel(SimplePanel):
    def __init__(self, screen, title, items=None):
        super().__init__(screen, "Welcome")
        self.body.pack_start(self.label("A simpler way to print", "simple-title"), False, False, 0)
        self.body.pack_start(self.label("Everyday tasks up front. Full control when you need it.", "simple-muted"),
                             False, False, 0)
        self.checks = self.label("", wrap=True)
        self.body.pack_start(self.checks, False, False, 0)
        for title, subtitle in (
            ("1 / Choose a print", "Browse the files already uploaded from OrcaSlicer."),
            ("2 / Check your filament", "See the actual BoxTurtle lane and Spoolman assignment."),
            ("3 / Let the profile prepare", "Your macros handle heating, heat soak and calibration."),
        ):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.pack_start(self.label(title, "simple-button-title"), False, False, 0)
            box.pack_start(self.label(subtitle, "simple-muted"), False, False, 0)
            self.body.pack_start(box, True, True, 0)
        actions = Gtk.Box(spacing=8, homogeneous=True)
        actions.pack_start(self.button("Get started", "", lambda button: screen.simple_ui.set_mode(
            "simple", onboarded=True), "simple-primary"), True, True, 0)
        actions.pack_start(self.button("Advanced instead", "", lambda button: screen.simple_ui.set_mode("advanced")),
                           True, True, 0)
        self.body.pack_start(actions, False, False, 0)

    def render(self):
        super().render()
        online = self.status().get("webhooks", {}).get("state") == "ready"
        spoolman = bool(self._printer.spoolman)
        self.text(self.checks, ("Printer connected" if online else "Waiting for printer") + " / " +
                  ("Spoolman connected" if spoolman else "Spoolman unavailable; check Advanced controls"))
