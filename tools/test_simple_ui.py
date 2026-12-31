import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "klipperscreen"))
from addons.simple_ui import Controller
from panels.simple_state import (attention, can_prepare, can_resume_recovered, completion_hint, pause_needs_recovery,
                                 phase, progress, remaining, selected_filament)


class SimpleStateTests(unittest.TestCase):
    def test_assigned_gate_wins_over_blank_active_filament(self):
        mmu = {"gate": 0, "active_filament": {"material": "", "color": ""},
               "gate_spool_id": [84], "gate_vendor": ["Polymaker"], "gate_material": ["ABS"],
               "gate_filament_name": ["PolyLite ABS Teal"], "gate_color": ["01acba"], "filament": "Loaded"}
        selected = selected_filament(mmu)
        self.assertEqual(selected["name"], "Polymaker PolyLite ABS Teal")
        self.assertEqual(selected["color"], "01acba")
        self.assertIn("Spool 84", selected["details"])
        self.assertIn("ABS", selected["details"])
        mmu["filament"] = "Unloaded"
        self.assertEqual(selected_filament(mmu)["nozzle"], "Nozzle empty")

    def test_auto_load_requires_an_assigned_available_lane(self):
        mmu = {"gate": 0, "gate_spool_id": [84], "gate_status": [2], "filament": "Unloaded"}
        self.assertTrue(selected_filament(mmu)["auto_load"])
        for change in ({"gate_status": [0]}, {"gate_status": []}, {"gate_spool_id": [-1]}, {"filament": None}):
            with self.subTest(change=change):
                self.assertFalse(selected_filament({**mmu, **change})["auto_load"])
        self.assertEqual(selected_filament({**mmu, "filament": None})["nozzle"], "Nozzle state unknown")

    def test_completion_never_claims_an_unknown_or_heated_bed_is_safe(self):
        self.assertIn("unknown", completion_hint({}))
        self.assertIn("still heating", completion_hint({"heater_bed": {"temperature": 100, "target": 100}}))
        self.assertIn("cool", completion_hint({"heater_bed": {"temperature": 46, "target": 0}}))

    def test_manual_pause_and_locked_filament_pause_have_different_recovery(self):
        status = {"print_stats": {"state": "paused"}, "mmu": {"is_locked": False, "runout": False, "action": "Idle", "filament": "Loaded"}}
        self.assertFalse(pause_needs_recovery(status))
        self.assertEqual(attention(status), "")
        self.assertTrue(pause_needs_recovery({**status, "mmu": {"is_locked": True}}))
        self.assertFalse(can_resume_recovered({**status, "mmu": {}}))
        self.assertFalse(can_resume_recovered({**status, "mmu": {"is_locked": True, "runout": False, "action": "Idle"}}))
        self.assertTrue(can_resume_recovered(status))
        v4 = {**status["mmu"], "is_locked": True, "runout": True, "operation": "pause"}
        self.assertTrue(can_resume_recovered({**status, "mmu": {**v4, "print_state": "paused"}}))
        self.assertFalse(can_resume_recovered({**status, "mmu": {**v4, "print_state": "pause_locked"}}))
        self.assertFalse(can_resume_recovered({**status, "mmu": {**status["mmu"], "filament": "Unloaded"}}))

    def test_unknown_filament_is_not_invented(self):
        for gate in (-1, None, "0", True, 12):
            self.assertIsNone(selected_filament({"gate": gate})["gate"])
        selected = selected_filament({"gate": 0, "gate_color": ["<bad>"], "gate_spool_id": [-1]})
        self.assertEqual(selected["name"], "No spool assigned")
        self.assertIsNone(selected["color"])

    def test_preparation_requires_known_idle_state(self):
        for state in ("printing", "paused", "error", None):
            self.assertFalse(can_prepare({"webhooks": {"state": "ready"}, "print_stats": {"state": state}}))
        self.assertFalse(can_prepare({"print_stats": {"state": "complete"}}))
        self.assertTrue(can_prepare({"webhooks": {"state": "ready"}, "print_stats": {"state": "complete"}}))

    def test_heatsoak_pause_and_completion_are_distinct(self):
        status = {"print_stats": {"state": "printing", "info": {"current_layer": 0}},
                  "display_status": {"message": "Heatsoak 7 minutes"}}
        self.assertEqual(phase(status), "Heat soaking")
        self.assertIn("during printing", remaining(status, {"estimated_time": 3600}))
        status["print_stats"]["state"] = "paused"
        status["mmu"] = {"reason_for_pause": "Filament runout"}
        self.assertEqual(phase(status), "Paused")
        self.assertEqual(attention(status), "Filament runout")
        status["print_stats"]["state"] = "complete"
        self.assertEqual(progress(status), 1)
        self.assertEqual(remaining(status, {}), "Finished")

    def test_progress_and_estimates_handle_missing_and_exceeded_metadata(self):
        self.assertIsNone(progress({"virtual_sdcard": {"progress": float("nan")}}))
        self.assertEqual(progress({"virtual_sdcard": {"progress": 1.2}}), 1)
        status = {"print_stats": {"state": "printing", "print_duration": 1800, "info": {"current_layer": 4}},
                  "virtual_sdcard": {"progress": 0.5}}
        self.assertEqual(remaining(status, {"estimated_time": 1200}), "About 30 min left")
        status["virtual_sdcard"]["progress"] = 1
        self.assertEqual(remaining(status, {}), "Estimating remaining time")

    def test_print_without_layer_metadata_is_not_stuck_preparing(self):
        self.assertEqual(phase({"print_stats": {"state": "printing", "info": None, "filament_used": 20}}), "Printing")


class ModeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "ui-state.json"
        self.screen = Mock()
        self.screen.panels = {"main_menu": Mock(), "job_status": Mock()}
        self.screen._cur_panels = ["main_menu", "simple_settings"]
        self.screen.printer.data = {"print_stats": {"state": "complete"}}

    def test_first_run_and_routes_leave_stock_panels_intact(self):
        controller = Controller(self.screen, self.path)
        with patch("addons.simple_ui.import_module") as load:
            controller.load_panel("main_menu")
            load.assert_called_with("panels.simple_welcome")
            controller.onboarded = True
            controller.load_panel("main_menu")
            load.assert_called_with("panels.simple_home")
            controller.load_panel("job_status")
            load.assert_called_with("panels.simple_job")
        controller.load_panel("temperature")
        self.screen._load_panel.assert_called_once_with("temperature")

    def test_mode_switch_persists_and_sends_no_printer_commands(self):
        controller = Controller(self.screen, self.path)
        self.assertTrue(controller.set_mode("advanced"))
        self.assertEqual(Controller(self.screen, self.path).mode, "advanced")
        self.screen._remove_all_panels.assert_called_once()
        self.assertNotIn("main_menu", self.screen.panels)
        self.screen._ws.send_method.assert_not_called()
        self.screen.show_panel.assert_called_once_with("main_menu", remove_all=True,
                                                       items=self.screen._config.get_menu_items.return_value)
        controller.load_panel("job_status")
        self.screen._load_panel.assert_called_once_with("job_status")

    def test_onboarding_is_saved_even_without_changing_mode(self):
        controller = Controller(self.screen, self.path)
        self.assertTrue(controller.set_mode("simple", onboarded=True))
        self.assertTrue(Controller(self.screen, self.path).onboarded)

    def test_switching_during_a_print_keeps_job_root(self):
        self.screen._cur_panels = ["job_status", "simple_settings"]
        Controller(self.screen, self.path).set_mode("advanced")
        self.screen.show_panel.assert_called_once_with("job_status", remove_all=True)
        self.screen._ws.send_method.assert_not_called()

    def test_invalid_settings_report_stock_fallback(self):
        for state in ({"version": 1, "mode": "unknown"},
                      {"version": 1, "mode": "simple", "onboarded": "invalid"}):
            with self.subTest(state=state):
                self.path.write_text(json.dumps(state))
                self.screen.show_popup_message.reset_mock()
                with self.assertLogs(level="ERROR"):
                    controller = Controller(self.screen, self.path)
                self.assertEqual(controller.mode, "advanced")
                self.assertFalse(controller.onboarded)
                self.screen.show_popup_message.assert_called_once()
                self.assertTrue(controller.set_mode("simple"))

    def test_save_failure_does_not_switch_or_hide_current_panel(self):
        controller = Controller(self.screen, self.path)
        with patch("addons.simple_ui.tempfile.NamedTemporaryFile", side_effect=PermissionError), self.assertLogs(level="ERROR"):
            self.assertFalse(controller.set_mode("advanced"))
        self.assertEqual(controller.mode, "simple")
        self.screen._remove_all_panels.assert_not_called()
        self.screen.show_popup_message.assert_called_once()

    def test_simple_pause_does_not_open_advanced_extrusion(self):
        controller = Controller(self.screen, self.path)
        controller.paused()
        self.screen.state_printing.assert_called_once()
        self.screen.state_paused.assert_not_called()
        controller.mode = "advanced"
        controller.paused()
        self.screen.state_paused.assert_called_once()

    def test_navigation_opens_each_section_without_printer_commands(self):
        controller = Controller(self.screen, self.path)
        for view, panel, title in (("control", "simple_control", "Control"), ("files", "gcodes", "Files"),
                                   ("filament", "simple_filament", "Filament"), ("more", "simple_more", "More")):
            with self.subTest(view=view):
                self.screen.show_panel.reset_mock()
                controller.navigate(view)
                self.screen._menu_go_back.assert_called_with(home=True)
                self.screen.show_panel.assert_called_once_with(panel, title=title)
        self.screen._ws.send_method.assert_not_called()
        self.screen._send_action.assert_not_called()

    def test_files_stay_closed_while_a_print_could_be_overwritten(self):
        controller = Controller(self.screen, self.path)
        for state in ("printing", "paused"):
            with self.subTest(state=state):
                self.screen.printer.data["print_stats"]["state"] = state
                self.screen.show_panel.reset_mock()
                self.screen.show_popup_message.reset_mock()
                controller.navigate("files")
                self.screen.show_panel.assert_not_called()
                self.screen.show_popup_message.assert_called_once()
                controller.navigate("control")
                self.assertEqual(self.screen.show_panel.call_args_list[0].args, ("job_status",))

    def test_rail_never_covers_the_restart_page(self):
        controller = Controller(self.screen, self.path)
        self.screen._cur_panels = ["splash_screen"]
        controller.navigate("home")
        self.screen._cur_panels = ["main_menu"]
        self.screen.printer.state = "shutdown"
        controller.navigate("control")
        self.screen.show_panel.assert_not_called()

    def test_active_view_follows_section_ancestry_and_back_navigation(self):
        controller = Controller(self.screen, self.path)
        for panels, view in ((["job_status"], "home"), (["job_status", "fine_tune"], "home"),
                             (["main_menu", "simple_control", "temperature"], "control"),
                             (["main_menu", "gcodes", "print"], "files"),
                             (["main_menu", "simple_filament", "bt_filament"], "filament"),
                             (["main_menu", "simple_more", "settings"], "more")):
            with self.subTest(panels=panels):
                self.screen._cur_panels = panels
                self.assertEqual(controller.current_view(), view)
        with self.assertRaises(ValueError):
            controller.navigate("unknown")


if __name__ == "__main__":
    unittest.main()
