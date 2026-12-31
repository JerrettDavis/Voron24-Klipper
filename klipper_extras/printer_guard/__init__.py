# Watches the printer, repairs what is safe to repair, and explains the rest.
#
#   PRINTER_GUARD                 list open problems
#   PRINTER_GUARD FIX=<code>      start the wizard or command that belongs to a problem
#   PRINTER_GUARD CLEAR=<code>    dismiss one, CLEAR=all dismisses all
#   PRINTER_GUARD VIBRATION=0|1   check vibration before every print (saved)
#   VIBRATION_CHECK               compare the resonances with the baseline now
#
# Rules it keeps: it never restarts Klipper and never resumes a paused print. The one heater it switches on is the nozzle, for
# the hot clean when a probing command you started failed twice, and the old target is put back. Every repair is reported.
# Its own failures are logged and never reach the print.
# Connection errors at start-up are handled outside Klipper, by moonraker_components/printer_guard.py.
import json, logging, os, time

from ..cal_wizard.runtime import Runtime
from .rules import explain, clip_for
from .vibration import Vibration

MARK = "Printer guard: "
PROBING = ('_BASE_QUAD_GANTRY_LEVEL', '_BASE_BED_MESH_CALIBRATE')    # Klippain's names for the stock commands
# Hot clean: scrub at the material's temperature, held between these, and probe no hotter than Tap allows (it touches the bed)
MELT_MIN, MELT_MAX, MELT_UNKNOWN, PROBE_MAX = 220., 250., 240., 150.


class PrinterGuard:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.cal = self.printer.load_object(config, 'cal_wizard')
        self.probe_retries = config.getint('probe_retries', 1, minval=0, maxval=2)
        self.deep_clean = config.getboolean('deep_clean', True)
        self.dialogs = config.getboolean('dialogs', True)
        self.notifier = config.get('notifier', '')
        self.vibration_on = config.getboolean('vibration_check', False)
        folder = os.path.dirname(os.path.abspath(self.printer.get_start_args()['config_file']))
        self.path = os.path.join(folder, 'printer_health.json')
        self.health = {}
        try:
            with open(self.path, encoding='utf-8') as f:
                loaded = json.load(f)
            self.health = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            pass
        self.issues, self.inbox, self.since, self.flips = {}, [], {}, {}
        self.dismissed = set()      # lane problems the person does not want to hear about until they were gone once
        self.explained_shutdown = False
        self.vibration = Vibration(self)
        self.snap = {}
        self._publish()
        self.gcode.register_output_handler(self._output)
        self.gcode.register_command('PRINTER_GUARD', self.cmd_PRINTER_GUARD, desc="Open problems: FIX= CLEAR= VIBRATION=0|1")
        self.gcode.register_command('VIBRATION_CHECK', self.cmd_VIBRATION_CHECK, desc="Compare the resonances with the baseline")
        self.printer.register_event_handler('klippy:ready', self._ready)

    def _ready(self):
        # after klippy:connect, when the macros have renamed the stock commands
        for name in PROBING:
            old = self.gcode.register_command(name, None)
            if old is not None:
                self.gcode.register_command(name, lambda gcmd, old=old, name=name: self._probe_again(gcmd, old, name))
        self.mmu = self.printer.lookup_object('mmu', None)
        if self.mmu is not None:
            self._mmu_error = self.mmu.handle_mmu_error
            self.mmu.handle_mmu_error = self._explain_mmu
        self.printer.register_event_handler('mmu:mmu_resumed', lambda *a: self._clear_like('mmu_'))
        self.follow = self.printer.lookup_object('bt_follow', None)
        self.reactor.register_timer(self._tick, self.reactor.monotonic() + 5.)

    # ---- the list of problems ---------------------------------------------------
    def _publish(self):
        base = self.health.get('baseline') or {}
        self.snap = {'issues': sorted(self.issues.values(), key=lambda i: (i['level'] != 'act', -i['last'])),
                     'vibration_check': self.vibration_on, 'baseline_time': base.get('time', 0),
                     'last_vibration': dict((self.health.get('checks') or [{}])[-1])}

    def get_status(self, eventtime):
        return self.snap

    def save_health(self):
        try:
            with open(self.path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(self.health, f, indent=1, sort_keys=True)
            os.replace(self.path + '.tmp', self.path)
        except Exception:
            logging.exception("printer_guard: cannot write %s", self.path)
        self._publish()

    def raise_issue(self, code, level, title, text, wizard='', command='', tell=True, passing=False):
        """passing: made from a message, so nothing tells when it is over."""
        now, old = int(time.time()), self.issues.get(code)
        again = old is None or now - old['last'] > 60
        self.issues[code] = {'code': code, 'level': level, 'title': title, 'text': text, 'wizard': wizard, 'command': command,
                             'clip': clip_for(code), 'passing': passing,
                             'first': old['first'] if old else now, 'last': now, 
                             # Happy Hare reports the same failure more than once
                             'count': old['count'] + (now - old['last'] > 5) if old else 1}
        self._publish()
        if again:
            if level == 'act':
                self._notify(self.issues[code])
            if tell:
                self._tell(self.issues[code])

    def clear(self, code):
        if self.issues.pop(code, None) is not None:
            self._publish()

    def _clear_like(self, prefix):
        for code in [c for c in self.issues if c.startswith(prefix)]:
            self.clear(code)

    def _fix_words(self, i):
        if i['wizard'] in self.cal.wizards:
            return "Wizard: %s (Calibrate page, or PRINTER_GUARD FIX=%s)" % (self.cal.wizards[i['wizard']].title, i['code'])
        return "Fix: %s (or PRINTER_GUARD FIX=%s)" % (i['command'], i['code']) if i['command'] else ''

    def _notify(self, i):
        if not self.notifier:
            return
        try:
            self.printer.lookup_object('webhooks').call_remote_method('notify', name=self.notifier, message="%s. %s" % (i['title'], i['text']))
        except Exception:
            logging.exception("printer_guard: notifier '%s' failed", self.notifier)

    def _tell(self, i):
        self.gcode.respond_info('\n'.join(x for x in (MARK + i['title'] + ". " + i['text'], self._fix_words(i)) if x))
        if i['level'] == 'act' and self.dialogs and not self.printing() and self.cal.snap['state'] == 'idle' and not self._mmu_paused():
            send = lambda s: self.gcode.respond_raw('// action:' + s)
            send('prompt_begin ' + i['title'])
            send('prompt_text ' + i['text'])
            if i['wizard'] in self.cal.wizards:
                send('prompt_footer_button %s|PRINTER_GUARD FIX=%s PROMPT=1|primary' % (self.cal.wizards[i['wizard']].title, i['code']))
            elif i['command']:
                send('prompt_footer_button %s|PRINTER_GUARD FIX=%s PROMPT=1|primary' % (i['command'], i['code']))
            send('prompt_footer_button Later|RESPOND TYPE=command MSG=action:prompt_end')
            send('prompt_show')

    # ---- what is going on
    def printing(self):
        return self.printer.lookup_object('print_stats').get_status(self.reactor.monotonic())['state'] in ('printing', 'paused')

    def _mmu_paused(self):
        return self.mmu is not None and self.mmu.is_mmu_paused()

    # ---- messages ---------------------------------------------------------------------
    def _output(self, msg):
        # runs inside every console line: only remember it here, never raise, never run G-code
        try:
            if self.cal.capture is None and MARK not in msg and 'action:' not in msg and len(self.inbox) < 50:
                self.inbox.append(msg)
        except Exception:
            logging.exception("printer_guard: output")

    def _read_inbox(self):
        inbox, self.inbox = self.inbox, []
        for msg in inbox:
            if 'Occurred when changing tool' in msg and msg.rstrip().endswith('Retrying...'):
                # Happy Hare is already repeating it. If that fails too, it pauses and _explain_mmu hears of it
                self._repaired('mmu')
                continue
            is_error = msg.startswith('!!') or '\n!!' in msg
            found = explain(msg, info_only=not is_error)
            if found:
                self.raise_issue(passing=True, **found)

    def _explain_shutdown(self):
        msg, state = self.printer.get_state_message()
        found = explain(msg) if state == 'shutdown' else None
        if found:
            # every screen shows the state message
            self.printer.update_error_msg(msg, "%s\n\n%s. %s" % (msg.rstrip(), found['title'], found['text']))
            self.raise_issue(**found)

    def _explain_mmu(self, reason, *args, **kwargs):
        try:
            found = explain(str(reason))
            if found:
                self.raise_issue(tell=False, **found)
                # ends up in Happy Hare's own dialog. Its macro cannot carry quotes, ; or #
                advice = found['text'].replace('"', '').replace("'", '').replace(';', ',').replace('#', '')
                reason = "%s\nWhat to do: %s" % (str(reason).rstrip(), advice)
        except Exception:
            logging.exception("printer_guard: MMU advice")
        return self._mmu_error(reason, *args, **kwargs)

    # ---- probing ---------------------------------------------------------------------------
    def _probe_again(self, gcmd, run, name):
        """A failed probing is tried again after a quick wipe, then once more after a hot clean, then the error stands."""
        left = self.probe_retries
        deep = self.deep_clean and left > 0
        target = None           # the nozzle target to put back after a hot clean
        try:
            while True:
                try:
                    result = run(gcmd)
                except self.printer.command_error as e:
                    if ((left <= 0 and not deep) or 'exceed samples_tolerance' not in str(e) or self.printer.is_shutdown()
                            or self.cal.stop_flag):
                        raise
                    # Klipper closes the failed probing session on this event, which it sends only for errors that end a
                    # command. Without it the next try stops with "probe session mismatch"
                    self.printer.send_event('gcode:command_error')
                    if left > 0:
                        left -= 1
                        try:
                            self.gcode.respond_info(MARK + "the probe readings do not agree. Wiping the nozzle and trying once more.")
                            self._wipe()
                        except Exception:
                            logging.exception("printer_guard: wipe before the second try")
                            raise e
                        continue
                    deep = False
                    try:
                        target = self.printer.lookup_object('extruder').get_status(self.reactor.monotonic())['target']
                        self.gcode.respond_info(MARK + "still no agreement. Doing a hot clean, homing Z and trying again.")
                        self._hot_clean(target if 0 < target <= PROBE_MAX else PROBE_MAX)
                    except Exception:
                        logging.exception("printer_guard: hot clean")
                        raise e
                    continue
                self.clear('probe_scatter')
                self.clear('level_failed')
                if left < self.probe_retries:
                    hot = self.deep_clean and not deep
                    self._repaired('probe', "Probing worked after a hot clean." if hot else "The second try after wiping the nozzle worked.")
                return result
        finally:
            if target is not None and not self.printer.is_shutdown():
                self.gcode.run_script_from_command("M104 S%.0f" % target)

    def _melt_temperature(self, w):
        mmu = w.status('mmu')
        gate, temps = mmu.get('gate', -1), mmu.get('gate_temperature') or []
        wanted = temps[gate] if 0 <= gate < len(temps) else MELT_UNKNOWN
        return max(MELT_MIN, min(MELT_MAX, wanted))

    def _hot_clean(self, probe_temp):
        """Over the bucket, heat until the plastic is soft, scrub, then cool to probing temperature still scrubbing with
        the part fan on, and home Z again with the clean nozzle. Raises rather than go on with a hot nozzle."""
        w = Runtime(self.cal, None)
        if w.status('toolhead')['homed_axes'] != 'xyz':
            raise self.printer.command_error("not homed")
        temperature = lambda: w.status('extruder')['temperature']
        def wait_for(done, what, between):
            end = self.reactor.monotonic() + 420.
            for turn in range(400):
                if done(temperature()):
                    return
                if self.reactor.monotonic() > end:
                    break
                between()
            raise self.printer.command_error("hot clean: the nozzle did not %s" % what)
        scrub = lambda: w.gcode("WIPE_NOZZLE FORCE=1\nM400")     # M400: one scrub at a time, then look at the temperature
        melt = self._melt_temperature(w)
        fan = w.status('fan').get('speed', 0.)
        w.gcode("SAVE_GCODE_STATE NAME=printer_guard")
        try:
            w.go_centre(30.)
            if self.printer.lookup_object('gcode_macro _BUCKET_GOTO', None) is not None:
                w.gcode("_BUCKET_GOTO")
            w.gcode("M104 S%.0f" % melt)
            wait_for(lambda t: t >= melt - 3., "heat up", lambda: w.pause(1.))
            scrub()
            scrub()
            w.gcode("M104 S%.0f\nM106 S255" % probe_temp)
            wait_for(lambda t: t <= probe_temp + 3., "cool down", lambda: (scrub(), w.pause(1.)))
            w.go_centre(30.)
        finally:
            w.gc.run_script_from_command("M106 S%d" % round(fan * 255))
            w.gc.run_script_from_command("RESTORE_GCODE_STATE NAME=printer_guard")
        w.gcode("G28 Z")

    def _wipe(self):
        w = Runtime(self.cal, None)
        if w.status('toolhead')['homed_axes'] != 'xyz':
            raise self.printer.command_error("not homed")
        w.gcode("SAVE_GCODE_STATE NAME=printer_guard")
        try:
            w.go_centre(30.)
            if self.printer.lookup_object('gcode_macro WIPE_NOZZLE', None) is not None:
                w.gcode("WIPE_NOZZLE FORCE=1")
            w.go_centre(30.)
        finally:
            w.gc.run_script_from_command("RESTORE_GCODE_STATE NAME=printer_guard")

    def _repaired(self, what, text=''):
        now = int(time.time())
        past = [r for r in self.health.get('repairs', []) if now - r['time'] < 7 * 86400][-40:]
        past.append({'time': now, 'what': what})
        self.health['repairs'] = past
        self.save_health()
        if text:
            self.gcode.respond_info(MARK + text)
        n = sum(r['what'] == what for r in past)
        if what == 'probe' and n >= 3:
            self.raise_issue(code='probe_dirty', level='warn', title="The probe needed a second try %d times this week" % n,
                             text="It still works, but look at it soon: clean the nozzle and the brush, and check that the toolhead does "
                             "not wobble.", wizard='level')
        if what == 'mmu' and n >= 3:
            self.raise_issue(code='changer_retries', level='warn', title="Tool changes needed a second try %d times this week" % n,
                             text="They were repeated by themselves. Check for a spool that does not turn freely, then the servo grip.",
                             wizard='servo')

    # ---- once a second -----------------------------------------------------------------------
    def _tick(self, eventtime):
        try:
            if self.printer.is_shutdown():
                if not self.explained_shutdown:
                    self.explained_shutdown = True
                    self._explain_shutdown()
                return eventtime + 5.
            if self.cal.capture is None:
                self._read_inbox()
                self._forget_solved()
                self._watch_lanes(eventtime)
                if self.vibration.followed and not self.printing():
                    script = self.vibration.restore()
                    if script:
                        self.reactor.register_callback(lambda et: self._run(script))
        except Exception:
            logging.exception("printer_guard: tick")
        return eventtime + 1.

    def _run(self, script):
        try:
            self.gcode.run_script(script)
            self.gcode.respond_info(MARK + "the print is over, the saved vibration filter is back.")
        except Exception:
            logging.exception("printer_guard: %s", script)

    def _forget_solved(self):
        for i in list(self.issues.values()):
            if self.cal.history.data.get(i['wizard'], {}).get('time', 0) > i['last']:
                self.clear(i['code'])
            elif i['passing'] and i['level'] == 'warn' and time.time() - i['last'] > 600:
                self.clear(i['code'])
        if 'not_homed' in self.issues and self.printer.lookup_object('toolhead').get_status(self.reactor.monotonic())['homed_axes'] == 'xyz':
            self.clear('not_homed')

    # ---- lane switches ---------------------------------------------------------------------------
    def _lane_state(self, gate):
        """(entry, exit) switch of a gate: True = filament, None = no switch."""
        return (self.mmu.sensor_manager.check_gate_sensor(self.follow.c.SENSOR_ENTRY_PREFIX, gate),
                self.follow.exit_state(self.follow.lanes[gate]))

    def _watch_lanes(self, now):
        mmu, f = self.mmu, self.follow
        if mmu is None or f is None or not mmu.is_enabled:
            return
        if self.printing() or self.cal.gen is not None or self.gcode.get_mutex().test() or mmu.action != f.c.ACTION_IDLE:
            self.since, self.flips = {}, {}
            return
        for gate, lane in enumerate(f.lanes):
            if lane < 0:
                continue
            drift = f.drift(gate)
            entry, leaving = state = self._lane_state(gate)
            old, changes = self.flips.get(gate, (state, []))
            changes = [t for t in changes if now - t < 20.] + ([now] if old != state else [])
            self.flips[gate] = (state, changes)
            empty = mmu.gate_status[gate] == f.c.GATE_EMPTY
            problems = {
                'lane_flicker_%d' % gate: (len(changes) >= 6, 0., dict(
                    level='act', title="The switches of gate %d flicker" % gate, wizard='lane_switches',
                    text="They changed %d times in 20 seconds without a load. The trigger point is too close, or a plug is loose." % len(changes))),
                'lane_exit_%d' % gate: (leaving is True and entry is False, 5., dict(
                    level='act', title="Gate %d: the switch behind the feeder stays on" % gate, wizard='lane_switches',
                    text="It reports filament, but there is none at the entry. If the lane is empty, the switch does not release and "
                    "needs adjusting. If the spool ran out, take the rest out first.")),
                'lane_entry_%d' % gate: (entry is True and leaving is False and empty, 60., dict(
                    level='act', title="Gate %d: the entry switch stays on" % gate, wizard='lane_switches',
                    text="The filament was removed or never reached the feeder, but the entry switch still reports it. If the lane is "
                    "empty, the switch needs adjusting. If filament is in it, push it in further.")),
                'lane_unknown_%d' % gate: (entry is True and leaving is True and empty, 15., dict(
                    level='warn', title="Gate %d holds filament, but the MMU says it is empty" % gate, command="MMU_PRELOAD GATE=%d" % gate,
                    text="Both switches see it. Load the lane once so it can be used.")),
                'lane_distance_%d' % gate: (drift is not None, 0., dict(
                    level='warn', title="Gate %d: the distance to the ERCF does not match" % gate, wizard='feeder',
                    text="The last three %ss were about %.0f mm %s than measured, but the tube does not change. Calibrate the feeder "
                         "distance. If the spool drags or the feeder slips, fix that first. If you changed the tube: BT_LANES "
                         "GATE=%d RESET=1, the next load measures it." % (
                             drift[0], abs(drift[1]), "longer" if drift[1] > 0 else "shorter", gate) if drift else "")),
            }
            for code, (bad, wait, issue) in problems.items():
                if not bad:
                    self.since.pop(code, None)
                    self.dismissed.discard(code)
                    # a flicker stops being visible when it stops; keep the report until it was looked at
                    if 'flicker' not in code:
                        self.clear(code)
                elif code not in self.issues and code not in self.dismissed and now - self.since.setdefault(code, now) >= wait:
                    self.raise_issue(code=code, **issue)

    # ---- vibration -----------------------------------------------------------------------------------
    def set_vibration(self, on):
        self.vibration_on = bool(on)
        if self.cal.included:
            # anything but a command_error inside a command makes Klipper shut down
            try:
                self.cal.saved.update([('printer_guard', 'vibration_check', str(int(on)))])
            except (OSError, ValueError) as e:
                raise self.printer.command_error("Switched, but it could not be saved: %s" % e)
        self._publish()

    def cmd_VIBRATION_CHECK(self, gcmd):
        starting = gcmd.get_int('START_PRINT', 0)
        want = gcmd.get_int('VIBRATION_CHECK', -1)       # START_PRINT VIBRATION_CHECK=0|1 decides for one print
        if starting and not (want == 1 or (want != 0 and self.vibration_on)):
            return
        try:
            if self.cal.gen is not None:
                raise gcmd.error("a calibration wizard is running")
            if self.printer.lookup_object('toolhead').get_status(self.reactor.monotonic())['homed_axes'] != 'xyz':
                raise gcmd.error("home the printer first")
            text = self.vibration.check(Runtime(self.cal, gcmd), starting and self.printing())
        except Exception as e:
            # a check is never a reason to lose a print
            if not isinstance(e, self.printer.command_error):
                logging.exception("printer_guard: vibration check")
                e = gcmd.error("internal error: %r" % e)    # any other type would make Klipper shut down
            if self.printer.is_shutdown() or not starting:
                raise e
            text = "vibration check skipped, the print goes on: %s" % e
        gcmd.respond_info(MARK + text)

    # ---- command ---------------------------------------------------------------------------------------
    def cmd_PRINTER_GUARD(self, gcmd):
        on = gcmd.get_int('VIBRATION', None)
        if on is not None:
            self.set_vibration(on)
            why = self.vibration.problem() if on else ''
            return gcmd.respond_info(MARK + "vibration check before each print is %s.%s" % (
                'on' if on else 'off', " It will be skipped for now: %s. Wizard: vibration_baseline" % why if why else ''))
        code = gcmd.get('CLEAR', None)
        if code is not None:
            for c in list(self.issues) if code.lower() == 'all' else [code.lower()]:
                if c in self.issues and c.startswith('lane_'):
                    self.dismissed.add(c)
                self.clear(c)
            return
        code = gcmd.get('FIX', None)
        if code is not None:
            i = self.issues.get(code.lower())
            if i is None:
                raise gcmd.error("That problem is no longer open")
            if self.printing():
                raise gcmd.error("Not while a print is active")
            if gcmd.get_int('PROMPT', 0):
                self.gcode.respond_raw('// action:prompt_end')
            if i['wizard'] in self.cal.wizards:
                return self.gcode.run_script_from_command("CAL_WIZARD START=%s PROMPT=%d" % (i['wizard'], gcmd.get_int('PROMPT', 0)))
            if not i['command']:
                raise gcmd.error(i['text'])
            self.gcode.run_script_from_command(i['command'])
            return self.clear(i['code'])
        if not self.issues:
            return gcmd.respond_info(MARK + "no open problems.")
        for i in self.snap['issues']:
            gcmd.respond_info('\n'.join(x for x in (MARK + i['title'] + (" (%dx)" % i['count'] if i['count'] > 1 else '') + ". " + i['text'],
                                                    self._fix_words(i)) if x))


def load_config(config):
    return PrinterGuard(config)
