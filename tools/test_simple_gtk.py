"""Run on the Pi with its existing KlipperScreen Python environment and DISPLAY."""
import copy
from importlib import import_module
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
STATUS = {
    "webhooks": {"state": "ready"}, "print_stats": {"state": "standby", "filename": "camera_mount.gcode",
        "print_duration": 1800, "info": {"current_layer": 19, "total_layer": 65}},
    "toolhead": {"extruder": "extruder"}, "extruder": {"temperature": 245, "target": 245},
    "heater_bed": {"temperature": 100, "target": 100}, "temperature_sensor chamber": {"temperature": 40},
    "virtual_sdcard": {"progress": 0.42}, "mmu": {"gate": 0, "gate_spool_id": [84],
        "gate_material": ["ABS"], "gate_filament_name": ["PolyLite ABS Teal"], "gate_vendor": ["Polymaker"],
        "gate_color": ["01acba"], "filament": "Loaded"}, "printer_guard": {"issues": []},
}


@unittest.skipUnless(sys.platform.startswith("linux"), "Native GTK validation runs on the Linux printer")
class NativeGtkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "klipperscreen"))
        cls.ks = Path.home() / "KlipperScreen"
        sys.path.append(str(cls.ks))
        import panels
        panels.__path__ = [str(ROOT / "klipperscreen/panels"), *panels.__path__]
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk
        cls.Gtk = Gtk
        if not Gtk.init_check([])[0]:
            raise RuntimeError("GTK display is unavailable")
        base = (cls.ks / "styles/base.css").read_text().replace("KS_FONT_SIZE", "18")
        cls.provider = Gtk.CssProvider()
        css = (ROOT / "klipperscreen/themes/Digital Spell/style.css").read_text()
        css += (ROOT / "klipperscreen/panels/simple_ui.css").read_text()
        errors = []
        cls.provider.connect("parsing-error", lambda provider, section, error: errors.append(str(error)))
        cls.provider.load_from_data((base + css).encode())
        if errors:
            raise RuntimeError(str(errors))
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), cls.provider,
                                                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

    def setUp(self):
        from ks_includes.config import KlipperScreenConfig
        from ks_includes.KlippyGtk import KlippyGtk
        self.screen = Mock()
        self.screen.width, self.screen.height = 800, 480
        self.screen.vertical_mode = False
        self.screen.theme = "Digital Spell"
        self.screen._config = KlipperScreenConfig(str(ROOT / "KlipperScreen.conf"), self.screen)
        self.screen.printer.data = copy.deepcopy(STATUS)
        self.screen.printer.spoolman = True
        self.screen.files.get_file_info.return_value = {"estimated_time": 3600}
        self.screen.files.has_thumbnail.return_value = False
        self.screen._ws.send_method.return_value = True
        self.screen.gtk = KlippyGtk(self.screen)
        self.screen.gtk.Dialog = Mock()
        self.screen.gtk.remove_dialog = Mock()
        self.addCleanup(self.screen.gtk._executor.shutdown)

    def panel(self, name):
        panel = import_module(f"panels.{name}").Panel(self.screen, None)
        panel.extra = {"mmu": copy.deepcopy(STATUS["mmu"]), "printer_guard": {"issues": []}}
        panel.render()
        return panel

    def render(self, panel, name):
        Gtk = self.Gtk
        window = Gtk.OffscreenWindow()
        window.set_size_request(800, 480)
        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title = Gtk.Label(label="Voron24 / Simple mode")
        title.set_size_request(-1, int(self.screen.gtk.titlebar_height))
        shell.pack_start(title, False, False, 0)
        row = Gtk.Box()
        bar = Gtk.Label(label="Back\n\nHome\n\nAdvanced\n\nAlerts")
        bar.set_size_request(self.screen.gtk.action_bar_width, -1)
        row.pack_start(bar, False, False, 0)
        row.pack_start(panel.content, True, True, 0)
        shell.pack_start(row, True, True, 0)
        window.add(shell)
        window.show_all()
        panel.render()
        while Gtk.events_pending():
            Gtk.main_iteration()
        pixbuf = window.get_pixbuf()
        self.assertEqual((pixbuf.get_width(), pixbuf.get_height()), (800, 480), name)
        minimum, natural = panel.content.get_preferred_height()
        self.assertLessEqual(minimum, self.screen.gtk.content_height, name)
        def check_controls(widget):
            if isinstance(widget, Gtk.Button) and widget.get_mapped():
                self.assertGreaterEqual(widget.get_allocated_width(), 44, name)
                self.assertGreaterEqual(widget.get_allocated_height(), 44, name)
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    check_controls(child)
        check_controls(panel.body)
        out = os.environ.get("SIMPLE_UI_PREVIEWS")
        if out:
            Path(out).mkdir(parents=True, exist_ok=True)
            pixbuf.savev(str(Path(out) / f"{name}.png"), "png", [], [])
        window.destroy()

    def test_actual_panels_fit_native_touchscreen(self):
        for name in ("simple_welcome", "simple_home", "simple_prepare", "simple_filament", "simple_settings"):
            with self.subTest(panel=name):
                self.render(self.panel(name), name)
        for state in ("printing", "paused", "complete"):
            with self.subTest(state=state):
                self.screen.printer.data["print_stats"]["state"] = state
                if state == "paused":
                    self.screen.printer.data["print_stats"]["message"] = (
                        "Filament runout. Check the selected lane, replace the spool and use Advanced controls if needed.")
                panel = self.panel("simple_job")
                self.render(panel, f"simple_job_{state}")
                if state == "complete":
                    self.assertFalse(panel.cancel.get_visible())

    def test_home_opens_native_file_browser(self):
        self.screen.printer.data["print_stats"]["state"] = "complete"
        panel = self.panel("simple_home")
        self.assertEqual(panel.heading.get_text(), "Ready to print")
        panel.print_button.clicked()
        self.screen.show_panel.assert_called_once_with("gcodes", title="Print")
        self.screen._ws.send_method.assert_not_called()

    def test_prepare_rechecks_state_after_confirmation(self):
        panel = self.panel("simple_prepare")
        panel.confirm(None, "G28")
        self.screen.gtk.Dialog.assert_called_once()
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel.confirmed(Mock(), self.Gtk.ResponseType.OK, "G28")
        self.screen._send_action.assert_not_called()
        self.screen.show_popup_message.assert_called_once()

    def test_pause_and_resume_use_native_methods(self):
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel = self.panel("simple_job")
        panel.primary_action(None)
        self.screen._ws.send_method.assert_called_once_with("printer.print.pause", {}, panel.command_response)
        self.assertFalse(panel.primary.get_sensitive())
        self.screen.printer.data["print_stats"]["state"] = "paused"
        panel.render()
        self.assertIsNone(panel.pending)
        panel.primary_action(None)
        self.assertEqual(self.screen._ws.send_method.call_args.args[0], "printer.print.resume")

    def test_cancel_needs_confirmation_and_failure_is_visible(self):
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel = self.panel("simple_job")
        panel.cancel_action(None)
        self.screen._ws.send_method.assert_not_called()
        panel.cancel_confirmed(Mock(), self.Gtk.ResponseType.CANCEL)
        self.screen._ws.send_method.assert_not_called()
        panel.cancel_confirmed(Mock(), self.Gtk.ResponseType.OK)
        self.assertEqual(self.screen._ws.send_method.call_args.args[0], "printer.print.cancel")
        panel.command_response({"error": {"message": "Printer disconnected"}})
        self.assertIsNone(panel.pending)
        self.screen.show_popup_message.assert_called_once_with("Printer disconnected", 3)

    def test_filament_data_failure_is_not_success_shaped(self):
        panel = self.panel("simple_home")
        panel.received({"error": {"message": "Disconnected"}})
        self.assertTrue(panel.banner.get_visible())
        self.assertEqual(panel.filament_name.get_text(), "No lane selected")

    def test_native_theme_switch_persists_selection(self):
        panel = self.panel("simple_settings")
        combo = Mock()
        combo.get_active_id.return_value = "Green Fusion"
        self.screen._config.set = Mock()
        self.screen._config.save_user_config_options = Mock()
        panel.theme_changed(combo)
        self.screen._config.set.assert_called_once_with("main", "theme", "Green Fusion")
        self.screen._config.save_user_config_options.assert_called_once()
        self.screen.change_theme.assert_called_once_with("Green Fusion")

    def test_black_filament_keeps_its_name_readable(self):
        panel = self.panel("simple_home")
        panel.extra["mmu"]["gate_color"] = ["000000"]
        panel.render()
        self.render(panel, "black_filament")
        self.assertEqual(panel.filament_color, "000000")
        foreground = panel.filament_name.get_style_context().get_color(self.Gtk.StateFlags.NORMAL)
        self.assertGreater(min(foreground.red, foreground.green, foreground.blue), 0.5)
        self.assertIn("Polymaker", panel.filament_name.get_text())


if __name__ == "__main__":
    unittest.main()
