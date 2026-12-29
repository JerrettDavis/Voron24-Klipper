"""Calibration wizards against a simulated printer with built-in errors: python -m unittest tools/test_cal_wizard.py

The simulated machine extrudes, slips and rings by known amounts, so a wizard passes only if it finds the true value.
It proves the logic, the saving and the cleaning up. It says nothing about the real mechanics.
"""
import contextlib, math, os, re, shutil, sys, tempfile, types, unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'klipper_extras'))

# the modules import their neighbours in klippy/extras; give them a package with stand-ins
pkg = types.ModuleType('extras'); pkg.__path__ = [os.path.join(ROOT, 'klipper_extras')]
sys.modules['extras'] = pkg
heaters = types.ModuleType('extras.heaters'); heaters.PID_PARAM_BASE = 255.
pidmod = types.ModuleType('extras.pid_calibrate')
mmupkg = types.ModuleType('extras.mmu'); mmupkg.__path__ = []
consts = types.ModuleType('extras.mmu.mmu_constants')
consts.VARS_MMU_ENCODER_RESOLUTION, consts.CALIBRATED_ENCODER = 'mmu_encoder_resolution', 4
mmupkg.mmu_constants = consts
pkg.heaters, pkg.pid_calibrate = heaters, pidmod
sys.modules.update({'extras.heaters': heaters, 'extras.pid_calibrate': pidmod, 'extras.mmu': mmupkg,
                    'extras.mmu.mmu_constants': consts})


class AutoTune:
    def __init__(self, heater, target): self.peaks = []
    def check_busy(self, *a):
        self.peaks.append(1)
        return len(self.peaks) < 12
    def calc_final_pid(self): return 30., 2., 110.


pidmod.ControlAutoTune = AutoTune
from extras import cal_wizard
from extras.cal_wizard import motion, store


class CommandError(Exception): pass
class MmuError(Exception): pass


class Status:
    def __init__(self, **kw): self.s = kw
    def get_status(self, t): return dict(self.s)


class Stepper:
    def __init__(self, name='s', rd=20., dist=.003125): self.name, self.rd, self.dist, self.pos = name, rd, dist, 0
    def get_name(self): return self.name
    def get_step_dist(self): return self.dist
    def get_mcu_position(self): return self.pos
    def get_rotation_distance(self): return self.rd, 3200
    def set_rotation_distance(self, rd): self.rd = rd


class Reactor:
    NOW = 0.
    def __init__(self): self.t, self.callbacks, self.on_pause = 0., [], None
    def monotonic(self): return self.t
    def pause(self, t):
        self.t = max(self.t, t)
        if self.on_pause: self.on_pause()
    def register_callback(self, cb, *a): self.callbacks.append(cb)
    def run(self):
        while self.callbacks: self.callbacks.pop(0)(self.t)


class GCmd:
    def __init__(self, gcode, params): self.g, self.p = gcode, {k: str(v) for k, v in params.items()}
    error = CommandError
    def get(self, k, d=None): return self.p.get(k, d)
    def get_int(self, k, d=None, **kw): return int(self.p[k]) if k in self.p else d
    def get_float(self, k, d=None, **kw): return float(self.p[k]) if k in self.p else d
    def respond_info(self, m): self.g.respond_info(m)


class GCode:
    def __init__(self, printer): self.pr, self.log, self.handlers, self.out, self.fail, self.commands = printer, [], [], [], {}, {}
    def register_output_handler(self, cb): self.handlers.append(cb)
    def register_command(self, name, cb, desc=None):
        old = self.commands.pop(name, None)
        if cb is None: return old
        assert old is None, name + " registered twice"
        self.commands[name] = cb
    def create_gcode_command(self, a, b, params): return GCmd(self, params)
    def respond_raw(self, m):
        self.out.append(m)
        for h in self.handlers: h(m)
    def respond_info(self, m): self.respond_raw('\n'.join('// ' + x for x in m.split('\n')))
    @contextlib.contextmanager
    def _mutex(self): yield
    def get_mutex(self): return self._mutex()
    def run_script_from_command(self, script):
        for line in script.split('\n'):
            self.log.append(line)
            for key, e in self.fail.items():
                if line.startswith(key): raise e
            self.pr.execute(line)


class ConfigFile:
    def __init__(self, settings): self.settings, self.used = settings, {}
    def get_status(self, t): return {'settings': self.settings, 'config': self.used}
    def set(self, *a): raise AssertionError("reached the real configfile.set")


class Printer:
    """A CoreXY with one extruder; ext_true is the rotation distance at which it would extrude exactly."""
    command_error = CommandError

    def __init__(self, folder):
        self.reactor, self.gcode, self.objects = Reactor(), GCode(self), {}
        self.folder, self.down, self.ext_true, self.filament = folder, False, 22.9, 0.
        self.pos, self.vel, self.accel, self.skip_above = [175., 175., 30., 0.], 400., 8000., 1e9
        self.temps = {'extruder': [20., 0.], 'heater_bed': [20., 0.]}
        self.skipped, self.relative, self.path = 0., False, []
        kin = types.SimpleNamespace(get_steppers=lambda: self.xy)
        self.xy = [Stepper('stepper_x'), Stepper('stepper_y')]
        self.toolhead = types.SimpleNamespace(get_kinematics=lambda: kin, wait_moves=lambda: None,
                                              get_position=lambda: list(self.pos), manual_move=self.manual_move, get_last_move_time=lambda: self.reactor.t,
                                              get_status=lambda t: {'homed_axes': 'xyz', 'position': list(self.pos), 'max_velocity': self.vel,
                                                                    'max_accel': self.accel, 'square_corner_velocity': 5.})
        self.settings = {
            'printer': {'kinematics': 'corexy', 'max_velocity': 400., 'max_accel': 8000.},
            'stepper_x': {'position_max': 350., 'step_pin': 'a'}, 'stepper_y': {'position_max': 350., 'step_pin': 'b'},
            'stepper_z': {'position_max': 330.}, 'probe': {'z_offset': -.375},
            'extruder': {'rotation_distance': 22.27, 'max_temp': 280., 'filament_diameter': 1.75, 'max_extrude_only_velocity': 100.,
                         'pid_kp': 27., 'pid_ki': 1.7, 'pid_kd': 106., 'pressure_advance': .0475},
            'heater_bed': {'pid_kp': 50., 'pid_ki': 1., 'pid_kd': 500.},
            'input_shaper': {'shaper_type_x': 'ei', 'shaper_freq_x': 63.2, 'shaper_type_y': 'mzv', 'shaper_freq_y': 35.8},
            'mmu_unit_parameters unit0': {}, 'mmu_toolhead default': {'toolhead_residual_filament': 32.}}
        for n in range(12):
            self.settings['tmc2209 mmu_stepper bt_feed_%d' % n] = {'run_current': .8}
        self.configfile = ConfigFile(self.settings)
        table = {'PLA': {'pressure_advance': .0324, 'retract_length': .75, 'retract_speed': 40, 'additional_z_offset': 0},
                 'ABS': {'pressure_advance': .03, 'retract_length': .5, 'retract_speed': 40, 'additional_z_offset': 0}}
        self.uservars = types.SimpleNamespace(variables={'material_parameters': table, 'purge_bucket_xyz': (50, 350, 15)})
        self.print_state = 'standby'
        self.endpoints, self.heater = {}, self.make_heater()
        self.objects.update({
            'gcode': self.gcode, 'toolhead': self.toolhead, 'configfile': self.configfile, 'gcode_macro _USER_VARIABLES': self.uservars,
            'webhooks': types.SimpleNamespace(register_endpoint=lambda p, cb: self.endpoints.__setitem__(p, cb)),
            'print_stats': types.SimpleNamespace(get_status=lambda t: {'state': self.print_state}),
            'extruder': types.SimpleNamespace(get_status=lambda t: self.heat('extruder')),
            'heater_bed': types.SimpleNamespace(get_status=lambda t: self.heat('heater_bed')),
            'heaters': types.SimpleNamespace(lookup_heater=lambda n: self.heater),
            'quad_gantry_level': Status(applied=True), 'fan': Status(speed=0.), 'input_shaper': Status(), 'resonance_tester': Status()})
        self.rd = 22.27

    def manual_move(self, coord, speed):
        for i, v in enumerate(coord):
            if v is not None: self.pos[i] = v
        self.path.append(tuple(self.pos[:3]))

    def make_heater(self):
        pid = types.SimpleNamespace(Kp=1., Ki=2., Kd=3., temp_integ_max=4.)
        h = types.SimpleNamespace(control=pid, pid=pid, get_max_power=lambda: 1.)
        def swap(c):
            old, h.control = h.control, c
            return old
        h.set_control = swap
        h.set_temp = lambda t: [v.__setitem__(1, t) for k, v in self.temps.items() if k == 'extruder']
        return h

    def heat(self, name):
        t = self.temps[name]
        t[0] = t[1] if t[1] else 20.
        return {'temperature': t[0], 'target': t[1], 'pressure_advance': .0475}

    def execute(self, line):
        p = dict(re.findall(r'(\w+)=(\S+)', line))
        if line.startswith('SET_HEATER_TEMPERATURE'):
            self.temps[p['HEATER']][1] = float(p['TARGET'])
        elif line.startswith('SET_EXTRUDER_ROTATION_DISTANCE'):
            self.rd = float(p['DISTANCE'])
        elif line.startswith('SET_VELOCITY_LIMIT'):
            self.vel, self.accel = float(p.get('VELOCITY', self.vel)), float(p.get('ACCEL', self.accel))
        elif line.split()[0] in ('G90', 'G91'):
            self.relative = line.startswith('G91')
        elif line.startswith('G1'):
            w = {m[0]: float(m[1:]) for m in line.split()[1:]}
            if self.accel > self.skip_above and 'X' in w: self.skipped = 2.
            for i, a in enumerate('XYZ'):
                if a in w:
                    d = w[a] if self.relative else w[a] - self.pos[i]
                    self.pos[i] += d
                    if i < 2:
                        for s in self.xy: s.pos += d / s.dist
            self.path.append(tuple(self.pos[:3]))
            self.filament += w.get('E', 0.) * self.ext_true / self.rd
        elif line.startswith('G28 X') or line.startswith('G28 Y'):
            for a in line.split()[1:]:
                i = 'XY'.index(a)
                d = 350. - self.pos[i] + self.skipped
                self.pos[i], self.skipped = 350., 0.
                for s in self.xy: s.pos += d / s.dist
        elif self.extra: self.extra(line, p)
    extra = None

    def lookup_object(self, name, default='!'):
        if name in self.objects: return self.objects[name]
        if default == '!': raise KeyError(name)
        return default
    def lookup_objects(self, m): return []
    def get_reactor(self): return self.reactor
    def get_start_args(self): return {'config_file': os.path.join(self.folder, 'printer.cfg')}
    def is_shutdown(self): return self.down
    def register_event_handler(self, e, cb): self.ready = cb
    def load_object(self, config, name): return self.objects[name]


class Config:
    def __init__(self, printer, **o): self.printer, self.o = printer, dict({'saved_file': 1}, **o)
    def get_printer(self): return self.printer
    def getint(self, k, d=None, **kw): return self.o.get(k, d)
    def get(self, k, d=None): return self.o.get(k, d)
    def getintlist(self, k, d=()): return self.o.get(k, d)
    def getboolean(self, k, d=None): return self.o.get(k, d)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        shutil.copy(os.path.join(ROOT, 'variables.cfg'), self.dir)
        self.p = Printer(self.dir)
        self.e = cal_wizard.CalWizard(Config(self.p, skip_gates=(9,)))

    def do(self, **params): self.e.cmd_CAL_WIZARD(GCmd(self.p.gcode, params))
    @property
    def s(self): return self.e.get_status(0)
    def saved(self): return self.e.saved.read()

    def play(self, name, answer, limit=400):
        """answer(state) -> 'id' or number. Returns the final state."""
        self.do(START=name)
        for _ in range(limit):
            s = self.s
            if s['state'] != 'ask': return s
            a = answer(s)
            self.do(**({'VALUE': a} if isinstance(a, float) else {'ANSWER': a}))
        self.fail("wizard did not end: %s" % self.s['text'])


def first(s, **by_text):
    """Default operator: accept the suggested number, press the first button."""
    return 'ok' if s['number'] else s['choices'][0]['id']


class Engine(Base):
    def test_every_wizard_is_listed_once_and_in_order(self):
        names = [w['name'] for w in self.s['wizards']]
        self.assertEqual(len(names), len(set(names)))
        self.assertLess(names.index('gear'), names.index('encoder'))
        self.assertLess(names.index('encoder'), names.index('gates'))
        self.assertLess(names.index('gates'), names.index('feeder'))
        self.assertLess(names.index('extruder'), names.index('flow'))

    def test_not_during_a_print(self):
        for state in ('printing', 'paused'):
            self.p.print_state = state
            with self.assertRaises(CommandError): self.do(START='pid_bed')
        self.assertEqual(self.p.gcode.log, [])

    def test_print_started_between_answers_ends_the_wizard(self):
        self.do(START='pid_bed')
        self.p.print_state = 'printing'
        with self.assertRaises(CommandError): self.do(ANSWER='ok')
        self.assertEqual(self.s['state'], 'error')

    def test_late_double_tap_is_ignored(self):
        self.do(START='extruder')
        seq = self.s['seq']
        self.do(ANSWER='ok', SEQ=seq)
        text = self.s['text']
        self.do(ANSWER='ok', SEQ=seq)
        self.assertEqual(self.s['text'], text)

    def test_number_outside_the_range_is_refused(self):
        self.do(START='pid_bed')
        with self.assertRaises(CommandError): self.do(VALUE=500)
        self.assertEqual(self.s['state'], 'ask')
        self.do(ADJUST=1000)
        self.assertEqual(self.s['number']['value'], self.s['number']['max'])

    def test_stop_while_heating_switches_everything_off(self):
        web = types.SimpleNamespace(send=lambda d: None)
        def press():
            self.p.reactor.on_pause = None
            self.p.endpoints['cal_wizard/stop'](web)
        self.do(START='pid_hotend')
        self.do(ANSWER='ok')
        self.p.reactor.on_pause = press
        self.do(ANSWER='ok')
        self.p.reactor.run()
        self.assertEqual(self.s['state'], 'cancelled')
        self.assertEqual(self.p.temps['extruder'][1], 0.)
        self.assertIs(self.p.heater.control, self.p.heater.pid)
        self.assertEqual(self.p.heater.pid.Kp, 1.)
        self.assertNotIn('extruder', self.saved())
        self.do(START='pid_hotend')     # and it can start again

    def test_stop_at_a_question(self):
        self.do(START='extruder'); self.do(ANSWER='ok'); self.do(ANSWER='ok')
        self.assertEqual(self.p.temps['extruder'][1], 230.)
        self.p.endpoints['cal_wizard/stop'](types.SimpleNamespace(send=lambda d: None))
        self.p.reactor.run()
        self.assertEqual((self.s['state'], self.p.temps['extruder'][1]), ('cancelled', 0.))

    def test_failing_command_cleans_up_and_reports(self):
        self.do(START='extruder'); self.do(ANSWER='ok')
        self.p.gcode.fail['M221'] = CommandError("boom")
        self.do(ANSWER='ok')
        self.assertEqual((self.s['state'], self.s['text'], self.p.temps['extruder'][1]), ('error', 'boom', 0.))

    def test_cold_nozzle_never_extrudes(self):
        self.do(START='extruder'); self.do(ANSWER='ok'); self.do(ANSWER='ok')
        self.p.temps['extruder'][1] = 0.        # idle timeout while the person was away
        self.do(ANSWER='feed')
        self.assertEqual(self.s['state'], 'error')
        self.assertEqual(self.p.filament, 0.)

    def test_refuses_to_save_when_the_file_is_not_included(self):
        self.e.included = False
        s = self.play('pid_bed', lambda s: 'save' if s['choices'] else 'ok')
        self.assertEqual(s['state'], 'error')
        self.assertIn('not included', s['text'])

    def test_guided_run_offers_the_next_one(self):
        for w in self.s['wizards']: self.e.history.data[w['name']] = {'time': 1, 'summary': ''}
        del self.e.history.data['pid_bed'], self.e.history.data['pid_hotend']
        self.do(START='setup')
        self.assertEqual(self.s['name'], 'pid_bed')
        self.do(ANSWER='ok'); self.do(ANSWER='save')
        self.assertEqual(self.s['choices'][0]['id'], 'next')
        self.do(ANSWER='next')
        self.assertEqual(self.s['name'], 'pid_hotend')

    def test_mainsail_prompt_is_only_sent_when_asked_for(self):
        self.do(START='pid_bed')
        self.assertFalse(any('action:prompt' in x for x in self.p.gcode.out))
        self.do(CANCEL=1)
        self.do(START='pid_bed', PROMPT=1)
        self.assertIn('// action:prompt_show', self.p.gcode.out)


class Store(Base):
    def test_round_trip_and_undo(self):
        self.e.saved.update([('extruder', 'rotation_distance', '22.5')])
        self.e.saved.update([('extruder', 'rotation_distance', '22.6'), ('mmu_stepper bt_feed_3', 'rotation_distance', '22.1')])
        self.assertEqual(self.saved()['extruder'], {'rotation_distance': '22.6'})
        self.assertEqual(self.saved()['cal_wizard'], {'saved_file': '1'})
        self.do(UNDO=1)
        self.assertEqual(self.saved()['extruder'], {'rotation_distance': '22.5'})
        self.assertNotIn('mmu_stepper bt_feed_3', self.saved())

    def test_rejects_text_that_would_break_the_config(self):
        with self.assertRaises(ValueError): self.e.saved.update([('extruder', 'x', '1\n[bad]')])

    def test_reports_values_that_are_not_in_use(self):
        self.e.saved.update([('extruder', 'rotation_distance', '22.5')])
        self.p.configfile.used = {'cal_wizard': {'saved_file': '1'}, 'extruder': {'rotation_distance': '22.5'}}
        self.p.ready()
        self.assertEqual(self.s['warning'], '')
        self.p.configfile.used['extruder']['rotation_distance'] = '22.27'
        self.p.ready()
        self.assertIn('[extruder] rotation_distance', self.s['warning'])

    def test_shipped_stub_is_readable(self):
        self.assertEqual(store.SavedConfig(os.path.join(ROOT, 'calibration_saved.cfg')).read(), {'cal_wizard': {'saved_file': '1'}})

    def test_material_table_changes_one_number(self):
        path = os.path.join(self.dir, 'variables.cfg')
        before = open(path, encoding='utf-8').read().split('\n')
        self.e.materials.set('ABS', 'pressure_advance', .0412)
        self.e.materials.set('TPU', 'filament_sensor', 1., 0)
        after = open(path, encoding='utf-8').read().split('\n')
        self.assertEqual(self.e.materials.get('ABS', 'pressure_advance'), .0412)
        self.assertEqual(self.e.materials.get('PLA', 'pressure_advance'), .0324)
        self.assertEqual(self.e.materials.get('TPU', 'filament_sensor'), 1.)
        self.assertEqual(sum(a != b for a, b in zip(before, after)), 2)
        self.assertEqual(len(before), len(after))
        # Klipper must still read it as a Python literal
        cp = store.SavedConfig('')._parse(path)
        import ast
        value = ast.literal_eval(cp.get('gcode_macro _USER_VARIABLES', 'variable_material_parameters'))
        self.assertEqual(value['ABS']['pressure_advance'], .0412)


class Motion(Base):
    def test_extruder_finds_the_true_distance(self):
        mark = [0.]
        def person(s):
            if s['number'] and s['number']['unit'] == 'mm':
                return round(120. - (self.p.filament - mark[0]), 1)
            ids = [c['id'] for c in s['choices']]
            if s['number']: return 'ok'
            if 'feed' in ids and self.p.filament < 30.: return 'feed'
            if 'again' in ids: return 'again' if len(s['rows']) < 3 else 'save'
            mark[0] = self.p.filament
            return ids[-1] if 'feed' in ids else ids[0]
        s = self.play('extruder', person)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(float(self.saved()['extruder']['rotation_distance']), 22.9, delta=.05)
        self.assertAlmostEqual(self.p.rd, 22.9, delta=.05)
        self.assertEqual(self.p.temps['extruder'][1], 0.)

    def test_extruder_second_run_starts_from_the_saved_value(self):
        self.e.saved.update([('extruder', 'rotation_distance', '22.9')])
        exact = lambda end: lambda s: next((i for i in (end, 'yes') if i in [c['id'] for c in s['choices']]), 'ok')
        s = self.play('extruder', exact('save'))        # accepts 20 mm left: a perfect 100 mm
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(float(self.saved()['extruder']['rotation_distance']), 22.9, places=3)
        self.play('extruder', exact('discard'))
        self.assertAlmostEqual(self.p.rd, 22.9, places=3)

    def test_extruder_discard_puts_the_old_value_back(self):
        s = self.play('extruder', lambda s: 'discard' if any(c['id'] == 'discard' for c in s['choices']) else
                      'ok')
        self.assertEqual(s['state'], 'cancelled')
        self.assertEqual(self.p.rd, 22.27)
        self.assertEqual(self.e.history.data, {})

    def test_pid_saves_and_applies(self):
        s = self.play('pid_hotend', lambda s: 'save' if s['choices'] else 'ok')
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual(self.saved()['extruder'], {'pid_kp': '30.000', 'pid_ki': '2.000', 'pid_kd': '110.000'})
        self.assertAlmostEqual(self.p.heater.pid.Kp, 30. / 255.)
        self.assertEqual(self.p.temps['extruder'][1], 0.)

    def test_shaper_result_does_not_reach_save_config(self):
        def extra(line, p):
            if line.startswith('SHAPER_CALIBRATE'):
                a = p['AXIS'].lower()
                self.p.configfile.set('input_shaper', 'shaper_type_' + a, 'mzv')
                self.p.configfile.set('input_shaper', 'shaper_freq_' + a, '51.2')
                self.p.gcode.respond_info("Fitted shaper 'mzv' frequency = 51.2 Hz (vibrations = 1.5%, smoothing ~= 0.1)")
                self.p.gcode.respond_info("To avoid too much smoothing with 'mzv', suggested max_accel <= 6400 mm/sec^2")
        self.p.extra = extra
        s = self.play('shaper', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual(self.saved()['input_shaper']['shaper_freq_y'], '51.2')
        self.assertFalse(any(x.startswith('SET_INPUT_SHAPER') for x in self.p.gcode.log))
        self.play('shaper', lambda s: 'discard' if len(s['choices']) > 1 else 'ok')
        # back to what the first run saved, not to what Klipper started with
        self.assertIn("SET_INPUT_SHAPER SHAPER_TYPE_X=mzv SHAPER_FREQ_X=51.2 SHAPER_TYPE_Y=mzv SHAPER_FREQ_Y=51.2", self.p.gcode.log)

    def test_limits_stop_at_lost_steps_and_keep_a_margin(self):
        self.p.skip_above = 9500.
        def person(s):
            if s['number']: return 14000.
            return first(s)
        s = self.play('limits', person)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertLess(float(self.saved()['printer']['max_accel']), 9500.)
        self.assertEqual((self.p.vel, self.p.accel), (400., 8000.))

    def test_homing_reports_good_and_bad(self):
        self.assertEqual(self.play('homing', first)['state'], 'done')
        real, count = self.p.execute, [0]
        def drifting(line):
            if line.startswith('G28 X'):
                count[0] += 1
                self.p.skipped = 1.5 * (count[0] % 2)
            real(line)
        self.p.execute = drifting
        self.assertEqual(self.play('homing', first)['state'], 'error')

    def test_first_layer_works_while_printing_and_saves_the_shift(self):
        self.p.print_state, z = 'printing', [0.]
        self.p.objects['gcode_move'] = types.SimpleNamespace(get_status=lambda t: {'homing_origin': [0, 0, z[0], 0]})
        self.p.extra = lambda line, p: z.__setitem__(0, z[0] + float(p['Z_ADJUST'])) if 'Z_ADJUST' in p else None
        s = self.play('first_layer', lambda s: 'save' if s['choices'][0]['id'] == 'save' else 'high' if z[0] > -.05 else 'good')
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(float(self.saved()['probe']['z_offset']), -.375 + .06, places=3)
        self.assertTrue(s['restart_needed'])

    def test_first_layer_leaves_the_material_offset_out(self):
        self.p.print_state = 'printing'
        self.p.objects['gcode_move'] = Status(homing_origin=[0, 0, .04, 0])     # TPU, put there by START_PRINT
        s = self.play('first_layer', lambda s: 'good')
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertNotIn('probe', self.saved())

    def test_first_layer_twice_in_one_print_adds_up(self):
        self.p.print_state, z = 'printing', [0.]
        self.p.objects['print_stats'].print_start_time = 5.
        self.p.objects['gcode_move'] = types.SimpleNamespace(get_status=lambda t: {'homing_origin': [0, 0, z[0], 0]})
        self.p.extra = lambda line, p: z.__setitem__(0, z[0] + float(p['Z_ADJUST'])) if 'Z_ADJUST' in p else None
        for goal in (-.02, -.04):
            self.play('first_layer', lambda s: 'save' if s['choices'][0]['id'] == 'save' else 'high' if z[0] > goal + .001 else 'good')
        self.assertAlmostEqual(float(self.saved()['probe']['z_offset']), -.375 + .04, places=3)

    def test_restart_comes_before_the_next_guided_step(self):
        for w in self.s['wizards']: self.e.history.data[w['name']] = {'time': 1, 'summary': ''}
        del self.e.history.data['limits'], self.e.history.data['flow']
        self.do(START='setup')
        for _ in range(60):
            if self.s['state'] != 'ask': break
            self.do(ANSWER=first(self.s))
        ids = [c['id'] for c in self.s['choices']]
        self.assertEqual((self.s['state'], ids[0]), ('done', 'restart'), self.s['text'])
        self.assertNotIn('next', ids)
        self.do(ANSWER='restart')
        self.assertEqual((self.p.gcode.log[-1], self.s['state']), ('RESTART', 'idle'))

    def test_belt_comparison(self):
        f = [float(i) for i in range(5, 135)]
        curve = lambda c: (f, [math.exp(-((x - c) / 8.) ** 2) for x in f])
        a, b, same, ratio = motion.compare_belts(curve(80.), curve(80.))
        self.assertEqual((a, b), (80., 80.)); self.assertGreater(same, 99.)
        a, b, same, ratio = motion.compare_belts(curve(70.), curve(90.))
        self.assertEqual((a, b), (70., 90.)); self.assertLess(same, 50.)
        self.assertEqual(motion.quiet_speeds({20.: 1., 30.: 1.1, 40.: 5., 50.: .9, 60.: 1.})[0], [40.])


class Mmu(Base):
    """Gate g really moves true[g] mm per commanded mm; the encoder reads enc_err times the real distance."""
    def setUp(self):
        super().setUp()
        self.enc, self.enc_err, self.servo, self.grip_from, self.grip = 0., 1., 'up', 110, 'up'
        self.tip, self.lowest_tip, self.stall_below, self.feeder_true = 0., 0., .45, 1.03
        self.true = {g: 1. for g in range(12)}
        self.rds = {g: 22.5 for g in range(12)}
        self.live = dict(self.rds)
        self.current, self.config, self.vars = .8, {}, {}
        test = self
        angles = {'up': 132, 'down': 90, 'move': 128}
        sel = types.SimpleNamespace(selector_offsets=[10. * g for g in range(12)],
                                    angle=132, is_homed=True)
        def drive():
            if test.servo != 'down': test.servo, sel.angle = 'down', angles['down']
        def release(): test.servo, sel.angle = 'up', angles['up']
        def set_angle(a): sel.angle = a
        sel.filament_drive, sel.filament_release = drive, release
        # as in Happy Hare: the angles belong to the selector's servo object, the speed to the selector's parameters
        sel.servo = types.SimpleNamespace(servo_angles=angles, _set_servo_angle=set_angle)
        sel.p = types.SimpleNamespace(selector_move_speed=40.)
        sel.servo._servo_save_pos = lambda pos: angles.__setitem__(pos, sel.angle)
        sel.selector_stepper = types.SimpleNamespace(stepper=Stepper('sel', dist=.01))
        self.sel = sel
        cal = types.SimpleNamespace(
            get_gear_rd=lambda g: self.rds[g], apply_gear_rd=lambda rd, g=0: self.live.__setitem__(g, rd),
            update_gear_rd=lambda rd, g: (self.rds.__setitem__(g, rd), self.live.__setitem__(g, rd)), mark_calibrated=lambda f: None)
        enc = types.SimpleNamespace(name='unit0', res=.9434, get_resolution=lambda: enc.res)
        enc.set_resolution = lambda r: setattr(enc, 'res', r)
        self.encoder = enc
        unit = types.SimpleNamespace(name='unit0', calibrator=cal, encoder=enc,
                                     p=types.SimpleNamespace(gear_load_speed=100., gear_from_filament_buffer_speed=100.,
                                                             gear_unload_speed=100.))
        @contextlib.contextmanager
        def wrap():     # Happy Hare opens the servo when the outermost one ends
            try: yield
            finally: release()
        self.mmu = m = types.SimpleNamespace(
            is_enabled=True, num_gates=12, gate_status=[1] * 12, filament_pos=0, gate_selected=0, is_in_print=lambda: False,
            get_status=lambda t: {'is_homed': True, 'enabled': True}, selector=lambda: sel, mmu_unit=lambda g=None: unit,
            wrap_sync_gear_to_extruder=wrap, get_encoder_distance=lambda dwell=None: self.enc,
            var_manager=types.SimpleNamespace(set=lambda k, v, **kw: self.vars.__setitem__(k, v)))
        m.select_gate = lambda g: setattr(m, 'gate_selected', g)
        m.set_filament_pos_state = lambda s: setattr(m, 'filament_pos', s)
        m.move_filament = lambda t, mm, speed=None, wait=False: self.gear(mm, speed or 100.)
        self.gear_limit = 1e9
        def load(allow_retry=True):
            if m.gate_status[m.gate_selected] < 1: raise MmuError("no filament")
            self.tip, m.filament_pos = 50., 2
        def unload(extra_homing=0.):
            assert self.servo == 'down', "unloading with the servo up"
            assert -20. < self.tip < 260., "filament tip lost at %.0f" % self.tip
            self.tip = -16.
        m._load_gate, m._unload_gate = load, unload
        self.p.objects['mmu'] = m
        # BoxTurtle
        self.lane = types.SimpleNamespace(stepper=Stepper(rd=22.73), do_enable=lambda on: self.events.append(('enable', on)))
        self.events = []
        f = types.SimpleNamespace(enabled=True, lanes=[0, 1, 2, 3, 8, 9, 10, 11, 4, -1, 6, 7], attached=None, how=None, feed_speed=100.,
                                  p_fwd=.3, p_rew=1., kick_fwd=.35, lead_rew=.25, early_rew=.2, assist_s=.06, assist_mm=30.,
                                  lengths={n: 900. for n in range(12)}, exit_state=lambda n: True)
        def attach(): f.attached, f.how = f.lanes[m.gate_selected], 'gear'
        def step(mover, mm, speed):
            assert self.servo == 'up'
            real = mm * self.feeder_true if self.current >= self.stall_below else mm * .3
            self.enc += abs(real) * self.enc_err
            self.tip += real
            return abs(real) * self.enc_err
        f._attach, f._step, f.move, f._move = attach, step, None, None
        f._wheel_off = lambda n, t: self.events.append(('off', n))
        f._nudge = lambda n, t: self.events.append(('nudge', f.assist_s))
        f._feeder = lambda n: self.lane
        self.follow = self.p.objects['bt_follow'] = f
        def extra(line, p):
            if line.startswith('SET_TMC_CURRENT'): self.current = float(p['CURRENT'])
            if line.startswith('MMU_TEST_CONFIG'):
                self.config.update({k: float(v) for k, v in p.items() if k != 'QUIET'})
            if line.startswith('MMU_SELECT') and self.config.get('selector_move_speed', 40.) > 110.:
                sel.selector_stepper.stepper.pos += 60      # lost steps show up at the next homing
        self.p.extra = extra

    def gear(self, mm, speed):
        assert self.servo == 'down'
        g = self.mmu.gate_selected
        # 22.5 is what the simulated gear would need to be exact
        real = mm * self.true[g] * self.rds_factor(g)
        if self.sel.angle > self.grip_from: real *= .5
        if mm > 0 and speed > self.gear_limit: real *= .8
        self.tip += real
        self.enc += abs(real) * self.enc_err * .9434 / .9434 * (self.encoder.res / .9434)

    def rds_factor(self, g): return 22.5 / self.live[g]

    def tearDown(self):
        # whatever happened: filament back in its gate or marked unknown
        self.assertIn(self.mmu.filament_pos, (0, -1))

    def test_gear_uses_the_ruler(self):
        self.true[0] = .97
        start = [0.]
        def person(s):
            if s['number']:
                self.assertEqual(self.servo, 'down', "filament loose while it is measured")
                return round(self.tip - start[0], 1)
            if s['choices'][0]['id'] == 'ok': start[0] = self.tip
            ids = [c['id'] for c in s['choices']]
            if 'more' in ids: return 'more' if self.tip < 100. else 'yes'
            return 'again' if 'again' in ids and len(s['rows']) < 3 else ids[0]
        s = self.play('gear', person)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(self.rds[0], 22.5 * .97, delta=.03)
        self.assertEqual(self.mmu.filament_pos, 0)

    def test_encoder_resolution(self):
        self.enc_err = .95
        s = self.play('encoder', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(self.encoder.res, .9434 / .95, places=3)
        self.assertIn('mmu_encoder_resolution', self.vars)

    def test_other_gates(self):
        self.true.update({3: 1.04, 5: .98})
        self.mmu.gate_status[7] = 0
        s = self.play('gates', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(self.rds[3], 22.5 * 1.04, places=3)
        self.assertAlmostEqual(self.rds[5], 22.5 * .98, places=3)
        self.assertEqual((self.rds[7], self.rds[9]), (22.5, 22.5))

    def test_servo_angle_is_the_loosest_that_grips_with_margin(self):
        s = self.play('servo', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual(self.sel.servo.servo_angles['down'], 106)
        self.play('servo', lambda s: 'discard' if len(s['choices']) == 2 else first(s))
        self.assertEqual(self.sel.servo.servo_angles['down'], 106)

    def test_loading_speed(self):
        self.gear_limit = 160.
        s = self.play('mmu_speed', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual(self.saved()['mmu_unit_parameters unit0']['gear_load_speed'], '120')

    def test_selector_speed(self):
        s = self.play('selector_speed', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual(self.saved()['mmu_unit_parameters unit0']['selector_move_speed'], '75')
        self.assertEqual(self.config['selector_move_speed'], 75.)

    def test_feeder_distance(self):
        s = self.play('feeder', lambda s: 'g2' if s['choices'][0]['id'] == 'all' else first(s))
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(float(self.saved()['mmu_stepper bt_feed_2']['rotation_distance']), 22.73 * 1.03, places=2)
        self.assertAlmostEqual(self.lane.stepper.rd, 22.73 * 1.03, places=2)
        self.assertEqual([k for k in self.saved() if 'bt_feed' in k], ['mmu_stepper bt_feed_2'])

    def test_feeder_current_has_margin_and_stays_below_the_rating(self):
        s = self.play('feeder_current', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual(self.saved()['tmc2209 mmu_stepper bt_feed_0']['run_current'], '0.68')
        self.assertNotIn('tmc2209 mmu_stepper bt_feed_5', self.saved())
        self.stall_below = .75
        self.play('feeder_current', first)
        self.assertLessEqual(float(self.saved()['tmc2209 mmu_stepper bt_feed_0']['run_current']), .9)

    def test_feeder_current_cancel_restores_it(self):
        self.do(START='feeder_current'); self.do(ANSWER='g0')
        self.do(CANCEL=1)
        self.assertEqual((self.current, self.mmu.filament_pos), (.8, 0))

    def wheel_person(self, key, attr, target, slow_is_low=True):
        state = {'picked': False}
        def person(s):
            ids = [c['id'] for c in s['choices']]
            if 'power_fwd' in ids:
                if state['picked']: return 'done'
                state['picked'] = True
                return key
            if 'slow' in ids:
                v = getattr(self.follow, attr)
                if abs(v - target) < .03: return 'good'
                return 'slow' if (v < target) == slow_is_low else 'fast'
            return ids[0]
        return person

    def test_wheel_power_from_too_slow_and_too_fast(self):
        s = self.play('wheels', self.wheel_person('power_fwd', 'p_fwd', .55))
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(float(self.saved()['bt_follow']['power_forward']), .55, delta=.03)
        self.assertAlmostEqual(self.follow.p_fwd, .55, delta=.03)
        self.assertEqual(list(self.saved()['bt_follow']), ['power_forward'])
        self.assertIn(('off', 0), self.events)

    def test_wheel_timing_runs_the_other_way(self):
        # "starts too late" must shorten the lead
        s = self.play('wheels', self.wheel_person('lead_rew', 'lead_rew', .1, slow_is_low=False))
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(self.follow.lead_rew, .1, delta=.03)

    def test_wheels_cancel_restores_settings_and_parks(self):
        self.do(START='wheels'); self.do(ANSWER='g0'); self.do(ANSWER='ok'); self.do(ANSWER='power_fwd'); self.do(ANSWER='slow')
        self.assertNotEqual(self.follow.p_fwd, .3)
        self.do(CANCEL=1)
        self.assertEqual(self.follow.p_fwd, .3)
        self.assertIn('MMU_PRELOAD GATE=0', self.p.gcode.log)
        self.assertNotIn('bt_follow', self.saved())

    def test_binding_lane_is_never_offered(self):
        for name in ('servo', 'feeder', 'feeder_current', 'wheels', 'mmu_speed'):
            self.do(START=name)
            self.assertNotIn('g9', [c['id'] for c in self.s['choices']], name)
            self.do(CANCEL=1)

    def test_loaded_or_unknown_filament_blocks_mmu_wizards(self):
        self.mmu.filament_pos = -1
        self.do(START='encoder')
        self.assertEqual(self.s['state'], 'error')

    def test_happy_hare_error_is_shown_plainly(self):
        self.mmu._load_gate = lambda allow_retry=True: (_ for _ in ()).throw(MmuError("jam"))
        self.do(START='encoder')
        self.assertEqual((self.s['state'], self.s['text']), ('error', 'jam'))


class Remaining(Mmu):
    """The wizards that lean on stock commands: feed them the real console wording and check what they make of it."""
    # keep Mmu's own tests from running twice
    for _n in [n for n in dir(Mmu) if n.startswith('test_')]: locals()[_n] = None
    del _n

    def setUp(self):
        super().setUp()
        self.say, self.on = self.p.gcode.respond_info, {}
        before = self.p.extra
        def extra(line, p):
            before(line, p)
            for k, f in self.on.items():
                if line.startswith(k): f(p)
        self.p.extra = extra

    def test_sensors(self):
        self.p.settings['tmc2209 stepper_x'] = {}
        self.p.objects['tmc2209 stepper_x'] = object()
        self.mmu.sensor_manager = types.SimpleNamespace(check_gate_sensor=lambda n, g: True)
        self.follow.c = types.SimpleNamespace(SENSOR_ENTRY_PREFIX='mmu_entry')
        self.p.objects['probe'] = Status(last_query=0)
        self.on['MEASURE_AXES_NOISE'] = lambda p: self.say("Axes noise for xy-axis accelerometer: 12.5 (x), 14.1 (y), 9.0 (z)")
        s = self.play('sensors', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual({r['name']: r['state'] for r in s['rows']}['Accelerometer noise'], 'ok')
        self.p.gcode.fail['DUMP_TMC'] = CommandError("no answer")
        self.assertEqual(self.play('sensors', first)['state'], 'error')

    def test_motors(self):
        s = self.play('motors', first)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertIn('M106 S0', self.p.gcode.log)
        self.assertEqual(self.play('motors', lambda s: 'no' if len(s['choices']) > 1 else 'ok')['state'], 'error')

    def test_level(self):
        self.on['QUAD_GANTRY_LEVEL'] = lambda p: self.say("Retries: 1/5 Probed points range: 0.004500 tolerance: 0.007500")
        self.on['PROBE_ACCURACY'] = lambda p: self.say("probe accuracy results: maximum 0.0025, minimum 0.0000, range 0.002500, "
                                                       "average 0.0012, median 0.0012, standard deviation 0.001100")
        s = self.play('level', first)
        self.assertEqual((s['state'], s['rows'][0]['value']), ('done', 'level, corners within 0.004500 mm'))

    def paper(self, true_z):
        """Bed felt by the probe at 0.010; the paper really drags at true_z."""
        probe = Status(last_probe_position=[175., 175., .010])
        self.p.objects['probe'] = probe
        self.on['PROBE'] = lambda p: self.p.pos.__setitem__(2, 2.)
        def person(s):
            if s['number'] or s['choices'][0]['id'] != 'high': return first(s)
            z = self.p.pos[2]
            return 'good' if abs(z - true_z) < .006 else 'high' if z > true_z else 'low'
        return person

    def test_z_offset(self):
        s = self.play('z_offset', self.paper(-.027))
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(float(self.saved()['probe']['z_offset']), -.375 + .037, delta=.007)
        self.assertFalse(any('PROBE_CALIBRATE' in l or 'TESTZ' in l for l in self.p.gcode.log))
        self.assertGreaterEqual(self.p.pos[2], 20.)

    def test_z_offset_second_run_without_restart_agrees(self):
        for _ in range(2): self.play('z_offset', self.paper(-.027))
        self.assertAlmostEqual(float(self.saved()['probe']['z_offset']), -.375 + .037, delta=.007)

    def test_z_offset_cancel_lifts_and_gives_up_far_below(self):
        self.paper(0.)
        self.do(START='z_offset')
        for a in ('ok', 'ok', 'ok', 'ok'): self.do(ANSWER=a)
        self.assertLess(self.p.pos[2], 1.)
        self.do(CANCEL=1)
        self.assertGreaterEqual(self.p.pos[2], 20.)
        self.assertEqual(self.play('z_offset', self.paper(-3.))['state'], 'error')

    def test_bed_mesh(self):
        self.p.objects['bed_mesh'] = Status(probed_matrix=[[.0, .1, .2], [.0, .0, .1], [-.2, .0, .1]])
        s = self.play('bed_mesh', first)
        self.assertEqual((s['state'], s['rows'][1]['value'], s['rows'][2]['value']),
                         ('done', 'front right (+0.200 mm)', 'back left (-0.200 mm)'))

    def test_belts_names_the_loose_one(self):
        def shake(p):
            c = 60. if p['AXIS'] == '1,-1' else 72.      # A is 1,-1 in Shake&Tune
            with open('/tmp/resonances_x_%s.csv' % p['NAME'], 'w') as f:
                f.write('freq,psd_x,psd_y,psd_z,psd_xyz\n')
                for i in range(5, 135): f.write('%.1f,0,0,0,%.6e\n' % (i, math.exp(-((i - c) / 6.) ** 2)))
        os.makedirs('/tmp', exist_ok=True)
        self.on['TEST_RESONANCES'] = shake
        self.do(START='belts'); self.do(ANSWER='ok')
        self.assertIn('Belt A is looser', self.s['text'])
        self.do(ANSWER='ok')
        self.assertEqual(self.s['state'], 'done')

    def test_vibration_finds_the_loud_speed(self):
        test = self
        class Client:
            def finish_measurements(self): pass
            def get_samples(self):
                v = float(re.search(r'F([\d.]+)$', [l for l in test.p.gcode.log if l.startswith('G1 X')][-1]).group(1)) / 60.
                a = 9. if abs(v - 120.) < 1. else 1.
                return [types.SimpleNamespace(time=i / 1000., accel_x=a * math.sin(i), accel_y=0., accel_z=0.) for i in range(2000)]
        self.p.objects['adxl345'] = types.SimpleNamespace(start_internal_client=Client)
        s = self.play('vibration', first)
        self.assertEqual((s['state'], s['summary'] if 'summary' in s else s['text']), ('done', 'avoid 120 mm/s'))
        self.assertEqual(self.p.accel, 8000.)

    def test_selector_positions(self):
        self.on['MMU_CALIBRATE_SELECTOR'] = lambda p: self.sel.selector_offsets.__setitem__(int(p['GATE']), 33.3)
        s = self.play('selector', lambda s: 'one' if s['choices'][0]['id'] == 'all' else 'g3' if s['choices'][0]['id'] == 'g0' else 'ok')
        self.assertEqual((s['state'], self.sel.selector_offsets[3], self.sel.selector_offsets[4]), ('done', 33.3, 40.))

    def test_bowden(self):
        got = {}
        cal = self.mmu.mmu_unit().calibrator
        cal.get_bowden_length, cal.calc_clog_detection_length = lambda g: 980., lambda l: 20.
        cal.update_bowden_length = lambda l, g: got.update(length=l)
        cal.update_clog_detection_length = lambda l, push: got.update(clog=l)
        self.on['MMU_CALIBRATE_BOWDEN'] = lambda p: self.p.gcode.respond_raw(
            "// Calibrated bowden length is 991.4mm. Recommended flowguard_encoder_max_motion (clog detection length): 19.8mm")
        self.assertEqual(self.play('bowden', first)['state'], 'done')
        self.assertEqual(got, {'length': 991.4, 'clog': 20.})

    def loads(self):
        self.on['MMU_LOAD'] = lambda p: setattr(self.mmu, 'filament_pos', 10)
        self.on['MMU_UNLOAD'] = lambda p: setattr(self.mmu, 'filament_pos', 0)

    def test_residual(self):
        self.loads()
        def person(s):
            if s['choices'] and s['choices'][0]['id'] == 'slow':
                v = self.config['toolhead_residual_filament']
                return 'good' if abs(v - 40.) < 2. else 'slow' if v < 40. else 'fast'
            return first(s)
        s = self.play('residual', person)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertAlmostEqual(float(self.saved()['mmu_toolhead default']['toolhead_residual_filament']), 40., delta=2.)
        self.assertEqual((self.mmu.filament_pos, self.p.temps['extruder'][1]), (0, 0.))

    def test_max_flow(self):
        self.loads()
        def person(s):
            m = re.match(r'That was (\d+)', s['text'])
            return ('good' if int(m.group(1)) < 22 else 'fast') if m else first(s)
        s = self.play('max_flow', person)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertIn('17 mm3/s', s['text'])
        self.assertNotIn('MMU_SYNC_GEAR_MOTOR SYNC=0', self.p.gcode.log[:-6])      # in step until the clean-up
        self.assertEqual(self.mmu.filament_pos, 0)


class Filament(Base):
    def person(self, line=None):
        def answer(s):
            ids = [c['id'] for c in s['choices']]
            if 'pla' in ids: return 'pla'
            if 'none' in ids and s['number']: return float(line)
            return first(s)
        return answer

    def test_pressure_advance_two_passes(self):
        s = self.play('pressure_advance', self.person(9))
        self.assertEqual(s['state'], 'done', s['text'])
        # line 9 of 0, .005, ... is .040; line 9 of the fine set from .035 in steps of .001 is .043
        self.assertAlmostEqual(self.e.materials.get('PLA', 'pressure_advance'), .043)
        self.assertAlmostEqual(self.p.uservars.variables['material_parameters']['PLA']['pressure_advance'], .043)
        self.assertIn('SET_PRESSURE_ADVANCE EXTRUDER=extruder ADVANCE=0.04750', self.p.gcode.log[-30:])
        self.assertEqual((self.p.temps['extruder'][1], self.p.temps['heater_bed'][1]), (0., 0.))

    def test_retraction_saves_the_chosen_band(self):
        def answer(s):
            ids = [c['id'] for c in s['choices']]
            return 'pla' if 'pla' in ids else 'b2' if 'b2' in ids else first(s)
        s = self.play('retraction', answer)
        self.assertEqual(s['state'], 'done', s['text'])
        self.assertEqual(self.e.materials.get('PLA', 'retract_length'), .6)

    def test_printed_pieces_stay_on_the_bed_and_extrude_sanely(self):
        for name in ('flow', 'temperature', 'pressure_advance', 'retraction'):
            self.p.gcode.log.clear(); self.p.filament = 0.; self.p.rd = self.p.ext_true
            self.assertEqual(self.play(name, self.person(8))['state'], 'done', name)
            for l in self.p.gcode.log:
                for axis, low, high in (('X', 20., 330.), ('Y', 20., 350.), ('Z', .15, 320.), ('E', -10., 61.)):
                    m = re.match(r'G1 .*\b%s(-?[\d.]+)' % axis, l)
                    if m and 'G91' not in l: self.assertTrue(low <= float(m.group(1)) <= high, (name, l))
            self.assertTrue(100. < self.p.filament < 6000., (name, self.p.filament))

    def test_never_low_near_the_brush(self):
        # after WIPE_NOZZLE the head is behind the bed, over the bucket
        self.p.objects['gcode_macro WIPE_NOZZLE'] = object()
        self.p.extra = lambda line, p: self.p.pos.__setitem__(slice(0, 3), [50., 350., 15.]) if line == 'WIPE_NOZZLE' else None
        self.p.objects['probe'] = Status(last_probe_position=[175., 175., .01])
        for name in ('flow', 'temperature', 'pressure_advance', 'retraction', 'z_offset'):
            self.p.path.clear()
            person = (lambda s: 'ok' if s['number'] else 'good' if s['choices'][0]['id'] == 'high' else first(s)) if name == 'z_offset' else self.person(8)
            self.assertEqual(self.play(name, person)['state'], 'done', name)
            last = (50., 350., 15.)
            for at in self.p.path:
                self.assertFalse(at[2] < 14. and max(at[1], last[1]) > 335., (name, last, at))
                last = at

    def test_nothing_touches_the_bed_before_it_is_confirmed_empty(self):
        self.p.objects['quad_gantry_level'] = Status(applied=False)
        self.p.objects['probe'] = Status(last_probe_position=[175., 175., .01], last_query=0)
        self.p.objects['bed_mesh'] = Status(probed_matrix=[[0., 0.], [0., 0.]])
        self.p.toolhead.get_status = lambda t: {'homed_axes': '', 'position': list(self.p.pos), 'max_velocity': 400.,
                                                'max_accel': 8000., 'square_corner_velocity': 5.}
        self.p.objects['adxl345'] = object()
        touches = lambda: [l for l in self.p.gcode.log if re.match(r'G28( Z)?$|QUAD_GANTRY|PROBE|BED_MESH_CAL|SHAPER|TEST_RES', l)]
        asked = []
        for w in self.s['wizards']:
            name = w['name']
            if name in ('sensors', 'motors', 'pid_bed', 'first_layer') or w['group'] in ('MMU', 'BoxTurtle'): continue
            self.p.gcode.log.clear()
            self.do(START=name)
            for _ in range(8):
                s = self.s
                if s['state'] != 'ask': break
                clear = 'must be empty' in s['text'] or 'must be clear' in s['text']
                if clear:
                    self.assertEqual(touches(), [], name)
                    asked.append(name)
                    break
                self.do(ANSWER=first(s))
                self.assertEqual(touches(), [], name)
            if self.s['state'] == 'ask': self.do(CANCEL=1)
        for name in ('homing', 'level', 'z_offset', 'pid_hotend', 'belts', 'shaper', 'vibration', 'limits', 'bed_mesh', 'extruder',
                     'temperature', 'max_flow', 'pressure_advance', 'retraction', 'flow'):
            self.assertIn(name, asked)

    def test_a_second_piece_asks_for_the_bed_again(self):
        seen = []
        def answer(s):
            if 'must be empty' in s['text']: seen.append(len([l for l in self.p.gcode.log if ' E' in l and l.startswith('G1 X')]))
            return self.person(8)(s)
        self.assertEqual(self.play('pressure_advance', answer)['state'], 'done')
        self.assertEqual(len(seen), 2)
        self.assertGreater(seen[1], seen[0])

    def test_no_test_print_on_a_height_that_is_not_loaded_yet(self):
        self.e.saved.update([('probe', 'z_offset', '-0.300')])
        s = self.play('flow', self.person())
        self.assertEqual((s['state'], self.p.temps['extruder'][1]), ('error', 0.))
        self.assertIn('Restart', s['text'])

    def test_levels_before_the_nozzle_is_hot(self):
        self.p.objects['quad_gantry_level'] = Status(applied=False)
        self.play('flow', self.person())
        log = self.p.gcode.log
        level = next(i for i, l in enumerate(log) if l.startswith('QUAD_GANTRY_LEVEL'))
        self.assertLess(level, next(i for i, l in enumerate(log) if 'HEATER=extruder' in l))

    def test_flow_factor(self):
        s = self.play('flow', lambda s: .5 if s['number'] and s['number']['unit'] == 'mm' else self.person()(s))
        self.assertIn('0.900', s['summary'] if 'summary' in s else str(s['rows']))


if __name__ == '__main__':
    unittest.main()
