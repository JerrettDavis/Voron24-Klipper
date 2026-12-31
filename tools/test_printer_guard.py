"""Printer guard and Moonraker start-up recovery against a simulated printer: python -m unittest tools/test_printer_guard.py"""
import asyncio, importlib.util, json, math, os, re, sys, tempfile, types, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_cal_wizard as sim
from extras import printer_guard
from extras.printer_guard import rules, vibration

CommandError = sim.CommandError
SCATTER = CommandError("Probe samples exceed samples_tolerance")


class Shaper:
    def __init__(self):
        mk = lambda a, t, f: types.SimpleNamespace(axis=a, params=types.SimpleNamespace(shaper_type=t, shaper_freq=f))
        self.s, self.enabled = [mk('x', 'ei', 63.2), mk('y', 'mzv', 35.8)], 0
    def get_shapers(self): return self.s
    def enable_shaping(self): self.enabled += 1
    def get_status(self, t): return {}


class Base(sim.Base):
    for _n in [n for n in dir(sim.Base) if n.startswith('test_')]: locals()[_n] = None

    def setUp(self):
        super().setUp()
        p = self.p
        p.objects['cal_wizard'] = self.e
        p.get_state_message = lambda: (self.message, 'shutdown' if p.down else 'ready')
        self.message = 'Printer is ready'
        p.update_error_msg = lambda old, new: setattr(self, 'message', new) if old == self.message else None
        p.reactor.register_timer = lambda cb, t: setattr(self, 'timer', cb)
        p.gcode.get_mutex = lambda: types.SimpleNamespace(test=lambda: self.busy, __enter__=None)
        p.gcode.run_script = p.gcode.run_script_from_command
        self.busy, self.runs, self.probe_errors, self.session = False, [], [], False
        self.events = {}
        p.register_event_handler = lambda e, cb: self.events.setdefault(e, []).append(cb)
        def send(e, *a):
            if e == 'gcode:command_error': self.session = False
            for cb in self.events.get(e, ()): cb(*a)
        p.send_event = send
        p.objects['gcode_macro WIPE_NOZZLE'] = object()
        self.shaper = p.objects['input_shaper'] = Shaper()
        self.build()

    def probe(self, name):
        # as Klipper's probe session: a failure leaves it open until the command_error event
        if self.session: raise CommandError("Internal probe error - start/end probe session mismatch")
        self.runs.append(name)
        if self.probe_errors:
            self.session = True
            raise self.probe_errors.pop(0)
        return 'fine'

    def build(self, **o):
        for name in printer_guard.PROBING:      # the stock commands again, not the wrappers of an earlier guard
            self.p.gcode.commands[name] = lambda g, name=name: self.probe(name)
        self.p.gcode.commands.pop('PRINTER_GUARD', None); self.p.gcode.commands.pop('VIBRATION_CHECK', None)
        self.g = self.p.objects['printer_guard'] = printer_guard.PrinterGuard(sim.Config(self.p, **o))
        self.g._ready()

    def call(self, name, **params): return self.p.gcode.commands[name](sim.GCmd(self.p.gcode, params))
    def tick(self, seconds=1):
        for _ in range(int(seconds)):
            self.p.reactor.t += 1.
            self.timer(self.p.reactor.t)
            self.p.reactor.run()
    @property
    def codes(self): return [i['code'] for i in self.g.get_status(0)['issues']]


class Rules(unittest.TestCase):
    # lines as Klipper and Happy Hare print them
    REAL = {
        "Probe samples exceed samples_tolerance": 'probe_scatter',
        "Retries aborting: Probed points range is increasing. Possible Z motor numbering mismatch.": 'level_failed',
        "No trigger on probe after full movement": 'probe_silent',
        "No trigger on x after full movement": 'home_silent',
        "Must home axis first: 1.000 2.000 3.000 [0.000]": 'not_homed',
        "Move out of range: 400.000 2.000 3.000 [0.000]": 'out_of_range',
        "Heater extruder not heating at expected rate\nSee the 'verify_heater' section": 'heater_slow',
        "MCU 'bt_left' shutdown: Timer too close\nThis often indicates the host computer is overloaded.": 'too_late',
        "Lost communication with MCU 'toolhead'\nOnce the underlying issue is corrected": 'board_lost',
        "MCU 'mcu' shutdown: Command request": 'estop',
        "Shutdown due to webhooks request": 'estop',
        "TMC 'stepper_x' reports error: DRV_STATUS: c0190001 ot=1(OvertempError!) cs_actual=25": 'driver_hot',
        "Unable to read tmc uart 'stepper_z' register IFCNT": 'driver_silent',
        "A clog/tangle has been detected and requires manual intervention": 'mmu_clog',
        "Runout detected on gate\nEndlessSpool mode is off - manual intervention is required": 'mmu_runout',
        "Load sequence failed because:\nFilament not detected in encoder. Ensure filament is available and try again": 'mmu_pickup',
        "Selector is not homed on unit0": 'selector_unhomed',
        "No encoder movement: Concluding filament is stuck in extruder": 'mmu_stuck',
    }

    def test_real_messages(self):
        for msg, code in self.REAL.items():
            found = rules.explain(msg)
            self.assertEqual(found and found['code'], code, msg)
            self.assertNotRegex(found['title'] + found['text'] + found['command'], r'[{}?]', msg)

    def test_names_end_up_in_the_text(self):
        self.assertIn('toolhead', rules.explain("Lost communication with MCU 'toolhead'")['title'])
        slip = rules.explain("Warning: Excess slippage detected during bowden tube unload. Gear moved 812.3mm, encoder measured 700.1mm.")
        self.assertIn('812.3', slip['text']); self.assertIn('700.1', slip['text'])

    def test_every_wizard_exists_and_every_rule_is_usable(self):
        names = {w.name for w in sim.cal_wizard.ALL}
        for r in rules.RULES:
            self.assertTrue(not r.wizard or r.wizard in names, r.code)
            self.assertIn(r.level, ('act', 'warn'))

    def test_unknown_messages_stay_alone(self):
        for m in ("ok", "// Klipper state: Ready", "!! Unknown command:\"FOO\"", "B:60.0 /60.0 T0:210.0 /210.0"):
            self.assertIsNone(rules.explain(m))


class Guard(Base):
    def test_error_becomes_one_issue_with_a_fix(self):
        self.p.gcode.respond_raw('!! Probe samples exceed samples_tolerance')
        self.p.gcode.respond_raw('!! Probe samples exceed samples_tolerance')
        self.tick()
        self.assertEqual(self.codes, ['probe_scatter'])
        self.assertEqual(self.g.get_status(0)['issues'][0]['count'], 1)
        self.assertEqual(sum('do not agree' in x and 'Printer guard' in x for x in self.p.gcode.out), 1)
        self.assertIn('// action:prompt_show', self.p.gcode.out)
        self.tick(3)
        self.assertEqual(self.codes, ['probe_scatter'])     # its own words do not feed it

    def test_no_dialog_while_printing_or_in_a_wizard(self):
        self.p.print_state = 'printing'
        self.p.gcode.respond_raw('!! Move out of range: 400 2 3 [0]'); self.p.gcode.respond_raw('!! Probe samples exceed samples_tolerance')
        self.tick()
        self.assertFalse(any('action:prompt' in x for x in self.p.gcode.out))

    def test_plain_console_lines_are_not_errors(self):
        self.p.gcode.respond_info("Note: Must home axis first is a common error")
        self.tick()
        self.assertEqual(self.codes, [])

    def test_a_broken_rule_never_breaks_the_console(self):
        self.g.inbox = None         # append fails
        self.p.gcode.respond_raw('!! anything')
        self.g.inbox = ['!! x']
        old, printer_guard.explain = printer_guard.explain, lambda *a, **k: 1 / 0
        try: self.tick()
        finally: printer_guard.explain = old
        self.tick()

    def test_fix_starts_the_wizard_and_clear_dismisses(self):
        self.p.gcode.respond_raw('!! Probe samples exceed samples_tolerance'); self.tick()
        self.call('PRINTER_GUARD', FIX='probe_scatter')
        self.assertEqual(self.p.gcode.log[-1], 'CAL_WIZARD START=level PROMPT=0')
        self.p.print_state = 'printing'
        with self.assertRaises(CommandError): self.call('PRINTER_GUARD', FIX='probe_scatter')
        self.call('PRINTER_GUARD', CLEAR='all')
        self.assertEqual(self.codes, [])

    def test_not_homed_closes_after_homing_and_minor_ones_expire(self):
        self.p.gcode.respond_raw('!! Must home axis first: 1 2 3 [0]'); self.p.gcode.respond_raw('!! Move out of range: 400 2 3 [0]')
        homed = self.p.toolhead.get_status
        self.p.toolhead.get_status = lambda t: dict(homed(t), homed_axes='')
        self.tick(); self.assertEqual(sorted(self.codes), ['not_homed', 'out_of_range'])
        self.p.toolhead.get_status = homed
        self.tick(); self.assertEqual(self.codes, ['out_of_range'])
        self.g.issues['out_of_range']['last'] -= 700
        self.tick(); self.assertEqual(self.codes, [])

    def test_successful_levelling_closes_the_probe_issue(self):
        self.p.gcode.respond_raw('!! Probe samples exceed samples_tolerance'); self.tick()
        self.call('_BASE_QUAD_GANTRY_LEVEL')
        self.assertEqual(self.codes, [])

    def test_finished_wizard_closes_the_issue(self):
        self.p.gcode.respond_raw('!! Probe samples exceed samples_tolerance'); self.tick()
        self.e.history.data['level'] = {'time': self.g.issues['probe_scatter']['last'] + 5, 'summary': ''}
        self.tick()
        self.assertEqual(self.codes, [])

    def test_shutdown_is_explained_and_nothing_is_restarted(self):
        self.message, self.p.down = "Shutdown due to webhooks request", True
        self.tick(20)
        self.assertIn('Emergency stop', self.message)
        self.assertTrue(self.message.startswith("Shutdown due to webhooks request"))
        self.assertEqual(self.message.count('Emergency stop'), 1)
        self.assertFalse(any('RESTART' in x for x in self.p.gcode.log))

    def test_notifier(self):
        sent = []
        self.p.objects['webhooks'].call_remote_method = lambda m, **k: sent.append((m, k))
        self.build(notifier='guard')
        self.p.print_state = 'printing'
        self.p.gcode.respond_raw("!! A clog/tangle has been detected and requires manual intervention"); self.tick()
        self.assertEqual((sent[0][0], sent[0][1]['name']), ('notify', 'guard'))
        self.p.objects['webhooks'].call_remote_method = lambda m, **k: 1 / 0
        self.g.issues.clear()
        self.p.gcode.respond_raw("!! Runout detected on gate"); self.tick()
        self.assertEqual(self.codes, ['mmu_runout'])


class Probe(Base):
    NAME = '_BASE_QUAD_GANTRY_LEVEL'

    def test_second_try_after_a_wipe(self):
        self.probe_errors = [SCATTER]
        self.assertEqual(self.call(self.NAME), 'fine')
        self.assertEqual(len(self.runs), 2)
        self.assertIn('WIPE_NOZZLE FORCE=1', self.p.gcode.log)
        self.assertGreaterEqual(min(z for _, _, z in self.p.path), 15.)
        self.assertTrue(any('second try' in x for x in self.p.gcode.out))
        self.assertFalse(any('HEATER' in x for x in self.p.gcode.log))

    def test_gives_up_with_the_original_error_after_both_cleans(self):
        self.hotend()
        self.probe_errors = [SCATTER, SCATTER, SCATTER, SCATTER]
        with self.assertRaisesRegex(CommandError, 'samples_tolerance'): self.call(self.NAME)
        self.assertEqual(len(self.runs), 3)

    def hotend(self, target=150., gate=0, material_temp=245):
        """A nozzle that takes a while to change temperature, and the few commands the hot clean adds."""
        p, self.temp, self.events_log = self.p, [target, target], []
        def status(t):
            now, goal = self.temp
            self.temp[0] = now + max(-20., min(20., goal - now))
            return {'temperature': self.temp[0], 'target': goal}
        p.objects['extruder'] = types.SimpleNamespace(get_status=status)
        p.objects['mmu'] = types.SimpleNamespace(get_status=lambda t: {'gate': gate, 'gate_temperature': [material_temp] * 12},
                                                 handle_mmu_error=lambda *a: None, is_mmu_paused=lambda: False)
        p.objects['gcode_macro _BUCKET_GOTO'] = object()
        def extra(line, args):
            if line.startswith('M104'): self.temp[1] = float(line.split('S')[1])
            if line.split()[0] in ('M104', 'M106', 'WIPE_NOZZLE', '_BUCKET_GOTO', 'G28'):
                self.events_log.append((line, round(self.temp[0])))
        p.extra = extra
        self.build()

    def test_hot_clean_after_the_quick_wipe_did_not_help(self):
        self.hotend()
        self.probe_errors = [SCATTER, SCATTER]
        self.assertEqual(self.call(self.NAME), 'fine')
        self.assertEqual(len(self.runs), 3)
        lines = [l for l, _ in self.events_log]
        hot, cool = lines.index('M104 S245'), lines.index('M104 S150')
        self.assertLess(lines.index('_BUCKET_GOTO'), hot)                    # over the bucket before it gets hot
        scrubs = [t for l, t in self.events_log[hot:cool] if l.startswith('WIPE')]
        self.assertTrue(scrubs and min(scrubs) >= 242, scrubs)               # no scrubbing before the plastic is soft
        self.assertEqual(lines[cool + 1], 'M106 S255')
        self.assertTrue(any(l.startswith('WIPE') and t > 160 for l, t in self.events_log[cool:]))   # wipes while cooling
        home = lines.index('G28 Z')
        self.assertLessEqual(self.events_log[home][1], 153)                  # Tap: cool before the nozzle touches the bed
        self.assertIn('M106 S0', lines[cool:home])
        self.assertTrue(any('hot clean' in x for x in self.p.gcode.out))

    def test_melt_temperature_follows_the_material_within_limits(self):
        for material, melt in ((210, 220), (245, 245), (290, 250)):
            self.hotend(material_temp=material); self.runs.clear(); self.probe_errors = [SCATTER, SCATTER]
            self.call(self.NAME)
            self.assertIn('M104 S%d' % melt, [l for l, _ in self.events_log])

    def test_never_probes_hot_and_puts_the_old_target_back(self):
        for target, probing in ((0., 150), (200., 150), (110., 110)):
            self.hotend(target=target); self.runs.clear(); self.probe_errors = [SCATTER, SCATTER]
            self.call(self.NAME)
            lines = [l for l, _ in self.events_log]
            self.assertIn('M104 S%d' % probing, lines)
            self.assertEqual(self.temp[1], target)

    def test_a_nozzle_that_does_not_cool_is_never_put_on_the_bed(self):
        self.hotend()
        stuck = self.p.objects['extruder'].get_status
        self.p.objects['extruder'].get_status = lambda t: dict(stuck(t), temperature=245.)
        self.probe_errors = [SCATTER, SCATTER]
        with self.assertRaisesRegex(CommandError, 'samples_tolerance'): self.call(self.NAME)
        self.assertNotIn('G28 Z', [l for l, _ in self.events_log])
        self.assertEqual((len(self.runs), self.temp[1]), (2, 150.))

    def test_hot_clean_can_be_switched_off(self):
        self.build(deep_clean=False)
        self.probe_errors = [SCATTER, SCATTER]
        with self.assertRaises(CommandError): self.call(self.NAME)
        self.assertEqual(len(self.runs), 2)

    def test_failing_wipe_reports_the_probe_error(self):
        self.probe_errors = [SCATTER]
        self.p.gcode.fail['WIPE_NOZZLE'] = CommandError("brush missing")
        with self.assertRaisesRegex(CommandError, 'samples_tolerance'): self.call(self.NAME)
        self.assertEqual(len(self.runs), 1)

    def test_other_errors_are_not_repeated(self):
        for text in ("No trigger on probe after full movement", "Retries aborting: Probed points range is increasing."):
            self.runs.clear(); self.probe_errors = [CommandError(text)]; self.session = False
            with self.assertRaises(CommandError): self.call(self.NAME)
            self.assertEqual(len(self.runs), 1)

    def test_not_after_a_shutdown_and_can_be_switched_off(self):
        self.p.down, self.probe_errors = True, [SCATTER]
        with self.assertRaises(CommandError): self.call(self.NAME)
        self.assertEqual(len(self.runs), 1)

    def test_frequent_repairs_become_an_issue(self):
        for _ in range(3):
            self.probe_errors = [SCATTER]; self.call('_BASE_BED_MESH_CALIBRATE')
        self.assertIn('probe_dirty', self.codes)
        with open(os.path.join(self.dir, 'printer_health.json')) as f: self.assertEqual(len(json.load(f)['repairs']), 3)


class Lanes(Base):
    def setUp(self):
        super().setUp()
        self.sw = {g: [True, True] for g in range(12)}
        self.errors = []
        self.mmu = types.SimpleNamespace(
            is_enabled=True, action='idle', gate_status=[1] * 12, is_mmu_paused=lambda: False,
            handle_mmu_error=lambda reason, force_in_print=False: self.errors.append(reason),
            sensor_manager=types.SimpleNamespace(check_gate_sensor=lambda n, g: self.sw[g][0]))
        lanes = [0, 1, 2, 3, 8, 9, 10, 11, 4, -1, 6, 7]
        self.p.objects['mmu'] = self.mmu
        self.drift = {}
        self.p.objects['bt_follow'] = types.SimpleNamespace(
            lanes=lanes, drift=lambda g: self.drift.get(g), exit_state=lambda n: self.sw[lanes.index(n)][1],
            c=types.SimpleNamespace(SENSOR_ENTRY_PREFIX='mmu_entry', ACTION_IDLE='idle', GATE_EMPTY=0))
        self.build()

    def test_all_good_is_silent(self):
        self.tick(120)
        self.assertEqual(self.codes, [])

    def test_distance_that_is_off_again_and_again_asks_for_the_feeder_wizard(self):
        self.drift[2] = ('load', 32.)
        self.tick(5)
        self.assertEqual(self.codes, ['lane_distance_2'])
        self.assertEqual(self.g.issues['lane_distance_2']['wizard'], 'feeder')
        self.assertIn('32 mm longer', self.g.issues['lane_distance_2']['text'])
        self.drift.clear()
        self.tick(5)
        self.assertEqual(self.codes, [])

    def test_exit_switch_that_does_not_release(self):
        self.mmu.gate_status[2], self.sw[2] = 0, [False, True]
        self.tick(3); self.assertEqual(self.codes, [])
        self.tick(5); self.assertEqual(self.codes, ['lane_exit_2'])
        self.assertEqual(self.g.issues['lane_exit_2']['wizard'], 'lane_switches')
        self.sw[2] = [False, False]
        self.tick(); self.assertEqual(self.codes, [])

    def test_entry_switch_that_does_not_release(self):
        self.mmu.gate_status[3], self.sw[3] = 0, [True, False]
        self.tick(50); self.assertEqual(self.codes, [])
        self.tick(20); self.assertEqual(self.codes, ['lane_entry_3'])

    def test_loaded_lane_the_mmu_does_not_know(self):
        self.mmu.gate_status[0] = 0
        self.tick(20)
        self.assertEqual(self.codes, ['lane_unknown_0'])
        self.assertFalse(any('MMU_PRELOAD' in x for x in self.p.gcode.log))     # offered, not done
        self.call('PRINTER_GUARD', FIX='lane_unknown_0')
        self.assertEqual(self.p.gcode.log[-1], 'MMU_PRELOAD GATE=0')

    def test_dismissed_stays_away_until_it_was_gone_once(self):
        self.mmu.gate_status[0] = 0
        self.tick(20); self.call('PRINTER_GUARD', CLEAR='lane_unknown_0')
        n = len(self.p.gcode.out)
        self.tick(60)
        self.assertEqual((self.codes, len(self.p.gcode.out)), ([], n))
        self.mmu.gate_status[0] = 1; self.tick(2); self.mmu.gate_status[0] = 0; self.tick(20)
        self.assertEqual(self.codes, ['lane_unknown_0'])

    def test_repeated_tool_change_is_not_a_failure(self):
        for i in range(3):
            self.assertEqual(self.codes, [])
            self.p.gcode.respond_raw("!! Load sequence failed because:\nFilament not detected in encoder.\nOccurred when changing tool: T1 > T2. Retrying...")
            self.tick()
        self.assertEqual(self.codes, ['changer_retries'])

    def test_resume_closes_mmu_problems(self):
        self.mmu.handle_mmu_error("Runout detected on gate"); self.assertEqual(self.codes, ['mmu_runout'])
        self.p.send_event('mmu:mmu_resumed'); self.assertEqual(self.codes, [])

    def test_flicker(self):
        for i in range(8):
            self.sw[5][0] = not self.sw[5][0]; self.tick()
        self.assertIn('lane_flicker_5', self.codes)

    def test_quiet_while_busy_or_printing(self):
        self.mmu.gate_status[2], self.sw[2] = 0, [False, True]
        self.p.print_state = 'printing'; self.tick(30)
        self.p.print_state, self.mmu.action = 'standby', 'Loading'; self.tick(30)
        self.mmu.action, self.busy = 'idle', True; self.tick(30)
        self.assertEqual(self.codes, [])

    def test_mmu_error_carries_the_advice(self):
        self.mmu.handle_mmu_error("A clog/tangle has been detected and requires manual intervention")
        self.assertIn('What to do: ', self.errors[0])
        self.assertTrue(self.errors[0].startswith('A clog/tangle'))
        self.assertNotRegex(self.errors[0], r'["\';#]')
        self.assertEqual(self.codes, ['mmu_clog'])
        self.mmu.handle_mmu_error("something new", True)
        self.assertEqual(self.errors[1], "something new")
        self.assertFalse(any('RESUME' in x for x in self.p.gcode.log))

    def wizard(self, answer):
        self.p.gcode.get_mutex = self.p.gcode._mutex
        return self.play('lane_switches', answer)

    def test_wizard_names_the_switch_that_sticks(self):
        self.sw[2], self.mmu.gate_status[2] = [False, True], 0
        said = []
        def person(s):
            said.append(s['text'])
            if 'Which lane' in s['text']:
                self.assertEqual(s['choices'][0]['id'], 'g2')       # suspicious one first
                return 'g2'
            if any(c['id'] == 'stuck' for c in s['choices']): return 'stuck'
            if 'does not let go' in s['text']: self.sw[2] = [False, False]
            if 'has stopped' in s['text']: self.sw[2] = [True, True]
            return 'ok'
        s = self.wizard(person)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertTrue(any(t.startswith('Switch behind the feeder still') for t in said))

    def test_wizard_rewinds_a_loaded_lane_instead_of_pulling(self):
        self.rewinds()

    def test_wizard_rewinds_also_when_the_mmu_says_empty(self):
        self.mmu.gate_status[1] = 0
        self.rewinds()

    def rewinds(self):
        self.p.objects['mmu'].__dict__.update(is_in_print=lambda: False, filament_pos=0, get_status=lambda t: {'is_homed': True, 'enabled': True})
        def person(s):
            if 'Which lane' in s['text']: return 'g1'
            if any(c['id'] == 'eject' for c in s['choices']): return 'eject'
            if 'Lift the end' in s['text']: self.assertIn('MMU_EJECT GATE=1', self.p.gcode.log)
            self.sw[1] = [True, True] if 'has stopped' in s['choices'][0]['label'] else [False, False]
            return 'ok'
        s = self.wizard(person)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertIn('MMU_EJECT GATE=1', self.p.gcode.log)


class Vibration(Base):
    """The simulated frame rings at self.ring; the sweep file is written the way Klipper writes it."""
    def setUp(self):
        super().setUp()
        self.ring, self.gain, self.sweeps = {'x': 61., 'y': 36.}, {'x': 1., 'y': 1.}, []
        os.makedirs('/tmp', exist_ok=True)
        self.p.extra = self.shake
        self.p.objects['resonance_tester'] = object()

    def shake(self, line, p):
        if line.startswith('SET_INPUT_SHAPER'):
            for s in self.shaper.s:
                if 'SHAPER_FREQ_' + s.axis.upper() in p: s.params.shaper_freq = float(p['SHAPER_FREQ_' + s.axis.upper()])
        if not line.startswith('TEST_RESONANCES'): return
        a, low, high = p['AXIS'].lower(), float(p['FREQ_START']), float(p['FREQ_END'])
        self.sweeps.append((a, low, high, float(p['HZ_PER_SEC'])))
        with open('/tmp/resonances_%s_%s.csv' % (a, p['NAME']), 'w') as f:
            f.write('freq,psd_x,psd_y,psd_z,psd_xyz\n')
            x = 0.
            while x < 135.:
                v = 1e3 * self.gain[a] * math.exp(-((x - self.ring[a]) / 5.) ** 2) if low <= x <= high else 0.
                f.write('%.2f,0,0,0,%.5e\n' % (x, v)); x += 1.5625

    def baseline(self, last='no'):
        s = self.play('vibration_baseline', lambda s: 'ok' if s['number'] else last if len(s['choices']) == 2 else 'ok')
        self.assertEqual(s['state'], 'done', s['text'])

    def freq(self, i): return self.shaper.s[i].params.shaper_freq

    def test_baseline_then_unchanged(self):
        self.baseline()
        b = self.g.health['baseline']['axes']
        self.assertAlmostEqual(b['x']['peak'], 61., delta=.5); self.assertAlmostEqual(b['y']['peak'], 36., delta=.5)
        self.assertEqual(self.p.temps['heater_bed'][1], 0.)
        self.sweeps.clear()
        self.call('VIBRATION_CHECK')
        self.assertIn('unchanged', self.p.gcode.out[-1])
        self.assertLess(sum((h - l) / r for _, l, h, r in self.sweeps), 45.)       # seconds of shaking
        self.assertEqual(self.codes, [])

    def test_small_shift_is_followed_for_this_print_only(self):
        self.baseline(); self.g.set_vibration(True)
        self.ring['x'], self.p.print_state = 64., 'printing'
        self.call('VIBRATION_CHECK', START_PRINT=1)
        self.assertAlmostEqual(self.freq(0), 63.2 * 64. / 61., delta=.7)
        self.assertEqual(self.freq(1), 35.8)
        self.tick(5); self.assertNotEqual(self.freq(0), 63.2)
        self.p.print_state = 'cancelled'
        self.tick(2)
        self.assertEqual(self.freq(0), 63.2)
        self.assertEqual(self.saved().get('input_shaper'), None)

    def test_a_filter_changed_by_hand_is_left_alone(self):
        self.baseline(); self.ring['x'], self.p.print_state = 64., 'printing'
        self.call('VIBRATION_CHECK', START_PRINT=1, VIBRATION_CHECK=1)
        self.shaper.s[0].params.shaper_freq = 70.
        self.p.print_state = 'complete'; self.tick(2)
        self.assertEqual(self.freq(0), 70.)

    def test_large_change_asks_for_a_calibration(self):
        self.baseline()
        for ring, gain in ((70., 1.), (61., 4.), (61., .2)):
            self.ring['x'], self.gain['x'], self.p.print_state = ring, gain, 'printing'
            self.g.issues.clear()
            self.call('VIBRATION_CHECK', START_PRINT=1, VIBRATION_CHECK=1)
            self.assertEqual((self.codes, self.freq(0)), (['vibration_changed'], 63.2))
        self.ring['x'], self.gain['x'] = 61., 1.
        self.call('VIBRATION_CHECK')
        self.assertEqual(self.codes, [])

    def test_peak_outside_the_band_is_not_called_a_shift(self):
        self.assertEqual(vibration.judge({'peak': 61., 'noise': 0., 'height': 1.}, 80., 1., True), 'unclear')

    def test_switch_that_cannot_be_saved_is_an_ordinary_error(self):
        def full(*a): raise OSError("disk full")
        self.e.saved.update = full
        with self.assertRaises(CommandError): self.call('PRINTER_GUARD', VIBRATION=1)

    def test_drift_over_three_checks(self):
        self.baseline(); self.ring['y'] = 38.2
        for _ in range(2): self.call('VIBRATION_CHECK')
        self.assertEqual(self.codes, [])
        self.call('VIBRATION_CHECK')
        self.assertEqual(self.codes, ['vibration_drift'])

    def test_off_by_default_and_decided_per_print(self):
        self.baseline(); self.sweeps.clear()
        self.call('VIBRATION_CHECK', START_PRINT=1, VIBRATION_CHECK=-1); self.assertEqual(self.sweeps, [])
        self.call('VIBRATION_CHECK', START_PRINT=1, VIBRATION_CHECK=1); self.assertEqual(len(self.sweeps), 2)
        self.call('PRINTER_GUARD', VIBRATION=1)
        self.assertEqual(self.saved()['printer_guard'], {'vibration_check': '1'})
        self.call('VIBRATION_CHECK', START_PRINT=1, VIBRATION_CHECK=0); self.assertEqual(len(self.sweeps), 2)

    def test_nothing_that_goes_wrong_stops_the_print(self):
        go = lambda: self.call('VIBRATION_CHECK', START_PRINT=1, VIBRATION_CHECK=1)
        self.p.print_state = 'printing'
        go(); self.assertIn('skipped', self.p.gcode.out[-1])        # no baseline
        self.p.print_state = 'standby'; self.baseline(); self.p.print_state = 'printing'
        n = self.shaper.enabled
        self.p.gcode.fail['TEST_RESONANCES'] = CommandError("Invalid adxl345 id (got ff vs e5)")
        go(); self.assertIn('the print goes on', self.p.gcode.out[-1])
        self.assertTrue(any('MINIMUM_CRUISE_RATIO' in x for x in self.p.gcode.log))
        self.assertGreater(self.shaper.enabled, n)                  # filter back on after a failed sweep
        self.p.gcode.fail['TEST_RESONANCES'] = ZeroDivisionError("bug")
        go(); self.assertIn('the print goes on', self.p.gcode.out[-1])
        with self.assertRaises(CommandError): self.call('VIBRATION_CHECK')     # by hand: an error, never a shutdown
        self.p.down = True
        with self.assertRaises(Exception): go()                     # a dead printer is not a reason to go on

    def test_old_baseline_is_not_used(self):
        self.baseline()
        self.e.history.data['belts'] = {'time': self.g.health['baseline']['time'] + 10, 'summary': ''}
        with self.assertRaisesRegex(CommandError, 'after the baseline'): self.call('VIBRATION_CHECK')
        del self.e.history.data['belts']
        self.shaper.s[1].params.shaper_freq = 40.
        with self.assertRaisesRegex(CommandError, 'shaper changed'): self.call('VIBRATION_CHECK')
        self.assertEqual(self.codes, ['vibration_baseline'])


class StartUp(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('mr_guard', os.path.join(sim.ROOT, 'moonraker_components', 'printer_guard.py'))
        self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.naps, self.can_returns_after = [], None
        async def nap(s):
            if s >= 30:
                self.naps.append(s)
                if len(self.naps) == self.can_returns_after: self.can = 'up'
                assert len(self.naps) < 50, 'never stops retrying'
        self.m.asyncio = types.SimpleNamespace(sleep=nap, get_running_loop=asyncio.get_running_loop)
        self.restarts, self.warnings, self.can = [], {}, 'up'
        async def do_restart(cmd): self.restarts.append(cmd)
        self.print_state = 'standby'
        async def query_objects(objects, default=None):
            return default if self.print_state is None else {'print_stats': {'state': self.print_state}}
        class State:
            def __init__(s, name, message): s.name, s.message = name, message
            def __str__(s): return s.name
        self.State = State
        self.conn = types.SimpleNamespace(state=None)
        parts = {'klippy_connection': self.conn, 'klippy_apis': types.SimpleNamespace(do_restart=do_restart, query_objects=query_objects)}
        server = types.SimpleNamespace(register_event_handler=lambda *a: None, lookup_component=parts.get,
                                       add_warning=lambda t, warn_id: self.warnings.__setitem__(warn_id, t),
                                       remove_warning=lambda i: self.warnings.pop(i, None))
        cfg = types.SimpleNamespace(get_server=lambda: server, get=lambda k, d: d, getint=lambda k, d, **kw: d, getfloat=lambda k, d, **kw: d)
        self.g = self.m.PrinterGuard(cfg)
        self.g._can_state = lambda: self.can

    def go(self, name, message, times=1):
        self.conn.state = self.State(name, message)
        for _ in range(times): asyncio.run(self.g._recover())

    def test_restarts_twice_quickly_then_keeps_trying_ever_slower(self):
        down = "mcu 'unit0': Unable to connect\nOnce the underlying issue is corrected"
        self.go('error', down, 2)
        self.assertEqual((len(self.restarts), self.naps, self.warnings), (2, [], {}))
        self.go('error', down, 5)
        self.assertEqual(self.restarts, ['FIRMWARE_RESTART'] * 7)
        self.assertEqual(self.naps, [60., 120., 240., 300., 300.])
        self.assertIn('unit0', self.warnings[self.m.WARN_ID])
        self.g._ready()
        self.assertEqual((self.warnings, self.g.tries), ({}, 0))

    def test_every_way_a_board_can_fail_to_answer_at_start(self):
        for text in ("Failed automated reset of MCU 'unit0'", "Unable to obtain 'identify_response' response",
                     "Can not update MCU 'mcu' config as it is shutdown",
                     "mcu 'mcu': Unable to open serial port"):
            self.restarts.clear(); self.g._ready()
            self.go('error', text)
            self.assertEqual(self.restarts, ['FIRMWARE_RESTART'], text)

    def test_never_for_an_emergency_stop_a_fault_or_a_config_error(self):
        self.go('shutdown', "Shutdown due to webhooks request")
        self.go('shutdown', "Heater extruder not heating at expected rate")
        self.go('shutdown', "MCU 'unit0' shutdown: Timer too close")
        self.go('error', "Option 'foo' is not valid in section 'bar'")
        self.go('error', "MCU 'unit0' CRC does not match config")
        self.go('ready', "Printer is ready")
        self.assertEqual((self.restarts, self.warnings), ([], {}))

    def test_waits_for_the_can_bus_to_come_back(self):
        for self.can, word in (('missing', 'USB'), ('down', 'terminators')):
            self.restarts.clear(); self.naps.clear(); self.can_returns_after = 2; seen = []
            self.g.server.add_warning = lambda t, warn_id: seen.append(t)
            self.go('error', "mcu 'toolhead': Unable to connect")
            self.assertIn(word, seen[0])
            self.assertEqual(self.restarts, ['FIRMWARE_RESTART'])
            self.g._ready()

    def test_a_board_lost_while_idle_is_restarted(self):
        self.go('shutdown', "Lost communication with MCU 'bt_middle'\nOnce the underlying issue is corrected")
        self.assertEqual(self.restarts, ['FIRMWARE_RESTART'])

    def test_a_board_lost_during_a_print_is_left_alone(self):
        for self.print_state in ('printing', 'paused', 'error', None):
            self.warnings.clear()
            self.go('shutdown', "Lost communication with MCU 'bt_middle'")
            self.assertIn('not restarted', self.warnings[self.m.WARN_ID])
        self.assertEqual(self.restarts, [])

    def test_a_flapping_link_is_restarted_less_often_but_never_given_up(self):
        for _ in range(6):
            self.go('shutdown', "Lost communication with MCU 'bt_middle'")
        self.assertEqual(len(self.restarts), 6)
        self.assertEqual(self.naps, [300.] * 3)

    def test_the_start_and_shutdown_events_are_listened_to(self):
        names = []
        self.g.server.register_event_handler = lambda n, f: names.append(n)
        cfg = types.SimpleNamespace(get_server=lambda: self.g.server, get=lambda k, d: d, getint=lambda k, d, **kw: d,
                                    getfloat=lambda k, d, **kw: d)
        self.m.PrinterGuard(cfg)
        self.assertLessEqual({'server:klippy_started', 'server:klippy_shutdown'}, set(names))


if __name__ == '__main__':
    unittest.main()
