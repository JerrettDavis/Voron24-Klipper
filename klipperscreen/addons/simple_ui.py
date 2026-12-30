"""Use KlipperScreen's opt-in add-on hook; leave all upstream panels intact."""
from importlib import import_module
import json
import logging
import os
from pathlib import Path
import tempfile

MODES = {"simple", "advanced"}


class Controller:
    def __init__(self, screen, path):
        self.screen, self.path = screen, Path(path)
        self.native_load = screen._load_panel
        self.native_paused = screen.state_paused
        self.mode = "simple"
        self.onboarded = False
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if state.get("version") != 1 or state.get("mode") not in MODES:
                raise ValueError("Unsupported touchscreen mode state")
            self.mode = state["mode"]
            self.onboarded = state.get("onboarded", False)
            if not isinstance(self.onboarded, bool):
                raise ValueError("Invalid touchscreen onboarding state")
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            self.mode = "advanced"
            self.onboarded = False
            logging.exception("Cannot read touchscreen mode; using stock advanced controls")
            screen.show_popup_message("Touchscreen settings could not be read. Stock advanced mode is active.", 3)

    def load_panel(self, panel):
        if self.mode == "simple" and panel in {"main_menu", "job_status"}:
            name = ("simple_home" if self.onboarded else "simple_welcome") if panel == "main_menu" else "simple_job"
            return import_module(f"panels.{name}")
        return self.native_load(panel)

    def paused(self):
        if self.mode == "simple":
            self.screen.state_printing()
        else:
            self.native_paused()

    def set_mode(self, mode, onboarded=None):
        if mode not in MODES:
            raise ValueError(f"Unknown touchscreen mode: {mode}")
        onboarded = self.onboarded if onboarded is None else onboarded
        if not isinstance(onboarded, bool):
            raise ValueError("Invalid touchscreen onboarding state")
        if mode == self.mode and onboarded == self.onboarded:
            return True
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump({"version": 1, "mode": mode, "onboarded": onboarded}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        except OSError:
            logging.exception("Cannot save touchscreen mode")
            self.screen.show_popup_message("Could not save the touchscreen mode. The current mode is unchanged.", 3)
            return False
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
        root = self.screen._cur_panels[0] if self.screen._cur_panels else "main_menu"
        self.screen._remove_all_panels()
        for panel in ("main_menu", "job_status"):
            self.screen.panels.pop(panel, None)
        self.mode = mode
        self.onboarded = onboarded
        if hasattr(self, "button"):
            self.button.set_label("Advanced" if mode == "simple" else "Simple")
        if root == "job_status":
            self.screen.show_panel(root, remove_all=True)
        else:
            self.screen.show_panel("main_menu", remove_all=True, items=self.screen._config.get_menu_items("__main"))
        return True


def init(screen):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, Gtk

    # Parse the layout before installing any routing hooks.
    provider = Gtk.CssProvider()
    provider.load_from_path(str(Path(__file__).resolve().parents[1] / "panels/simple_ui.css"))
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
    controller = Controller(screen, Path.home() / "printer_data/config/klipperscreen/ui-state.json")
    screen.simple_ui = controller
    screen._load_panel = controller.load_panel
    screen.state_paused = controller.paused
    original_titlebar = screen.set_titlebar_items
    original_bar = screen.base_panel.update_action_bar
    packing = {child: screen.base_panel.action_bar.query_child_packing(child)
               for child in screen.base_panel.action_bar.get_children()}
    expansion = {child: (child.get_hexpand(), child.get_hexpand_set(), child.get_vexpand(), child.get_vexpand_set())
                 for child in packing}
    for name in ("back", "home"):
        screen.base_panel.control[name].set_no_show_all(True)

    def titlebar(panel):
        original_titlebar(panel)
        if controller.mode == "simple":
            screen.base_panel.clear_titlebar_items()

    def action_bar():
        original_bar()
        for child, original in packing.items():
            child.set_hexpand(False if controller.mode == "simple" else expansion[child][0])
            child.set_vexpand(False if controller.mode == "simple" else expansion[child][2])
            child.set_hexpand_set(True if controller.mode == "simple" else expansion[child][1])
            child.set_vexpand_set(True if controller.mode == "simple" else expansion[child][3])
            if controller.mode == "simple":
                position = (Gtk.PackType.END if child in (screen.base_panel.control["estop"],
                                                          screen.base_panel.control["shutdown"])
                            else Gtk.PackType.START)
                screen.base_panel.action_bar.set_child_packing(child, False, True, original[2], position)
            else:
                screen.base_panel.action_bar.set_child_packing(child, *original)
        for name in ("back", "home"):
            screen.base_panel.control[name].set_visible(controller.mode == "advanced" or len(screen._cur_panels) > 1)
        controller.button.set_sensitive(bool(screen.state.initialized))

    screen.set_titlebar_items = titlebar
    screen.base_panel.update_action_bar = action_bar
    controller.button = Gtk.Button(label="Advanced" if controller.mode == "simple" else "Simple")
    controller.button.get_style_context().add_class("simple-mode-toggle")
    controller.button.set_tooltip_text("Switch touchscreen mode without changing the print")
    controller.button.connect("clicked", lambda button: controller.set_mode(
        "advanced" if controller.mode == "simple" else "simple"))
    screen.base_panel.action_bar.pack_start(controller.button, False, False, 0)
    screen.base_panel.action_bar.reorder_child(controller.button, 2)
    controller.button.set_sensitive(False)
    controller.button.show()
