"""Use KlipperScreen's opt-in add-on hook; leave all upstream panels intact."""
from importlib import import_module
import json
import logging
import os
from pathlib import Path
import tempfile

MODES = {"simple", "advanced"}
VIEWS = (
    ("home", "Home", "main", "main_menu"),
    ("machine", "Machine", "printer", "simple_prepare"),
    ("files", "Files", "folder", "gcodes"),
    ("filament", "Filament", "spool", "simple_filament"),
    ("settings", "Settings", "settings", "simple_settings"),
    ("advanced", "Advanced", "console", None),
)
PANEL_VIEWS = {panel: view for view, title, icon, panel in VIEWS if panel}
PANEL_VIEWS.update({"job_status": "home", "simple_welcome": "home", "print": "files"})
TOP_LEVEL_PANELS = set(PANEL_VIEWS) - {"print"}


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

    def current_view(self):
        for panel in reversed(self.screen._cur_panels):
            if panel in PANEL_VIEWS:
                return PANEL_VIEWS[panel]
        return None

    def navigate(self, view):
        destination = next((item for item in VIEWS if item[0] == view), None)
        if destination is None:
            raise ValueError(f"Unknown touchscreen view: {view}")
        if view == "advanced":
            saved = self.set_mode("advanced")
            if not saved:
                self.screen.base_panel.update_action_bar()
            return saved
        _, title, icon, panel = destination
        state = self.screen.printer.data.get("print_stats", {}).get("state")
        root = "job_status" if state in {"printing", "paused", "error"} else "main_menu"
        options = {"items": self.screen._config.get_menu_items("__main")} if root == "main_menu" else {}
        if not self.screen._cur_panels or self.screen._cur_panels[0] != root:
            self.screen.show_panel(root, remove_all=True, **options)
        elif len(self.screen._cur_panels) > 1:
            self.screen._menu_go_back(home=True)
        if view != "home":
            self.screen.show_panel(panel, title=title)
        self.screen.base_panel.update_action_bar()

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
    icon_sizes = {}
    for child in packing:
        image = child.get_image()
        pixbuf = image.get_pixbuf() if image is not None else None
        if pixbuf is not None:
            icon_sizes[child] = (pixbuf.get_width(), pixbuf.get_height())
    for name in ("back", "home"):
        screen.base_panel.control[name].set_no_show_all(True)

    def titlebar(panel):
        original_titlebar(panel)
        if controller.mode == "simple":
            screen.base_panel.clear_titlebar_items()

    def action_bar():
        original_bar()
        simple = controller.mode == "simple"
        context = screen.base_panel.action_bar.get_style_context()
        if simple:
            context.add_class("simple-sidebar")
        else:
            context.remove_class("simple-sidebar")
        for child, original in packing.items():
            child.set_hexpand(False if simple else expansion[child][0])
            child.set_vexpand(False if simple else expansion[child][2])
            child.set_hexpand_set(True if simple else expansion[child][1])
            child.set_vexpand_set(True if simple else expansion[child][3])
            if child in icon_sizes:
                small = 32 if child in (screen.base_panel.control["estop"],
                                       screen.base_panel.control["shutdown"]) else 24
                size = (small, small) if simple else icon_sizes[child]
                pixbuf = child.get_image().get_pixbuf()
                if pixbuf is not None and (pixbuf.get_width(), pixbuf.get_height()) != size:
                    child.set_image(screen.gtk.Image(child.get_name(), *size))
            if simple:
                position = (Gtk.PackType.END if child in (screen.base_panel.control["estop"],
                                                          screen.base_panel.control["shutdown"])
                            else Gtk.PackType.START)
                screen.base_panel.action_bar.set_child_packing(child, False, True, original[2], position)
            else:
                screen.base_panel.action_bar.set_child_packing(child, *original)
        panel = screen._cur_panels[-1] if screen._cur_panels else None
        screen.base_panel.control["back"].set_visible(not simple or
                                                     len(screen._cur_panels) > 1 and panel not in TOP_LEVEL_PANELS)
        screen.base_panel.control["home"].set_visible(not simple)
        if simple:
            screen.base_panel.control["printer_select"].hide()
        current = controller.current_view()
        for view, button in controller.navigation.items():
            button.set_visible(simple)
            button.set_sensitive(bool(screen.state.initialized))
            # GtkToggleButton emits clicked when selection is synchronized programmatically.
            button.handler_block(controller.navigation_handlers[view])
            try:
                button.set_active(view == current)
            finally:
                button.handler_unblock(controller.navigation_handlers[view])
        controller.button.set_visible(not simple)
        controller.button.set_sensitive(bool(screen.state.initialized))

    screen.set_titlebar_items = titlebar
    screen.base_panel.update_action_bar = action_bar
    controller.navigation = {}
    controller.navigation_handlers = {}
    focusable = screen._config.get_main_config().getboolean("keyboard_navigation", fallback=False)
    for index, (view, title, icon, panel) in enumerate(VIEWS):
        button = Gtk.ToggleButton(label=title, image_position=Gtk.PositionType.TOP, always_show_image=True)
        button.set_name(icon)
        button.set_image(screen.gtk.Image(icon, 24, 24))
        button.set_no_show_all(True)
        button.set_can_focus(focusable)
        button.get_style_context().add_class("simple-nav")
        button.set_tooltip_text(f"Open {title}" if view != "advanced" else "Switch to full native controls")
        controller.navigation_handlers[view] = button.connect(
            "clicked", lambda button, target=view: controller.navigate(target))
        screen.base_panel.action_bar.pack_start(button, False, False, 0)
        screen.base_panel.action_bar.reorder_child(button, index)
        controller.navigation[view] = button
    controller.button = Gtk.Button(label="Simple", image_position=Gtk.PositionType.LEFT, always_show_image=True)
    controller.button.set_name("main")
    controller.button.set_can_focus(focusable)
    controller.button.set_image(screen.gtk.Image("main", 24, 24))
    controller.button.set_no_show_all(True)
    controller.button.get_style_context().add_class("simple-mode-toggle")
    controller.button.set_tooltip_text("Switch touchscreen mode without changing the print")
    controller.button.connect("clicked", lambda button: controller.set_mode(
        "advanced" if controller.mode == "simple" else "simple"))
    screen.base_panel.action_bar.pack_start(controller.button, False, False, 0)
    screen.base_panel.action_bar.reorder_child(controller.button, len(VIEWS) + 2)
    for button in (*controller.navigation.values(), controller.button):
        button.connect("clicked", screen.remove_keyboard)
        button.connect("clicked", screen.screensaver.reset_timeout)
        button.connect("clicked", screen.lock_screen.reset_timeout)
    controller.button.set_sensitive(False)
