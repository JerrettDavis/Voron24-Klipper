from gi.repository import Gtk

from panels.simple_core import SimplePanel, inset


class Panel(SimplePanel):
    def __init__(self, screen, title):
        super().__init__(screen, title or "Appearance")
        self.body.pack_start(self.label("Accent", "simple-muted"), False, False, 0)
        self.theme = Gtk.ComboBoxText()
        choices = next(item["theme"]["options"] for item in self._config.get_configurable_options() if "theme" in item)
        for option in choices:
            self.theme.append(option["value"], option["name"])
        self.theme.set_active_id(self._config.get_main_config().get("theme", "z-bolt"))
        self.theme.connect("changed", self.theme_changed)
        self.body.pack_start(self.theme, False, False, 0)

        row = Gtk.Box(spacing=12)
        row.get_style_context().add_class("simple-panel")
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        words.pack_start(self.label("Animation", "simple-button-title"), False, False, 0)
        words.pack_start(self.label("Fades between pages and a gliding progress bar", "simple-muted"),
                         False, False, 0)
        row.pack_start(words, True, True, 0)
        self.animation = Gtk.Switch(valign=Gtk.Align.CENTER, active=screen.simple_ui.motion)
        self.animation.connect("notify::active", lambda switch, _: screen.simple_ui.set_motion(switch.get_active()))
        row.pack_start(self.animation, False, False, 0)
        inset(row)
        self.animation.set_margin_end(10)
        self.body.pack_start(row, False, False, 0)

        classic = self.button("Classic screen", "KlipperScreen's own menus. A button in the sidebar brings you back.",
                              lambda button: screen.simple_ui.set_mode("advanced"), icon="classic")
        self.body.pack_start(classic, False, False, 0)

    def theme_changed(self, combo):
        theme = combo.get_active_id()
        if theme:
            self._config.set("main", "theme", theme)
            self._config.save_user_config_options()
            self._screen.change_theme(theme)
