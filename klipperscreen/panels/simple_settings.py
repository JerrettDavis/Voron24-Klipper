from gi.repository import Gtk

from panels.simple_core import SimplePanel


class Panel(SimplePanel):
    def __init__(self, screen, title):
        super().__init__(screen, title or "Settings")
        self.body.pack_start(self.label("Make it yours", "simple-title"), False, False, 0)
        self.body.pack_start(self.label("Everyday printing, filament and preparation. Detailed controls stay one tap away.",
                                       "simple-muted", True), False, False, 0)
        self.body.pack_start(self.button("Open advanced mode", "Full native KlipperScreen, including tuning and diagnostics",
                                         lambda button: screen.simple_ui.set_mode("advanced")),
                             True, True, 0)
        self.body.pack_start(self.label("Appearance", "simple-button-title"), False, False, 0)
        self.theme = Gtk.ComboBoxText()
        choices = next(item["theme"]["options"] for item in self._config.get_configurable_options() if "theme" in item)
        for option in choices:
            self.theme.append(option["value"], option["name"])
        self.theme.set_active_id(self._config.get_main_config().get("theme", "z-bolt"))
        self.theme.connect("changed", self.theme_changed)
        self.body.pack_start(self.theme, False, False, 0)
        self.body.pack_start(self.label("Themes also work in advanced mode. Stock Z-bolt remains available.",
                                       "simple-muted", True), False, False, 0)
        self.body.pack_start(self.button("All settings", "Language, screen, networking and system preferences",
                                         lambda button: self.open_panel("settings", "All settings")),
                             True, True, 0)

    def theme_changed(self, combo):
        theme = combo.get_active_id()
        if theme:
            self._config.set("main", "theme", theme)
            self._config.save_user_config_options()
            self._screen.change_theme(theme)
