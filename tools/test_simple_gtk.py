"""Run on the Pi with its existing KlipperScreen Python environment and DISPLAY."""
import copy
from importlib import import_module
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
STATUS = {
    "webhooks": {"state": "ready"}, "print_stats": {"state": "standby", "filename": "camera_mount.gcode",
        "print_duration": 1800, "info": {"current_layer": 19, "total_layer": 65}},
    "toolhead": {"extruder": "extruder"}, "extruder": {"temperature": 245, "target": 245},
    "heater_bed": {"temperature": 100, "target": 100}, "temperature_sensor chamber": {"temperature": 40},
    "virtual_sdcard": {"progress": 0.42}, "mmu": {"gate": 0, "num_gates": 12,
        "gate_spool_id": [84, 12, 7, -1, 31, 32, -1, 9, 40, -1, 41, 42],
        "gate_material": ["ABS", "ABS", "PLA", "", "PETG", "PLA", "", "TPU", "ABS", "", "PLA", "ASA"],
        "gate_filament_name": ["PolyLite ABS Teal", "Black", "Cold White", "", "Signal Orange", "Galaxy Purple", "",
                               "Flexible 95A Natural Long Name", "Red", "", "Sunflower", "Grey"],
        "gate_vendor": ["Polymaker"] * 12,
        "gate_color": ["01acba", "000000", "f4f4f4", "", "e8741a", "5b3a8e", "", "d9d2b8", "c22f2f", "", "e6b800",
                       "808080"],
        "gate_status": [2, 2, 2, 0, 1, 2, 0, 2, 2, 0, 2, 1], "filament": "Loaded",
        "action": "Idle", "operation": ""}, "printer_guard": {"issues": []},
}
THEME = os.environ.get("SIMPLE_UI_THEME", "Digital Spell")
KS = Path(os.environ.get("KS_DIR", Path.home() / "KlipperScreen"))
FILES = {
    "camera_mount.gcode": {"modified": 200, "estimated_time": 3600, "filament_type": "ABS"},
    "Swoop-8mm-M5_ABS_41m.gcode": {"modified": 300, "estimated_time": 2460, "filament_type": "ABS;ABS"},
    "jdh_emblem_2color_ABS.gcode": {"modified": 100, "estimated_time": 5400, "filament_type": "ABS"},
}


def history(device, section=False, results=0):
    """Ten minutes of a warm-up, shaped like the real store."""
    ends = {"extruder": (24, 245), "heater_bed": (24, 100), "temperature_sensor chamber": (22, 40)}
    if device not in ends or section == "targets" and device.startswith("temperature_sensor"):
        return False
    start, end = ends[device]
    if section == "targets":
        return [0] * 150 + [end] * 450
    return [start + (end - start) * (0 if i < 150 else 1 - math.exp(-(i - 150) / 90)) for i in range(600)]


@unittest.skipUnless(sys.platform.startswith("linux"), "Native GTK validation runs on the Linux printer")
class NativeGtkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "klipperscreen"))
        cls.ks = KS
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
        own = ROOT / f"klipperscreen/themes/{THEME}/style.css"
        css = own.read_text() if own.exists() else (cls.ks / f"styles/{THEME}/style.css").read_text()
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
        self.screen.theme = THEME
        self.screen._config = KlipperScreenConfig(str(ROOT / "KlipperScreen.conf"), self.screen)
        self.screen.printer.data = copy.deepcopy(STATUS)
        self.screen.printer.spoolman = True
        self.screen.printer.active_spool = None
        self.screen.printer.get_stat.return_value = {}
        self.screen.state.initialized = True
        self.screen.state.connected = True
        self.screen.state.printer_name = "Voron24"
        self.screen.files.files = copy.deepcopy(FILES)
        self.screen.files.get_file_info.side_effect = lambda name: self.screen.files.files.get(name, {})
        self.screen.printer.get_temp_store.side_effect = history
        self.screen.printer.config = {"bt_follow": {"lanes": "0,1,2,3,4,5,6,7,8,-1,10,11"}}
        self.screen.printer.get_printer_status_data.return_value = {
            "moonraker": {"power_devices": {"count": 0}, "cameras": {"count": 1}, "spoolman": True},
            "printer": {"pause_resume": {"is_paused": False}, "extruders": {"count": 1},
                        "temperature_devices": {"count": 3}, "fans": {"count": 1}, "output_pins": {"count": 0},
                        "pwm_tools": {"count": 0}, "gcode_macros": {"count": 20}, "leds": {"count": 1},
                        "config_sections": ["bed_mesh", "input_shaper"], "available_commands": []}}
        import jinja2
        self.screen.env = jinja2.Environment(extensions=["jinja2.ext.i18n"])
        self.screen.env.install_null_translations()
        self.screen.files.has_thumbnail.return_value = False
        self.screen._ws.send_method.return_value = True
        self.screen.gtk = KlippyGtk(self.screen)
        images = Path(self.directory.name) / "images"
        images.mkdir()
        for source in (ROOT / f"klipperscreen/themes/{THEME}/images").glob("*"):      # none for stock z-bolt
            (images / source.name).symlink_to(source)
        for source in (self.ks / "styles/z-bolt/images").iterdir():
            if not (images / source.name).exists():
                (images / source.name).symlink_to(source)
        self.screen.gtk.themedir = str(images)
        self.screen.gtk.Dialog = Mock()
        self.screen.gtk.remove_dialog = Mock()
        self.addCleanup(self.screen.gtk._executor.shutdown)

    def panel(self, name):
        # The bar of an earlier frame is destroyed with its window; the app itself only ever has one.
        self.screen.base_panel = MagicMock()
        panel = import_module(f"panels.{name}").Panel(self.screen, None)
        if not hasattr(panel, "extra"):
            return panel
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
                                   name in {"simple_welcome", "black_filament", "sidebar_navigation"} else
                                   ["main_menu", name])
        state = self.screen.printer.data["print_stats"]["state"]
        self.screen.printer.state = state if state in {"printing", "paused"} else "ready"
        self.screen.base_panel = BasePanel(self.screen)
        with patch("addons.simple_ui.Path.home", return_value=Path(self.directory.name)):
            init(self.screen)
        self.screen.simple_ui.motion = False    # a frame grabbed mid-fade would not show the page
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
        for name in ("simple_welcome", "simple_home", "simple_control", "simple_filament", "simple_more",
                     "simple_settings", "simple_recover"):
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

    def test_pages_settle_instead_of_laying_out_forever(self):
        """A layout that never settles keeps a core of the Pi busy while the page just sits there."""
        import time
        for name in ("simple_home", "simple_control", "simple_more", "simple_filament", "simple_settings",
                     "simple_welcome", "simple_recover", "simple_job"):
            with self.subTest(panel=name):
                panel = self.panel(name)
                count = [0]

                def verify(base):
                    def allocated(*args):
                        count[0] += 1
                    panel.body.connect("size-allocate", allocated)
                    end = time.monotonic() + 0.5
                    while time.monotonic() < end:
                        self.Gtk.main_iteration_do(False)
                        time.sleep(0.005)
                    if count[0] >= 5:
                        print(name, "allocations:", count[0])
                    self.assertLess(count[0], 5, name)
                self.render(panel, f"settle_{name}", verify)

    def test_home_opens_native_file_browser(self):
        self.screen.printer.data["print_stats"]["state"] = "complete"
        panel = self.panel("simple_home")
        self.assertEqual(panel.title, "Ready")
        panel.browse.clicked()
        self.screen.show_panel.assert_called_once_with("gcodes", title="Files")
        self.screen._ws.send_method.assert_not_called()

    def test_print_latest_uses_native_confirmation_and_sends_nothing(self):
        panel = self.panel("simple_home")
        self.screen.panels = {"gcodes": Mock()}
        self.assertEqual(panel.file, "Swoop-8mm-M5_ABS_41m.gcode")
        panel.print_latest(None)
        self.screen.panels["gcodes"].confirm_print.assert_called_once_with(None, panel.file)
        self.screen._ws.send_method.assert_not_called()

    def test_hubs_follow_native_menus_during_a_print(self):
        panel = self.panel("simple_control")
        self.assertIn("move", panel.tiles)
        self.assertIn("temperature", panel.tiles)
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel.render()
        self.assertNotIn("move", panel.tiles)
        self.assertNotIn("bed_mesh", panel.tiles)
        self.assertIn("temperature", panel.tiles)

    def test_every_native_menu_entry_is_reachable(self):
        hubs = set(self.panel("simple_control").tiles) | set(self.panel("simple_more").tiles)
        elsewhere = {"gcodes", "bt_load", "bt_unload", "bt_filament", "spoolman", "notifications"}
        more = self.panel("simple_more")
        for identity in more.menu_entries(self.screen.printer.get_printer_status_data()):
            self.assertIn(identity, hubs | elsewhere)

    def test_hub_reads_the_printer_once_per_change_not_per_update(self):
        panel = self.panel("simple_control")
        self.screen.printer.get_printer_status_data.reset_mock()
        for _ in range(20):
            panel.render()
        self.screen.printer.get_printer_status_data.assert_not_called()
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel.render()
        self.screen.printer.get_printer_status_data.assert_called_once()

    def test_recovery_steps_follow_the_lock_and_the_nozzle(self):
        # The values Happy Hare v4 reports: is_locked, operation and runout all stay set until the print resumes.
        self.screen.printer.data["print_stats"].update(state="paused", message="Filament runout")
        panel = self.panel("simple_recover")
        panel.extra["mmu"].update(print_state="pause_locked", is_locked=True, runout=True, operation="pause",
                                  filament="Unloaded")
        panel.render()
        self.assertEqual([b.get_sensitive() for b in panel.steps], [True, True, False])
        self.render(panel, "recover_locked")
        panel.extra["mmu"].update(print_state="paused")
        panel.render()
        self.assertEqual([b.get_sensitive() for b in panel.steps], [False, True, True])
        panel.extra["mmu"]["filament"] = "Loaded"
        panel.render()
        self.assertEqual([b.get_sensitive() for b in panel.steps], [False, False, False])

    def test_print_page_keeps_its_picture_and_graph_when_things_go_wrong(self):
        for state in ("printing", "paused", "error"):
            with self.subTest(state=state):
                self.screen.printer.data["print_stats"].update(state=state, message="Filament runout")
                panel = self.panel("simple_job")
                panel.content.show_all()
                panel.render()
                self.assertTrue(panel.image.get_visible())
                self.assertTrue(panel.graph.get_visible())

    def test_lane_names_drop_the_maker_and_material(self):
        from panels.simple_filament import colour_words
        self.assertEqual(colour_words("PolyLite\u2122 ABS Teal", "ABS"), "Teal")
        self.assertEqual(colour_words("Galaxy Purple", "PLA"), "Galaxy Purple")
        self.assertEqual(colour_words("ABS", "ABS"), "ABS")

    def test_lane_sheet_opens_the_spool_list_and_moves_only_an_idle_lane(self):
        panel = self.panel("simple_filament")
        self.screen.base_panel = MagicMock()
        self.screen.panels = {"bt_filament": Mock()}
        self.assertFalse(panel.lanes[9][0].get_sensitive())
        panel.open_lane(5)
        panel.choose_spool(None)
        self.screen.panels["bt_filament"].show_page.assert_called_once_with(5)
        self.assertFalse(panel.load.get_sensitive())         # filament is in the nozzle
        panel.run("BT_LOAD")
        self.screen._send_action.assert_not_called()
        panel.extra["mmu"]["filament"] = "Unloaded"
        panel.render()
        panel.run("BT_LOAD")
        self.screen._send_action.assert_called_once_with(None, "printer.gcode.script", {"script": "BT_LOAD GATE=5"})
        panel.run("BT_UNLOAD", "Rewind {} onto its spool?")
        self.screen._confirm_send_action.assert_called_once()
        self.assertTrue(panel.back())
        self.assertFalse(panel.back())

    def test_recovery_steps_are_confirmed_and_only_for_a_paused_print(self):
        self.screen.printer.data["print_stats"].update(state="paused", message="Filament runout")
        panel = self.panel("simple_recover")
        panel.extra["mmu"].update(is_locked=True, runout=True)
        panel.render()
        panel.confirm("MMU_UNLOCK", "Unlock?")
        self.screen.gtk.Dialog.assert_called_once()
        self.screen._send_action.assert_not_called()
        panel.confirmed(Mock(), self.Gtk.ResponseType.CANCEL, "MMU_UNLOCK")
        self.screen._send_action.assert_not_called()
        panel.confirmed(Mock(), self.Gtk.ResponseType.OK, "MMU_UNLOCK")
        self.screen._send_action.assert_called_once_with(None, "printer.gcode.script", {"script": "MMU_UNLOCK"})
        self.screen.printer.data["print_stats"]["state"] = "printing"
        panel.confirmed(Mock(), self.Gtk.ResponseType.OK, "MMU_LOAD_RETRY")
        self.screen._send_action.assert_called_once()

    def test_empty_nozzle_is_explained_without_blocking_native_file_selection(self):
        panel = self.panel("simple_home")
        panel.extra["mmu"]["filament"] = "Unloaded"
        panel.render()
        self.assertEqual(panel.filament_nozzle.get_text(), "Nozzle empty, loads at print start")
        self.assertNotIn("Not loaded", panel.filament_details.get_text())
        self.assertTrue(panel.print_button.get_sensitive())

    def test_manual_filament_movement_is_disabled_during_an_operation(self):
        panel = self.panel("simple_filament")
        panel.extra["mmu"].update(operation="loading", filament="Unloaded")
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

    def test_failed_print_opens_the_log_and_keeps_the_new_screens(self):
        self.screen.printer.data["print_stats"]["state"] = "error"
        panel = self.panel("simple_job")
        self.screen.show_panel.reset_mock()
        with patch.object(self.screen.simple_ui, "set_mode") as mode:
            panel.primary_action(None)
            mode.assert_not_called()
        self.screen.show_panel.assert_called_once_with("console", title="Console")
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
                             ["Home", "Control", "Filament", "Files", "More"])
            self.assertTrue(navigation["home"].get_active())
            self.assertFalse(self.screen.simple_ui.button.get_visible())
            for button in navigation.values():
                border = button.get_style_context().get_property("border-left-color", button.get_state_flags())
                self.assertEqual(border.alpha, 0, "selection is a fill, never an accent edge")
            positions = {view: button.get_allocation().y for view, button in navigation.items()}
            self.screen._cur_panels = ["main_menu", "simple_filament", "bt_load"]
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
            self.screen.simple_ui.set_motion(True)
            self.screen.simple_ui.set_motion(False)
            self.assertFalse(self.Gtk.Settings.get_default().get_property("gtk-enable-animations"))
            self.screen.simple_ui.set_motion(True)
            self.screen._ws.send_method.assert_not_called()
            base.reload_icons()
            self.assertIsNotNone(navigation["home"].get_image().get_pixbuf())
            self.assertTrue(navigation["home"].get_active())
            self.assertFalse(navigation["more"].get_active())
        self.render(panel, "sidebar_navigation", verify)

    def test_prepare_rechecks_state_after_confirmation(self):
        panel = self.panel("simple_control")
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
            self.assertIn("Bottom 1, spool 84", panel.banner.get_text())
        self.render(panel, "simple_job_recovery", verify)
        self.screen.show_panel.reset_mock()
        panel.primary_action(None)
        self.screen.show_panel.assert_called_once_with("simple_recover", title="Fix filament")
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
