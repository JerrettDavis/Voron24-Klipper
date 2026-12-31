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
    ("control", "Control", "control", "simple_control"),
    ("filament", "Filament", "filament", "simple_filament"),
    ("files", "Files", "folder", "gcodes"),
    ("more", "More", "more", "simple_more"),
)
# Which rail entry each page belongs to, KlipperScreen's own pages included.
PANEL_VIEWS = {panel: view for view, title, icon, panel in VIEWS}
for _view, _panels in (
    ("home", ("job_status", "simple_welcome", "simple_recover")),
    ("files", ("print",)),
    ("control", ("move", "extrude", "limits", "temperature", "fan", "led",
                 "power", "pins")),
    ("filament", ("bt_load", "bt_unload", "bt_filament", "spoolman")),
    ("more", ("bed_level", "bed_mesh", "zcalibrate", "simple_settings", "settings", "network", "system", "updater", "notifications", "cal_wizard",
              "input_shaper", "gcode_macros", "console", "camera", "exclude", "fine_tune")),
):
    PANEL_VIEWS.update({_panel: _view for _panel in _panels})
# Pages the rail itself opens, so they need no Back button.
# Files is not one of them: its Back leaves a subfolder or the rename form.
TOP_LEVEL_PANELS = {panel for view, title, icon, panel in VIEWS if panel != "gcodes"} | {"job_status", "simple_welcome"}
# Pages that can move the machine: the emergency stop takes the power button's place there even when idle.
MOTION_PANELS = {"move", "extrude", "zcalibrate", "bed_level", "bed_mesh", "input_shaper", "cal_wizard", "bt_load",
                 "bt_unload", "simple_recover",
                 "simple_control", "simple_filament"}
FADE_STEPS = 6
BUSY = {"printing", "paused"}
# Klipper states in which only the splash page (with its restart buttons) is any use.
DOWN = {"shutdown", "error", "disconnected", "startup"}
# KlipperScreen's own theme lacks some of our rail icons.
STOCK_ICONS = {"control": "move", "more": "settings"}


def print_state(screen):
    return screen.printer.data.get("print_stats", {}).get("state")


def usable(screen):
    """The rail must not cover the splash page: it holds the only Firmware Restart button."""
    return (bool(screen.state.initialized) and "splash_screen" not in screen._cur_panels
            and getattr(screen.printer, "state", None) not in DOWN)


def refuse_print(screen):
    """A paused print is not 'busy' to Klipper, so starting a file over it would replace it."""
    if print_state(screen) not in BUSY:
        return False
    screen.show_popup_message("A print is in progress. Finish or cancel it before starting another.", 2)
    return True


class Controller:
    def __init__(self, screen, path):
        self.screen, self.path = screen, Path(path)
        self.native_load = screen._load_panel
        self.native_paused = screen.state_paused
        self.mode = "simple"
        self.onboarded = False
        self.motion = True
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if state.get("version") != 1 or state.get("mode") not in MODES:
                raise ValueError("Unsupported touchscreen mode state")
            self.mode = state["mode"]
            self.onboarded = state.get("onboarded", False)
            self.motion = state.get("motion", True) is not False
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
        if panel == "gcodes":
            safer_print_dialog(self.screen)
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
        job = self.screen._cur_panels[:1] == ["job_status"]
        for panel in reversed(self.screen._cur_panels):
            if job and panel in {"fine_tune", "exclude"}:
                return "home"       # opened from the print page, and Back leads there
            if panel in PANEL_VIEWS:
                return PANEL_VIEWS[panel]
        return None

    def navigate(self, view):
        destination = next((item for item in VIEWS if item[0] == view), None)
        if destination is None:
            raise ValueError(f"Unknown touchscreen view: {view}")
        _, title, icon, panel = destination
        if not usable(self.screen) or view == "files" and refuse_print(self.screen):
            self.screen.base_panel.update_action_bar()
            return
        state = print_state(self.screen)
        root = "job_status" if state in {"printing", "paused", "error"} else "main_menu"
        options = {"items": self.screen._config.get_menu_items("__main")} if root == "main_menu" else {}
        if not self.screen._cur_panels or self.screen._cur_panels[0] != root:
            self.screen.show_panel(root, remove_all=True, **options)
        elif len(self.screen._cur_panels) > 1:
            self.screen._menu_go_back(home=True)
        if view != "home":
            self.screen.show_panel(panel, title=title)
        self.screen.base_panel.update_action_bar()

    def save(self, mode, onboarded, motion):
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump({"version": 1, "mode": mode, "onboarded": onboarded, "motion": motion}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        except OSError:
            logging.exception("Cannot save touchscreen settings")
            self.screen.show_popup_message("Could not save the touchscreen setting. Nothing was changed.", 3)
            return False
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
        return True

    def set_motion(self, motion):
        if motion != self.motion and self.save(self.mode, self.onboarded, motion):
            self.motion = motion
            self.apply_motion()

    def apply_motion(self):
        """GTK's own switch: it also stops the CSS transitions of the theme."""
        from gi.repository import Gtk
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-enable-animations", self.motion)

    def fade_in(self, widget):
        """One short fade when a page replaces another. Nothing moves, so nothing has to be chased."""
        from gi.repository import GLib
        if not self.motion or self.mode != "simple":
            widget.set_opacity(1)
            return
        self.fading = step = object()
        widget.set_opacity(0.35)
        level = [0]

        def advance():
            if self.fading is not step:
                return False
            level[0] += 1
            widget.set_opacity(min(1, 0.35 + 0.65 * level[0] / FADE_STEPS))
            return level[0] < FADE_STEPS

        GLib.timeout_add(22, advance)

    def set_mode(self, mode, onboarded=None):
        if mode not in MODES:
            raise ValueError(f"Unknown touchscreen mode: {mode}")
        onboarded = self.onboarded if onboarded is None else onboarded
        if not isinstance(onboarded, bool):
            raise ValueError("Invalid touchscreen onboarding state")
        if mode == self.mode and onboarded == self.onboarded:
            return True
        if not self.save(mode, onboarded, self.motion):
            return False
        root = self.screen._cur_panels[0] if self.screen._cur_panels else "main_menu"
        self.screen._remove_all_panels()
        for panel in ("main_menu", "job_status"):
            self.screen.panels.pop(panel, None)
        self.mode = mode
        self.onboarded = onboarded
        if hasattr(self, "button"):
            self.button.set_label("New UI")
        if root == "job_status":
            self.screen.show_panel(root, remove_all=True)
        else:
            self.screen.show_panel("main_menu", remove_all=True, items=self.screen._config.get_menu_items("__main"))
        return True


def safer_print_dialog(screen):
    """KlipperScreen's print confirmation puts Delete first and focused, the size of Print. Same buttons and same
    handler; Delete moves to the far side, Cancel holds the focus and Print is the wide one."""
    try:
        from gi.repository import Gtk
        module = import_module("panels.gcodes")
        original = module.Panel.confirm_print
        respond = module.Panel.confirm_print_response
    except (ImportError, AttributeError):
        logging.exception("The stock print confirmation is left as it is")
        return
    if getattr(module.Panel, "safer", False):
        return

    def confirm_print_response(panel, dialog, response_id, filename):
        if response_id == Gtk.ResponseType.OK and refuse_print(screen):
            response_id = Gtk.ResponseType.CANCEL       # the print began while the question was open
        respond(panel, dialog, response_id, filename)
        if getattr(panel, "return_after_dialog", False):
            panel.return_after_dialog = False
            if response_id == Gtk.ResponseType.CANCEL:
                screen._menu_go_back()      # asked from Home, so that is where "Cancel" returns

    def confirm_print(panel, widget, filename):
        if refuse_print(screen):
            return
        before = len(screen.dialogs)
        original(panel, widget, filename)
        if len(screen.dialogs) == before:
            return
        dialog = screen.dialogs[-1]
        delete, start, cancel = (dialog.get_widget_for_response(response) for response in
                                 (Gtk.ResponseType.REJECT, Gtk.ResponseType.OK, Gtk.ResponseType.CANCEL))
        if not (delete and start and cancel):
            return
        area = delete.get_parent()
        area.set_layout(Gtk.ButtonBoxStyle.END)
        for button, width in ((delete, 130), (cancel, 180), (start, 320)):
            button.set_size_request(width, 64)
            area.reorder_child(button, -1)
        area.set_child_secondary(delete, True)
        delete.get_style_context().add_class("dialog-quiet")
        cancel.grab_focus()

    module.Panel.confirm_print = confirm_print
    module.Panel.confirm_print_response = confirm_print_response
    module.Panel.safer = True


def quieten_graph():
    """KlipperScreen's temperature graph without its frame and vertical lines: levels and times are enough."""
    import datetime
    from ks_includes.widgets.heatergraph import HeaterGraph
    if getattr(HeaterGraph, "quietened", False):
        return
    levels = HeaterGraph.graph_lines

    def graph_lines(graph, ctx, gsize, max_num, color):
        ctx.new_path()      # drops the frame the caller has just outlined
        return levels(graph, ctx, gsize, max_num, color)

    def graph_time(graph, ctx, gsize, points_per_pixel, color):
        now = datetime.datetime.now()
        first = gsize[1][0] - (now.second + (now.minute % 2) * 60) / points_per_pixel
        step, offset = 120 / points_per_pixel, round(graph.font_size * 1.5)
        ctx.set_font_size(graph.font_size)
        ctx.set_source_rgb(color.red, color.green, color.blue)
        index = 0
        while first - index * step >= gsize[0][0]:
            ctx.move_to(first - index * step - offset, gsize[1][1] + offset)
            ctx.show_text(f"{now - datetime.timedelta(minutes=2) * index:%H:%M}")
            ctx.new_path()
            index += 1 + graph.printer.get_tempstore_size() // 601

    HeaterGraph.graph_lines = graph_lines
    HeaterGraph.graph_time = graph_time
    HeaterGraph.quietened = True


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
    controller.apply_motion()
    # KlipperScreen sizes its icons for bare tiles; a third smaller, its own pages sit beside ours.
    if isinstance(getattr(screen.gtk, "img_scale", None), float) and not getattr(screen.gtk, "icons_trimmed", False):
        screen.gtk.img_scale *= 0.7
        screen.gtk.icons_trimmed = True
    try:
        quieten_graph()
    except (ImportError, AttributeError):
        logging.exception("The stock temperature graph is left as it is")
    original_add = screen.base_panel.add_content
    original_title = screen.base_panel.set_title

    def add_content(panel):
        original_add(panel)
        controller.fade_in(screen.base_panel.content)

    def set_title(title):
        original_title(title)
        context = screen.base_panel.titlebar.get_style_context()
        label = screen.base_panel.titlelbl
        if controller.mode == "simple":
            # The page name alone, at the left: there is only one printer, and the rail already says where you are.
            context.add_class("simple-titlebar")
            name = title or screen.state.printer_name
            try:
                name = screen.env.from_string(name).render()
            except Exception:
                logging.debug("Page title is not a template: %s", name)
            label.set_text(name)
            label.set_halign(Gtk.Align.START)
            label.set_margin_start(14)
        else:
            context.remove_class("simple-titlebar")
            label.set_halign(Gtk.Align.CENTER)
            label.set_margin_start(0)

    screen.base_panel.add_content = add_content
    screen.base_panel.set_title = set_title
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
        if simple and panel in MOTION_PANELS:
            screen.base_panel.control["estop"].set_visible(True)
            screen.base_panel.control["shutdown"].set_visible(False)
        current = controller.current_view()
        for view, button in controller.navigation.items():
            button.set_visible(simple)
            button.set_sensitive(usable(screen) and not (view == "files" and print_state(screen) in BUSY))
            image = button.get_image()
            if view in STOCK_ICONS and (image is None or image.get_pixbuf() is None):
                button.set_image(screen.gtk.Image(STOCK_ICONS[view], 24, 24))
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
        button.set_tooltip_text(f"Open {title}")
        controller.navigation_handlers[view] = button.connect(
            "clicked", lambda button, target=view: controller.navigate(target))
        screen.base_panel.action_bar.pack_start(button, False, False, 0)
        screen.base_panel.action_bar.reorder_child(button, index)
        controller.navigation[view] = button
    controller.button = Gtk.Button(label="New UI", image_position=Gtk.PositionType.TOP, always_show_image=True)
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
