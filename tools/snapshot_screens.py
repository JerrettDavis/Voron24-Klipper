# Add-on for a THROWAWAY copy of KlipperScreen (tools/snapshot_screens.sh): photographs the real pages, then quits.
# It only opens pages and dialogs and presses nothing. The Input Shaper page is left out: opening it runs
# MEASURE_AXES_NOISE.
import cProfile
import io
import logging
import os
import pstats
from pathlib import Path
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

OUT = Path(os.environ.get("SNAPSHOT_DIR", "/tmp/ks-snap/out"))


def grab(widget, name):
    width, height = widget.get_allocated_width(), widget.get_allocated_height()
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    widget.draw(cairo.Context(surface))
    surface.write_to_png(str(OUT / f"{name}.png"))


def steps(screen):
    def page(panel, title=None, **kwargs):
        def open_page():
            screen._menu_go_back(home=True)
            if panel:
                screen.show_panel(panel, title=title, **kwargs)
        return open_page

    def on(panel, method, *args):
        return lambda: getattr(screen.panels[panel], method)(*args)

    yield "home", page(None)
    for name in ("simple_control", "simple_recover", "temperature", "move", "extrude", "bed_mesh", "zcalibrate", "limits", "fan", "led",
                 "simple_filament", "bt_load", "bt_unload", "spoolman", "simple_more", "simple_settings", "cal_wizard",
                 "gcode_macros", "console", "settings", "system", "network", "notifications",
                 "fine_tune"):
        yield name, page(name)
    yield "bt_filament_spools", page("bt_filament")
    yield "bt_filament_spools", on("bt_filament", "show_page", 0)
    yield "lane_sheet", page("simple_filament")
    yield "lane_sheet", on("simple_filament", "open_lane", 1)
    yield "numpad", page("temperature")
    yield "numpad", on("temperature", "show_numpad", None, "extruder")
    yield "files", page("gcodes")
    yield "keyboard", page("console")
    yield "keyboard", lambda: screen.show_keyboard(screen.panels["console"].labels["entry"], None)
    yield "print_confirm", page("gcodes")
    yield "print_confirm", lambda: screen.panels["gcodes"].confirm_print(None, newest(screen))


def newest(screen):
    return max(screen.files.files, key=lambda name: screen.files.files[name].get("modified") or 0)


def init(screen):
    OUT.mkdir(parents=True, exist_ok=True)
    queue = []

    def advance():
        if not queue:
            Gtk.main_quit()
            return False
        name, action = queue.pop(0)
        try:
            screen.remove_keyboard()
            for dialog in list(screen.dialogs):
                screen.gtk.remove_dialog(dialog)
            action()
        except Exception:
            logging.exception("snapshot: %s", name)
        # The next step of the same page runs first; the picture is taken once the last one has settled.
        if not queue or queue[0][0] != name:
            GLib.timeout_add(1200, measure, name)
        else:
            GLib.timeout_add(900, advance)
        return False

    def measure(name):
        """Processor time of an idle page over two seconds: a layout or redraw loop shows up here."""
        profile = None
        if os.environ.get("SNAPSHOT_PROFILE") == name:
            profile = cProfile.Profile()
            profile.enable()
        GLib.timeout_add(2000, take, name, time.process_time(), profile)
        return False

    def take(name, started, profile):
        if profile:
            profile.disable()
            text = io.StringIO()
            pstats.Stats(profile, stream=text).sort_stats("tottime").print_stats(14)
            (OUT / "profile.txt").write_text(text.getvalue() + "\nthreads: " +
                                             ", ".join(t.name for t in threading.enumerate()))
        logging.warning("snapshot: %s used %.2f s of processor time in 2 s", name, time.process_time() - started)
        try:
            grab(screen.dialogs[-1] if screen.dialogs else screen, name)
        except Exception:
            logging.exception("snapshot: %s", name)
        GLib.timeout_add(50, advance)
        return False

    def start():
        if not screen.state.initialized or screen.printer.state != "ready":
            return True
        queue.extend(steps(screen))
        GLib.timeout_add(4000, advance)
        return False

    GLib.timeout_add(1000, start)
    GLib.timeout_add_seconds(180, Gtk.main_quit)
