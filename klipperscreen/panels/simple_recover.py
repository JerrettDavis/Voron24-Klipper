from gi.repository import Gtk, Pango

from panels.bt_lanes import lane_name
from panels.simple_core import SimplePanel
from panels.simple_state import can_resume_recovered, mmu_locked, selected_filament


class Panel(SimplePanel):
    """A paused print with a filament fault: the reason in full, and the repair steps in order.

    Every step is one of the printer's own macros (Happy Hare's, and MMU_LOAD_RETRY from mmu_recovery.cfg), confirmed
    first. Resume stays on the print page and unlocks only when Happy Hare reports nothing wrong."""

    def __init__(self, screen, title):
        super().__init__(screen, title or "Fix filament")
        self.set_title("Fix filament")
        self.lane = self.label("", "simple-state")
        self.body.pack_start(self.lane, False, False, 0)
        self.reason = Gtk.Label(xalign=0, yalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=60, width_chars=56,
                                lines=3, ellipsize=Pango.EllipsizeMode.END)
        self.body.pack_start(self.reason, False, False, 0)
        self.hint = self.label("", "simple-muted", True)
        self.hint.set_width_chars(56)
        self.body.pack_start(self.hint, False, False, 0)
        self.steps = []
        for name, detail, script, question in (
            ("1. Unlock", "Releases Happy Hare and reheats the nozzle", "MMU_UNLOCK",
             "Unlock the MMU and reheat the nozzle?"),
            ("2a. Load again", "Toolhead moves over the purge bucket and reloads", "MMU_LOAD_RETRY",
             "Keep clear: the toolhead will move and reload filament. Continue?"),
            ("2b. Or mark it loaded", "Only if the filament already reaches the nozzle", "MMU_RECOVER LOADED=1",
             "Tell Happy Hare the filament is loaded to the nozzle?"),
        ):
            button = self.button(name, detail, lambda widget, s=script, q=question: self.confirm(s, q))
            button.set_size_request(-1, 56)
            self.steps.append(button)
            self.body.pack_start(button, False, False, 0)
        self.done = self.button("Back to the print", "", lambda widget: self._screen._menu_go_back())
        self.done.set_size_request(-1, 56)
        self.body.pack_end(self.done, False, False, 0)

    def paused(self):
        return self.status().get("print_stats", {}).get("state") == "paused"

    def confirm(self, script, question):
        if not self.paused():
            self._screen.show_popup_message("These steps are for a paused print.", 2)
            return
        buttons = [{"name": "Go back", "response": Gtk.ResponseType.CANCEL, "style": "dialog-secondary"},
                   {"name": "Continue", "response": Gtk.ResponseType.OK, "style": "dialog-primary"}]
        label = Gtk.Label(label=question, wrap=True, vexpand=True)
        self._gtk.Dialog("Fix filament", buttons, label, self.confirmed, script)

    def confirmed(self, dialog, response, script):
        self._gtk.remove_dialog(dialog)
        if response != Gtk.ResponseType.OK:
            return
        if not self.paused():
            self._screen.show_popup_message("The print is no longer paused. Nothing was sent.", 2)
            return
        self._screen._send_action(None, "printer.gcode.script", {"script": script})

    def render(self):
        super().render()
        status = self.status()
        mmu = status.get("mmu") or {}
        stats = status.get("print_stats", {})
        filament = selected_filament(mmu)
        lane = lane_name(filament["gate"]) if filament["gate"] is not None else "Lane unknown"
        fixed = can_resume_recovered(status)
        self.banner.hide()
        self.text(self.lane, f"{lane}: {filament['name']}")
        self.text(self.reason, "Nothing is blocking the print. Go back and resume." if fixed else
                  str(mmu.get("reason_for_pause") or stats.get("message") or self.fault or "Filament needs attention"))
        ready = self.paused() and mmu.get("action") == "Idle" and not self.fault
        unlock, load, mark = self.steps
        unlock.set_sensitive(ready and mmu_locked(mmu))
        load.set_sensitive(ready and not fixed)                     # the macro unlocks by itself if need be
        mark.set_sensitive(ready and not fixed and not mmu_locked(mmu))
        self.text(self.hint, "These steps work only while the print is paused." if not self.paused() else
                  "Filament is in the nozzle. Check it, then go back and resume." if fixed else
                  "First clear any broken filament and check the lane's feeder has gripped the end of the filament.")
