# KlipperScreen page for the calibration wizards. Draws whatever printer.cal_wizard reports; it knows no wizard by name.
# Installed to ~/KlipperScreen/panels/ by tools/install-extras.sh.
import json
import logging
import os
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, GLib, Gtk, Pango

from ks_includes.screen_panel import ScreenPanel
from ks_includes.widgets.keypad import Keypad

STYLE = {"primary": "color3", "good": "color3", "slow": "color2", "fast": "color1", "": "color4"}
MARK = {"ok": "", "warn": "\u26a0 ", "bad": "\u2716 "}
COLOR = {"ok": None, "warn": "#ffb300", "bad": "#ff5252"}

GUIDES = os.path.expanduser("~/printer_data/guides")      # 3D guides, put there by tools/install-extras.sh
FPS = 10


def clip_file(name, kind):
    path = os.path.join(GUIDES, f"{name}.{kind}")
    return path if name and os.path.exists(path) else None


class Clip(Gtk.EventBox):
    """A silent, looping 3D guide. Shows its still picture at once; a single low-priority ffmpeg decodes the film in the background,
    already scaled, and the frames stay in memory. play=False never decodes: used while the printer is moving."""
    kept = {}       # frames of the last clips, so that going back and forth does not decode again

    def __init__(self, name, width, height, play=True, tapped=None):
        super().__init__(visible_window=False, halign=Gtk.Align.CENTER, valign=Gtk.Align.START)
        still = GdkPixbuf.Pixbuf.new_from_file_at_scale(clip_file(name, "jpg"), int(width), int(height), True)
        self.w, self.h = still.get_width(), still.get_height()
        self.key = (name, self.w, self.h)
        self.image = Gtk.Image.new_from_pixbuf(still)
        self.add(self.image)
        if tapped:
            self.connect("button-release-event", lambda *a: tapped(name))
        self.process, self.timer, self.at, self.closed = None, None, 0, False
        self.frames, self.complete = self.kept.get(self.key), True
        settings = Gtk.Settings.get_default()
        play = play and (settings is None or settings.get_property("gtk-enable-animations"))
        if play and self.frames is None and clip_file(name, "mp4"):
            self.frames, self.complete = [], False
            threading.Thread(target=self.decode, args=(clip_file(name, "mp4"),), daemon=True).start()
        if play and self.frames is not None:
            self.timer = GLib.timeout_add(1000 // FPS, self.tick)

    def decode(self, path):
        size = self.w * self.h * 3
        try:
            self.process = subprocess.Popen(
                ["nice", "-n", "15", "ffmpeg", "-nostdin", "-loglevel", "error", "-threads", "1", "-i", path, "-an", "-vf",
                 f"fps={FPS},scale={self.w}:{self.h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
            with self.process.stdout as out:
                while not self.closed:
                    data = out.read(size)
                    if len(data) < size:
                        break
                    self.frames.append(GLib.Bytes.new(data))
            if self.closed:
                self.process.kill()
            elif self.process.wait() == 0 and self.frames:
                self.complete = True
                self.kept[self.key] = self.frames
                while len(self.kept) > 2:
                    self.kept.pop(next(iter(self.kept)))
            else:
                self.closed = True      # keeps the picture that is showing
            self.process.wait()
        except Exception:
            logging.exception("cal_wizard: cannot play %s", path)
            self.closed = True

    def tick(self):
        if self.closed:
            self.timer = None
            return False
        if self.at < len(self.frames):
            self.image.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(
                self.frames[self.at], GdkPixbuf.Colorspace.RGB, False, 8, self.w, self.h, self.w * 3))
            self.at += 1
        elif self.complete and self.frames:
            self.at = 0
        return True

    def close(self):
        self.closed = True
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None


class Panel(ScreenPanel):
    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title or "Calibration", **kwargs)
        self.timer = None
        self.state = {}
        self.guard = {}         # printer.printer_guard: open problems
        self.drawn = None       # what is on the page now
        self.sent = None        # seq that was answered; its buttons stay grey
        self.group = None
        self.waiting = False
        self.asked_at = 0.
        self.clip = None        # the guide on the page
        self.big = None         # name of the guide that fills the page
        self.guides = None      # group shown in the guide browser, '' = its groups
        try:
            with open(os.path.join(GUIDES, "guides.json"), encoding="utf-8") as f:
                self.library = {n: g for n, g in json.load(f).items() if clip_file(n, "jpg")}
        except (OSError, ValueError):
            self.library = {}
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, hexpand=True, vexpand=True)
        self.content.add(self.box)
        self.message("Reading the printer...")

    # ---- talking to Klipper ------------------------------------------------
    def activate(self):
        self.drawn = None
        self.poll()
        if self.timer is None:
            self.timer = GLib.timeout_add(500, self.poll)

    def deactivate(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        self.drop_clip()

    def poll(self):
        # a lost reply must not stop the page for good
        if not self.waiting or time.monotonic() - self.asked_at > 5.:
            self.waiting = bool(self._screen._ws.send_method(
                "printer.objects.query", {"objects": {"cal_wizard": None, "printer_guard": None}}, self.received))
            self.asked_at = time.monotonic()
        return True

    def received(self, result, *args):
        self.waiting = False
        if "result" not in result:
            return
        state = result["result"].get("status", {}).get("cal_wizard")
        if not state:
            self.drawn = None
            self.message("The calibration wizards are not installed in Klipper.\nRun tools/install-extras.sh")
            return
        self.state = state
        self.guard = result["result"]["status"].get("printer_guard") or {}
        self.show_state()

    def send(self, args, seq=None):
        if seq is not None:
            if self.sent == seq:
                return
            self.sent = seq
            args = f"{args} SEQ={seq}"
            self.box.set_sensitive(False)
        self._screen._ws.api.gcode_script(f"CAL_WIZARD {args}", self.answered)

    def answered(self, result, *args):
        # Klipper refused the command: let the user try again. The error itself pops up by itself
        if "error" in result:
            self.sent = None
            self.drawn = None
            self.box.set_sensitive(True)

    def stop(self, widget=None):
        if self.state.get("state") == "busy":
            # goes past the G-code queue, so it works while the printer is moving
            self._screen._ws.send_method("printer.cal_wizard.stop", {})
        else:
            self.send("CANCEL=1")

    def back(self):
        if self.big is not None:
            self.enlarge(None)
            return True
        if self.guides is not None and self.state.get("state") == "idle":
            self.guides = "" if self.guides else None
            self.drawn = None
            self.show_state()
            return True
        if self.group is not None and self.state.get("state") == "idle":
            self.group = None
            self.drawn = None
            self.show_state()
            return True
        # leaving the page does not stop the wizard; it is still there on return
        return False

    # ---- drawing -----------------------------------------------------------------
    def show_state(self):
        s = self.state
        if self.drawn and s["seq"] != self.drawn[0]:
            self.big = None         # the wizard went on: show that
        key = (s["seq"], s["state"], self.big, self.guides, self.group, self.printing(), self.guard.get("vibration_check"),
               tuple((i["code"], i["count"]) for i in self.guard.get("issues", [])))
        if s["state"] == "busy" and self.drawn and self.drawn[1] == "busy":
            self.update_busy()
            return
        if key == self.drawn:
            return
        self.drawn = key
        self.box.set_sensitive(True)
        if self.clip is not None and self.clip.get_parent() is not None:
            self.clip.get_parent().remove(self.clip)    # or GTK destroys it together with the old page
        for child in self.box.get_children():
            self.box.remove(child)
        if self.big is not None:
            self.draw_big()
        elif s["state"] == "idle" and self.guides is not None:
            self.draw_guides()
        elif s["state"] == "idle":
            self.draw_list()
        elif s["state"] == "busy":
            self.draw_busy()
        else:
            self.draw_step()
        self.box.show_all()

    def message(self, text):
        for child in self.box.get_children():
            self.box.remove(child)
        self.box.add(self.text(text))
        self.box.show_all()

    def text(self, text, big=False, color=None):
        label = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, hexpand=True, xalign=0.)
        t = GLib.markup_escape_text(text)
        if color:
            t = f"<span foreground='{color}'>{t}</span>"
        label.set_markup(f"<big><b>{t}</b></big>" if big else t)
        return label

    def button(self, label, style, callback, *args, icon=None, lines=2):
        b = self._gtk.Button(icon, label, style, self._gtk.bsidescale, Gtk.PositionType.LEFT, lines)
        b.set_vexpand(False)
        b.set_size_request(-1, int(self._gtk.font_size * 3.2))
        b.connect("clicked", callback, *args)
        return b

    def scrolled(self, child):
        scroll = self._gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.add(child)
        return scroll

    # ---- 3D guides -----------------------------------------------------------------
    def drop_clip(self):
        if self.clip is not None:
            self.clip.close()
            self.clip = None

    def show_clip(self, name, width, height, play=True):
        """The widget for a guide, or None if there is no such file. The same one goes on running if only the text changed."""
        if not clip_file(name, "jpg"):
            self.drop_clip()
            return None
        # a print needs the processor more; the live first-layer wizard and the guides then show the still picture
        play = play and self._printer.get_stat("print_stats", "state") != "printing"
        old = self.clip
        if old is not None and not old.closed and old.asked == (name, int(width), int(height), play):
            if old.get_parent() is not None:
                old.get_parent().remove(old)
            return old
        self.drop_clip()
        try:
            self.clip = Clip(name, width, height, play, self.enlarge if self.big is None and play else None)
        except GLib.Error:
            logging.exception("cal_wizard: cannot show guide %s", name)
            return None
        self.clip.asked = (name, int(width), int(height), play)
        return self.clip

    def enlarge(self, name):
        self.big = name
        self.drawn = None
        self.show_state()

    def draw_big(self):
        clip = self.show_clip(self.big, self._gtk.content_width * .98, self._gtk.content_height - self._gtk.font_size * 7.5)
        if clip is not None:
            self.box.add(clip)
        words = self.text(self.library.get(self.big, {}).get("caption", ""))
        words.set_vexpand(True)
        self.box.add(words)
        self.box.add(self.button("Close", "color4", lambda b: self.enlarge(None), icon="arrow-left", lines=1))

    def thumb(self, name, width):
        """Small still picture that opens the guide, or None."""
        path = clip_file(name, "jpg")
        if not path:
            return None
        try:
            image = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, int(width), -1, True))
        except GLib.Error:
            return None
        b = Gtk.Button(image=image, always_show_image=True, valign=Gtk.Align.CENTER)
        b.connect("clicked", lambda w: self.enlarge(name))
        return b

    def browse(self, group):
        self.guides = group
        self.show_state()

    def draw_guides(self):
        self.drop_clip()
        self.box.add(self.text(self.guides or "Guides", big=True))
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=8, row_spacing=8)
        if not self.guides:
            for i, group in enumerate(dict.fromkeys(g["group"] for g in self.library.values())):
                count = sum(1 for g in self.library.values() if g["group"] == group)
                grid.attach(self.button(f"{group}\n{count} guides", "color4", lambda b, g=group: self.browse(g)), i % 2, i // 2, 1, 1)
        else:
            for i, (name, g) in enumerate((n, g) for n, g in self.library.items() if g["group"] == self.guides):
                cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                picture = self.thumb(name, self._gtk.content_width * .265)
                if picture is not None:
                    cell.add(picture)
                title = self.text(g["title"])
                title.set_xalign(.5)
                cell.add(title)
                grid.attach(cell, i % 3, i // 3, 1, 1)
        self.box.add(self.scrolled(grid))

    # the list of wizards
    def draw_list(self):
        self.drop_clip()
        s = self.state
        wizards = s.get("wizards", [])
        if s.get("warning"):
            self.box.add(self.text(s["warning"], color=COLOR["warn"]))
        if s.get("restart_needed") and not self.printing():
            self.box.add(self.button("Restart Klipper to use the saved values", "color1", self.restart, icon="refresh"))
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        if self.group is None:
            for issue in self.guard.get("issues", []):
                page.add(self.issue_row(issue))
            # the live first-layer wizard needs a print, so it is not a step of the setup
            steps = [w["done"] for w in wizards if w["group"] != "Printing"]
            page.add(self.button(
                f"Guided setup ({sum(1 for d in steps if d)} of {len(steps)} done)", "color3",
                lambda w: self.send("START=setup"), icon="complete"))
            if self.library:
                page.add(self.button("Guides: watch how it is done", "color2", lambda b: self.browse(""), icon="info", lines=1))
            grid = Gtk.Grid(column_homogeneous=True, column_spacing=5, row_spacing=5)
            groups = list(dict.fromkeys(w["group"] for w in wizards))
            for i, group in enumerate(groups):
                members = [w for w in wizards if w["group"] == group]
                done = sum(1 for w in members if w["done"])
                grid.attach(self.button(f"{group}\n{done} of {len(members)} done", "color4", self.open_group, group),
                            i % 2, i // 2, 1, 1)
            page.add(grid)
        else:
            for w in (w for w in wizards if w["group"] == self.group):
                row = Gtk.Box(spacing=10)
                picture = self.thumb(w.get("clip"), self._gtk.content_width * .2)
                if picture is not None:
                    row.add(picture)
                words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
                words.add(self.text(w["title"], big=True))
                words.add(self.text(f"{w['about']} About {w['minutes']} min."))
                if w["done"]:
                    when = time.strftime("%Y-%m-%d", time.localtime(w["done"]))
                    words.add(self.text(f"Last done {when}: {w['summary']}", color="#81c784"))
                row.add(words)
                start = self.button("Start", "color3", lambda b, name=w["name"]: self.send(f"START={name}"), lines=1)
                start.set_hexpand(False)
                start.set_size_request(int(self._gtk.content_width * .18), int(self._gtk.font_size * 4))
                row.add(start)
                page.add(row)
                page.add(Gtk.Separator())
            if self.group == "Vibration" and self.guard:
                on = self.guard.get("vibration_check")
                page.add(self.button("Check before every print: " + ("on" if on else "off"), "color3" if on else "color4",
                                     lambda b: self.guard_send(f"VIBRATION={0 if on else 1}"), lines=1))
        self.box.add(self.scrolled(page))

    # something the printer guard found
    def issue_row(self, issue):
        row = Gtk.Box(spacing=10)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        words.add(self.text(MARK["bad" if issue["level"] == "act" else "warn"] + issue["title"], big=True,
                            color=COLOR["bad" if issue["level"] == "act" else "warn"]))
        words.add(self.text(issue["text"]))
        row.add(words)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, valign=Gtk.Align.CENTER)
        actions = [("Dismiss", "color4", "CLEAR")]
        if (issue["wizard"] or issue["command"]) and not self.printing():
            label = next((w["title"] for w in self.state.get("wizards", []) if w["name"] == issue["wizard"]), None)
            actions.insert(0, (label or ("Load it" if issue["command"].startswith("MMU_PRELOAD") else "Fix"), "color3", "FIX"))
        for label, style, verb in actions:
            b = self.button(label, style, lambda b, v=verb: self.guard_send(f"{v}={issue['code']}"))
            b.set_hexpand(False)
            b.set_size_request(int(self._gtk.content_width * .24), int(self._gtk.font_size * 3.2))
            side.add(b)
        if clip_file(issue.get("clip"), "jpg"):
            b = self.button("Show me", "color2", lambda b: self.enlarge(issue["clip"]), lines=1)
            b.set_hexpand(False)
            side.add(b)
        row.add(side)
        return row

    def guard_send(self, args):
        self._screen._ws.api.gcode_script(f"PRINTER_GUARD {args}")

    def open_group(self, widget, group):
        self.group = group
        self.show_state()

    def printing(self):
        return self._printer.get_stat("print_stats", "state") in ("printing", "paused")

    def restart(self, widget):
        # the button may still be on screen from before the print started
        if self.printing():
            self._screen.show_popup_message("Not during a print")
            return
        self._screen._ws.api.gcode_script("RESTART")

    # moving or heating
    def draw_busy(self):
        self.box.add(self.text(self.state["title"], big=True))
        middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15, vexpand=True, valign=Gtk.Align.CENTER)
        # a still picture only: decoding a film would compete with Klipper while it moves or measures
        clip = self.show_clip(self.state.get("clip"), self._gtk.content_width * .6, self._gtk.content_height * .45, play=False)
        if clip is not None:
            middle.add(clip)
        self.labels["detail"] = self.text("")
        self.labels["detail"].set_xalign(.5)
        self.labels["bar"] = Gtk.ProgressBar(hexpand=True)
        middle.add(self.labels["detail"])
        middle.add(self.labels["bar"])
        self.box.add(middle)
        self.labels["stop"] = self.button("Stop", "color1", self.stop, icon="stop", lines=1)
        self.box.add(self.labels["stop"])
        self.update_busy()

    def update_busy(self):
        s = self.state
        if s["stopping"]:
            self.labels["detail"].set_text("Stopping after this move...")
            self.labels["stop"].set_sensitive(False)
            return
        self.labels["detail"].set_text(s["detail"])
        if s["progress"] is None:
            self.labels["bar"].pulse()
        else:
            self.labels["bar"].set_fraction(max(0., min(1., s["progress"])))

    # a question or a result
    def draw_step(self):
        s, seq = self.state, self.state["seq"]
        head = {"done": "Done: ", "error": "Problem: ", "cancelled": "Stopped: "}.get(s["state"], "")
        self.box.add(self.text(head + s["title"], big=True, color=COLOR["bad"] if s["state"] == "error" else None))
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        if s["text"]:
            info.add(self.text(s["text"]))
        for r in s["rows"]:
            line = Gtk.Box(spacing=10)
            line.add(self.text(MARK.get(r["state"], "") + r["name"], color=COLOR.get(r["state"])))
            value = self.text(r["value"], color=COLOR.get(r["state"]))
            value.set_xalign(1.)
            line.add(value)
            info.add(line)
        if s["image"] and os.path.exists(s["image"]):
            try:
                pic = self._gtk.PixbufFromFile(s["image"], self._gtk.content_width * .95, self._gtk.content_height * .8)
                info.add(Gtk.Image.new_from_pixbuf(pic))
            except Exception:
                logging.exception("cal_wizard: cannot show the graph")
        page, many = self.scrolled(info), len(s["choices"]) > 4 or s["number"]
        has_graph = s["image"] and os.path.exists(s["image"])
        if has_graph:
            self.drop_clip()
        clip = None if has_graph else self.show_clip(s.get("clip"), self._gtk.content_width * .45,
                                                     self._gtk.content_height * (.28 if len(s["choices"]) > 9 else .36 if many else .46))
        if clip is None:
            self.box.add(page)
        else:
            both = Gtk.Box(spacing=12, vexpand=True)
            both.add(clip)
            both.add(page)
            self.box.add(both)
        if s["number"]:
            self.draw_number(s["number"], seq)
        choices = s["choices"]
        if choices:
            columns = 1 if len(choices) == 1 else 3 if len(choices) in (3, 5, 6) or len(choices) > 8 else 2
            grid = Gtk.Grid(column_homogeneous=True, column_spacing=5, row_spacing=5)
            for i, c in enumerate(choices):
                b = self.button(c["label"], STYLE.get(c["style"], "color4"), lambda w, a=c["id"]: self.send(f"ANSWER={a}", seq))
                if len(choices) <= 6:       # room for big targets: these are pressed while looking at the printer
                    b.set_size_request(-1, int(self._gtk.font_size * 4.5))
                grid.attach(b, i % columns, i // columns, 1, 1)
            if len(choices) > 9:
                scroll = self.scrolled(grid)
                scroll.set_min_content_height(int(self._gtk.content_height * (.45 if clip is None else .38)))
                self.box.add(scroll)
            else:
                self.box.add(grid)
        if s["state"] == "ask":
            self.box.add(self.button("Stop this wizard", "color1", self.stop, icon="stop", lines=1))

    def draw_number(self, n, seq):
        row = Gtk.Grid(column_homogeneous=True, column_spacing=5)
        step = n["step"]
        for i, d in ((0, -10 * step), (1, -step), (4, step), (5, 10 * step)):
            row.attach(self.button(f"{d:+g}", "color4", lambda w, d=d: self.send(f"ADJUST={d:g}", seq), lines=1), i, 0, 1, 1)
        row.attach(self.button(f"{n['value']:g} {n['unit']}", "color2", self.type_number, n, seq, lines=1), 2, 0, 2, 1)
        self.box.add(row)
        self.box.add(self.button(f"Use {n['value']:g} {n['unit']}", "color3",
                                 lambda w: self.send("ANSWER=ok", seq), icon="complete", lines=1))

    def type_number(self, widget, n, seq):
        self.drop_clip()
        for child in self.box.get_children():
            self.box.remove(child)
        self.box.add(self.text(f"{n['min']:g} to {n['max']:g} {n['unit']}"))

        def ok(value):
            if not n["min"] <= value <= n["max"]:
                self._screen.show_popup_message(f"Between {n['min']:g} and {n['max']:g} {n['unit']}")
                return
            self.send(f"VALUE={value:g}", seq)

        def cancel(widget):
            self.drawn = None
            self.show_state()
        self.box.add(Keypad(self._screen, ok, cancel, entry_max=8))
        self.box.show_all()
