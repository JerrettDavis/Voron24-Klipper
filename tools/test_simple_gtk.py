"""Run on the Pi with its existing KlipperScreen Python environment and DISPLAY."""
import copy
from importlib import import_module
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
STATUS = {
    "webhooks": {"state": "ready"}, "print_stats": {"state": "standby", "filename": "camera_mount.gcode",
        "print_duration": 1800, "info": {"current_layer": 19, "total_layer": 65}},
    "toolhead": {"extruder": "extruder"}, "extruder": {"temperature": 245, "target": 245},
    "heater_bed": {"temperature": 100, "target": 100}, "temperature_sensor chamber": {"temperature": 40},
    "virtual_sdcard": {"progress": 0.42}, "mmu": {"gate": 0, "gate_spool_id": [84],
        "gate_material": ["ABS"], "gate_filament_name": ["PolyLite ABS Teal"], "gate_vendor": ["Polymaker"],
        "gate_color": ["01acba"], "gate_status": [2], "filament": "Loaded",
        "action": "Idle", "operation": ""}, "printer_guard": {"issues": []},
}


@unittest.skipUnless(sys.platform.startswith("linux"), "Native GTK validation runs on the Linux printer")
class NativeGtkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "klipperscreen"))
        cls.ks = Path.home() / "KlipperScreen"
        sys.path.append(str(cls.ks))
        import panels
        panels.__path__ = [str(ROOT / "klipperscreen/panels"), str(cls.ks / "panels"), *panels.__path__]
        import addons
        addons.__path__ = [str(ROOT / "klipperscreen/addons"), str(cls.ks / "addons"), *addons.__path__]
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
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.screen.width, self.screen.height = 800, 480
        self.screen.vertical_mode = False
        self.screen.theme = "Digital Spell"
        self.screen._config = KlipperScreenConfig(str(ROOT / "KlipperScreen.conf"), self.screen)
        self.screen.printer.data = copy.deepcopy(STATUS)
        self.screen.printer.spoolman = True
        self.screen.printer.active_spool = None
        self.screen.printer.get_stat.return_value = {}
        self.screen.printer.get_printer_status_data.return_value = {}
        self.screen.state.initialized = True
        self.screen.state.connected = True
        self.screen.state.printer_name = "Voron24"
        self.screen.files.get_file_info.return_value = {"estimated_time": 3600}
        self.screen.files.has_thumbnail.return_value = False
        self.screen._ws.send_method.return_value = True
        self.screen.gtk = KlippyGtk(self.screen)
        images = Path(self.directory.name) / "images"
        images.mkdir()
        for source in (ROOT / "klipperscreen/themes/Digital Spell/images").iterdir():
            (images / source.name).symlink_to(source)
        for source in (self.ks / "styles/z-bolt/images").iterdir():
            if not (images / source.name).exists():
                (images / source.name).symlink_to(source)
        self.screen.gtk.themedir = str(images)
        self.screen.gtk.Dialog = Mock()
        self.screen.gtk.remove_dialog = Mock()
        self.addCleanup(self.screen.gtk._executor.shutdown)

    def panel(self, name):
        panel = import_module(f"panels.{name}").Panel(self.screen, None)
        panel.extra = {"mmu": copy.deepcopy(STATUS["mmu"]), "printer_guard": {"issues": []}}
        panel.render()
        return panel

    def render(self, panel, name, verify=None):
        Gtk = self.Gtk
        window = Gtk.OffscreenWindow()
        self.addCleanup(window.destroy)
        window.set_size_request(800, 480)
        from panels.base_panel import BasePanel
        from addons.simple_ui import init
        self.screen._cur_panels = (["job_status"] if name.startswith("simple_job") else
                                   ["main_menu"] if name.startswith("simple_home") or
                                   name in {"simple_welcome", "black_filament"} else
                                   ["main_menu", name])
        state = self.screen.printer.data["print_stats"]["state"]
        self.screen.printer.state = state if state in {"printing", "paused"} else "ready"
        self.screen.base_panel = BasePanel(self.screen)
        with patch("addons.simple_ui.Path.home", return_value=Path(self.directory.name)):
            init(self.screen)
        self.screen.base_panel.add_content(panel)
        window.add(self.screen.base_panel.main_grid)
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
                self.assertGreaterEqual(widget.get_allocated_width(), 48, name)
                self.assertGreaterEqual(widget.get_allocated_height(), 48, name)
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    check_controls(child)
        check_controls(panel.body)
        check_controls(self.screen.base_panel.action_bar)
        for button in self.screen.base_panel.action_bar.get_children():
            if button.get_mapped():
                self.assertLessEqual(button.get_allocated_height(), 96, f"{name}: compact Simple rail")
        out = os.environ.get("SIMPLE_UI_PREVIEWS")
        if out:
            Path(out).mkdir(parents=True, exist_ok=True)
            pixbuf.savev(str(Path(out) / f"{name}.png"), "png", [], [])
        if verify:
            verify(self.screen.base_panel)
        window.destroy()

    def test_actual_panels_fit_native_touchscreen(self):
        for name in ("simple_welcome", "simple_home", "simple_prepare", "simple_filament", "simple_settings"):
            with self.subTest(panel=name):
                self.render(self.panel(name), name)
        for state in ("printing", "paused", "complete", "cancelled", "error"):
            with self.subTest(state=state):
                self.screen.printer.data["print_stats"]["state"] = state
                if state == "paused":
                    self.screen.printer.data["print_stats"]["message"] = (
                        "Filament runout. Check the selected lane, replace the spool and use Advanced controls if needed.")
                    self.screen.printer.data["mmu"].update(is_locked=True, runout=True)
                panel = self.panel("simple_job")
                self.render(panel, f"simple_job_{state}")
                if state == "complete":
                    self.assertFalse(panel.cancel.get_visible())
        self.screen.printer.data["print_stats"].update(state="printing", info={"current_layer": 0, "total_layer": 65})
        self.screen.printer.data["display_status"] = {
            "message": "Heatsoak / Waiting for the chamber to reach 40 C before calibration and filament loading."}
        panel = self.panel("simple_job")
        def verify_preparation(base):
            self.assertFalse(panel.percent.get_visible())
            self.assertFalse(panel.layer.get_visible())
        self.render(panel, "simple_job_heatsoak", verify_preparation)

    def test_home_opens_native_file_browser(self):
        self.screen.printer.data["print_stats"]["state"] = "complete"
        panel = self.panel("simple_home")
        self.assertEqual(panel.heading.get_text(), "Printer ready")
        panel.print_button.clicked()
        self.screen.show_panel.assert_called_once_with("gcodes", title="Print")
        self.screen._ws.send_method.assert_not_called()

    def test_empty_nozzle_is_explained_without_blocking_native_file_selection(self):
        panel = self.panel("simple_home")
        panel.extra["mmu"]["filament"] = "Unloaded"
        panel.render()
        self.assertEqual(panel.filament_nozzle.get_text(), "Nozzle empty / Loads at print start")
        self.assertNotIn("Not loaded", panel.filament_details.get_text())
        self.assertTrue(panel.print_button.get_sensitive())

    def test_manual_filament_movement_is_disabled_during_an_operation(self):
        panel = self.panel("simple_filament")
        panel.extra["mmu"]["operation"] = "loading"
        panel.render()
        self.assertFalse(panel.load.get_sensitive())
        self.assertFalse(panel.unload.get_sensitive())
        self.screen._ws.send_method.assert_not_called()

    def test_completed_next_print_uses_native_browser_and_rechecks_state(self):
        self.screen.printer.data["print_stats"]["state"] = "complete"
        panel = self.panel("simple_job")
        self.assertTrue(panel.next_print.get_visible())
        panel.choose_next(None)
        self.screen.show_panel.assert_called_once_with("gcodes", title="Print")
        self.screen.show_panel.reset_mock()
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel.choose_next(None)
        self.screen.show_panel.assert_not_called()
        self.screen._ws.send_method.assert_not_called()

    def test_failed_print_routes_to_advanced_recovery_without_commands(self):
        self.screen.printer.data["print_stats"]["state"] = "error"
        panel = self.panel("simple_job")
        with patch.object(self.screen.simple_ui, "set_mode") as mode:
            panel.primary_action(None)
            mode.assert_called_once_with("advanced")
        self.screen.state_ready.assert_not_called()
        self.screen._ws.send_method.assert_not_called()

    def test_simple_rail_hides_unavailable_navigation_and_restores_native_packing(self):
        panel = self.panel("simple_home")
        def verify(base):
            self.assertFalse(base.control["back"].get_visible())
            self.assertFalse(base.control["home"].get_visible())
            self.assertEqual(base.action_bar.query_child_packing(base.control["shutdown"])[3], self.Gtk.PackType.END)
            self.assertFalse(base.control["shutdown"].get_vexpand())
            navigation = self.screen.simple_ui.navigation
            self.assertEqual([button.get_label() for button in navigation.values()],
                             ["Home", "Machine", "Files", "Filament", "Settings", "Advanced"])
            self.assertTrue(navigation["home"].get_active())
            self.assertFalse(self.screen.simple_ui.button.get_visible())
            navigation["settings"].set_state_flags(self.Gtk.StateFlags.PRELIGHT, False)
            inactive = navigation["settings"].get_style_context()
            self.assertEqual(inactive.get_property("border-left-color",
                                                  navigation["settings"].get_state_flags()).alpha, 0)
            navigation["settings"].unset_state_flags(self.Gtk.StateFlags.PRELIGHT)
            positions = {view: button.get_allocation().y for view, button in navigation.items()}
            self.screen._cur_panels = ["main_menu", "simple_filament", "bt_lanes"]
            base.update_action_bar()
            while self.Gtk.events_pending():
                self.Gtk.main_iteration()
            self.assertTrue(base.control["back"].get_visible())
            self.assertFalse(base.control["home"].get_visible())
            self.assertTrue(navigation["filament"].get_active())
            self.assertEqual(positions, {view: button.get_allocation().y for view, button in navigation.items()})
            self.assertLessEqual(base.action_bar.get_preferred_height()[0], 480)
            self.screen._ws.send_method.assert_not_called()
            self.screen.simple_ui.mode = "advanced"
            base.update_action_bar()
            self.assertTrue(self.screen.simple_ui.button.get_visible())
            self.assertTrue(all(not button.get_visible() for button in navigation.values()))
            self.assertTrue(base.control["back"].get_visible())
            self.assertTrue(base.control["home"].get_visible())
            self.assertEqual(base.action_bar.query_child_packing(base.control["shutdown"])[3], self.Gtk.PackType.START)
            self.assertTrue(base.control["shutdown"].get_vexpand())
        self.render(panel, "simple_home_navigation", verify)

    def test_sidebar_clicks_and_theme_reload_use_native_apis(self):
        panel = self.panel("simple_home")
        def verify(base):
            navigation = self.screen.simple_ui.navigation
            navigation["files"].clicked()
            self.screen.show_panel.assert_called_once_with("gcodes", title="Files")
            self.screen._ws.send_method.assert_not_called()
            base.reload_icons()
            self.assertIsNotNone(navigation["home"].get_image().get_pixbuf())
            with patch.object(self.screen.simple_ui, "set_mode", return_value=False):
                navigation["advanced"].clicked()
            self.assertTrue(navigation["home"].get_active())
            self.assertFalse(navigation["advanced"].get_active())
        self.render(panel, "sidebar_navigation", verify)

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
        self.assertIn("camera_mount.gcode", self.screen.gtk.Dialog.call_args.args[2].get_text())
        self.assertEqual(self.screen.gtk.Dialog.call_args.args[1][0]["name"], "Keep printing")
        self.screen.gtk.Dialog.return_value.set_default_response.assert_called_once_with(self.Gtk.ResponseType.CANCEL)
        panel.cancel_confirmed(Mock(), self.Gtk.ResponseType.CANCEL)
        self.screen._ws.send_method.assert_not_called()
        panel.cancel_confirmed(Mock(), self.Gtk.ResponseType.OK)
        self.assertEqual(self.screen._ws.send_method.call_args.args[0], "printer.print.cancel")
        panel.command_response({"error": {"message": "Printer disconnected"}})
        self.assertIsNone(panel.pending)
        self.screen.show_popup_message.assert_called_once_with("Printer disconnected", 3)

    def test_native_cancel_dialog_names_job_and_defaults_to_keep_printing(self):
        from ks_includes.KlippyGtk import KlippyGtk
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel = self.panel("simple_job")
        parent = self.Gtk.OffscreenWindow()
        self.addCleanup(parent.destroy)
        parent.windowed, parent.show_cursor = True, True
        parent.screensaver, parent.lock_screen, parent.dialogs = Mock(), Mock(), []
        self.screen.gtk.screen = parent
        self.screen.gtk.set_cursor = Mock()
        self.screen.gtk.Dialog = KlippyGtk.Dialog.__get__(self.screen.gtk, KlippyGtk)
        # Never map a test dialog over the printer's real application.
        with patch.object(self.Gtk.Dialog, "show_all"):
            panel.cancel_action(None)
        dialog = parent.dialogs[0]
        self.addCleanup(dialog.destroy)
        keep = dialog.get_widget_for_response(self.Gtk.ResponseType.CANCEL)
        self.assertEqual(dialog.get_default_widget(), keep)
        area = dialog.get_content_area()
        area.get_parent().remove(area)
        preview = self.Gtk.OffscreenWindow()
        self.addCleanup(preview.destroy)
        preview.set_size_request(800, 480)
        preview.get_style_context().add_class("dialog")
        preview.add(area)
        preview.set_default(keep)
        preview.show_all()
        keep.grab_focus()
        while self.Gtk.events_pending():
            self.Gtk.main_iteration()
        pixbuf = preview.get_pixbuf()
        self.assertEqual((pixbuf.get_width(), pixbuf.get_height()), (800, 480))
        out = os.environ.get("SIMPLE_UI_PREVIEWS")
        if out:
            pixbuf.savev(str(Path(out) / "cancel-confirmation.png"), "png", [], [])
        dialog.response(self.Gtk.ResponseType.CANCEL)
        self.screen._ws.send_method.assert_not_called()

    def test_fault_pause_keeps_context_and_requires_recovery_before_secondary_resume(self):
        self.screen.printer.data["print_stats"].update(state="paused", message="Filament runout")
        panel = self.panel("simple_job")
        panel.extra["mmu"].update(is_locked=True, runout=True)
        panel.render()
        def verify(base):
            self.assertTrue(panel.file_label.get_visible())
            self.assertTrue(panel.layer.get_visible())
            self.assertIn("Bottom 1 / Spool 84", panel.banner.get_text())
        self.render(panel, "simple_job_recovery", verify)
        with patch.object(self.screen.simple_ui, "set_mode") as mode:
            panel.primary_action(None)
            mode.assert_called_once_with("advanced")
        self.screen._ws.send_method.assert_not_called()
        panel.resume_after_fix(None)
        self.screen._ws.send_method.assert_not_called()
        panel.extra["mmu"].update(is_locked=False, runout=False)
        panel.resume_after_fix(None)
        self.assertEqual(self.screen._ws.send_method.call_args.args[0], "printer.print.resume")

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
