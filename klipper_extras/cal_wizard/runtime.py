# What the wizards are written with: G-code that can be stopped, sensor readings, heaters, and the question types.
import collections, re

Wizard = collections.namedtuple('Wizard', 'name title group about minutes func while_printing')
Change = collections.namedtuple('Change', 'label section option old new unit digits')


def wizard(name, title, group, about, minutes, while_printing=False):
    def wrap(func):
        return Wizard(name, title, group, about, minutes, func, while_printing)
    return wrap


def change(label, section, option, old, new, unit='', digits=3):
    return Change(label, section, option, old, new, unit, digits)


def row(name, value, state='ok'):
    return {'name': name, 'value': str(value), 'state': state}


def button(ident, label, style=''):
    return {'id': ident, 'label': label, 'style': style}


class Stopped(Exception):
    pass


class Runtime:
    def __init__(self, engine, gcmd):
        self.engine, self.printer = engine, engine.printer
        self.reactor, self.gc = engine.reactor, engine.gcode
        self.error = self.printer.command_error
        self.undo = []
        self.toolhead = self.printer.lookup_object('toolhead')

    # ---- running things ---------------------------------------------------------
    def check(self):
        if self.engine.stop_flag:
            raise Stopped()
        if self.printer.is_shutdown():
            raise self.error("Klipper has shut down")

    def gcode(self, script):
        self.check()
        self.gc.run_script_from_command(script)
        self.check()

    def capture(self, script):
        """Run G-code and return the console lines it printed. Raises if it printed an error."""
        self.check()
        self.engine.capture = lines = []
        try:
            self.gc.run_script_from_command(script)
        finally:
            self.engine.capture = None
        self.check()
        # Happy Hare reports many failures on the console only
        bad = [x for x in lines if x.startswith('!!')]
        if bad:
            raise self.error(re.sub(r'<[^>]+>', '', bad[0][2:]).strip())
        return lines

    def capture_config(self, script):
        """Run a stock calibration command and return what it wanted SAVE_CONFIG to store, without storing it there."""
        configfile = self.printer.lookup_object('configfile')
        got = {}
        # shadows the method on this instance only; SAVE_CONFIG would refuse these options anyway
        configfile.set = lambda section, option, value: got.__setitem__((section, option.lower()), str(value))
        try:
            lines = self.capture(script)
        finally:
            del configfile.set
        return got, lines

    def say(self, detail, fraction=None):
        self.engine.progress(detail, fraction)

    def pause(self, seconds):
        end = self.reactor.monotonic() + seconds
        while True:
            self.check()
            now = self.reactor.monotonic()
            if now >= end:
                return
            self.reactor.pause(min(end, now + .25))

    def on_exit(self, action):
        """action is G-code or a callable. Run newest first when the wizard ends, however it ends."""
        self.undo.append(action)

    def clean_up(self):
        problems = []
        while self.undo:
            action = self.undo.pop()
            try:
                if callable(action):
                    action()
                else:
                    self.gc.run_script_from_command(action)
            except Exception as e:
                problems.append(str(e))
        return problems

    # ---- reading things ------------------------------------------------------------
    def obj(self, name):
        return self.printer.lookup_object(name, None)

    def need(self, name, what):
        o = self.obj(name)
        if o is None:
            raise self.error("%s is not configured on this printer" % what)
        return o

    def status(self, name):
        o = self.obj(name)
        return o.get_status(self.reactor.monotonic()) if o is not None else {}

    def setting(self, section, option, default=None):
        settings = self.printer.lookup_object('configfile').get_status(self.reactor.monotonic())['settings']
        return settings.get(section.lower(), {}).get(option.lower(), default)

    def value(self, section, option, default=None):
        """Like setting(), but a value a wizard saved since Klipper started comes first. The base for every correction."""
        running = self.setting(section, option, default)
        saved = self.engine.saved.read().get(section, {}).get(option)
        if saved is None:
            return running
        return float(saved) if isinstance(running, (int, float)) else saved

    def user_var(self, name, default=None):
        o = self.obj('gcode_macro _USER_VARIABLES')
        return o.variables.get(name, default) if o is not None else default

    # ---- motion ----------------------------------------------------------------------
    def centre(self):
        return self.setting('stepper_x', 'position_max', 0.) / 2., self.setting('stepper_y', 'position_max', 0.) / 2.

    bed_ok = False      # the person said the bed is empty; a printed piece takes it back

    def will_probe(self, level=False):
        return self.status('toolhead')['homed_axes'] != 'xyz' or bool(
            level and self.obj('quad_gantry_level') and not self.status('quad_gantry_level')['applied'])

    def bed_clear(self, level=False, always=False):
        """yield from this before home(). The nozzle is the probe: homing Z on a forgotten print would crash into it.
        Asks only if the bed is going to be touched (always: the wizard probes by itself), and once per piece."""
        if not self.bed_ok and (always or self.will_probe(level)):
            yield self.ask("The nozzle is going to touch the bed. It must be empty and clean.", [button('ok', "It is clear", 'primary')], clip='bed_clear')
            self.bed_ok = True

    def home(self, level=False):
        if self.will_probe(level) and not self.bed_ok:
            raise self.error("The printer has to home, but nobody confirmed that the bed is empty. Start the wizard again")
        if self.status('toolhead')['homed_axes'] != 'xyz':
            self.say("Homing")
            self.gcode("G28")
        if level and self.obj('quad_gantry_level') and not self.status('quad_gantry_level')['applied']:
            self.say("Levelling the gantry")
            self.gcode("QUAD_GANTRY_LEVEL")
            self.gcode("G28 Z")

    def go_centre(self, z=30.):
        x, y = self.centre()
        # up first, also when the target is low: the head may be over the brush or a clip at the edge
        high = max(z, 20.)
        if self.status('toolhead')['position'][2] < high:
            self.gcode("G90\nG1 Z%.2f F900" % high)
        self.gcode("G90\nG1 X%.1f Y%.1f F9000\nG1 Z%.2f F900\nM400" % (x, y, z))

    def park_for_filament(self):
        """Over the purge bucket if there is one, else high above the centre."""
        self.home()
        bucket = self.user_var('purge_bucket_xyz')
        if not bucket or float(bucket[0]) < 0:
            return self.go_centre(80.)
        x, y, z = [float(v) for v in bucket]
        high = max(z, 30.)
        if self.status('toolhead')['position'][2] < high:
            self.gcode("G90\nG1 Z%.1f F900" % high)
        self.gcode("G90\nG1 X%.1f Y%.1f F9000\nG1 Z%.1f F900\nM400" % (x, y, z))

    def keep_limits(self):
        t = self.status('toolhead')
        # the cruise ratio too: a resonance sweep sets it to 0 and puts it back only if it succeeds
        self.on_exit("SET_VELOCITY_LIMIT VELOCITY=%.3f ACCEL=%.3f SQUARE_CORNER_VELOCITY=%.3f MINIMUM_CRUISE_RATIO=%.3f" % (
            t['max_velocity'], t['max_accel'], t['square_corner_velocity'], t.get('minimum_cruise_ratio', .5)))

    def keep_gcode_state(self):
        self.gcode("SAVE_GCODE_STATE NAME=cal_wizard")
        self.on_exit("RESTORE_GCODE_STATE NAME=cal_wizard")

    # ---- heat --------------------------------------------------------------------------
    def heat(self, heater, target, wait=True):
        self.on_exit("SET_HEATER_TEMPERATURE HEATER=%s TARGET=0" % heater)
        self.gcode("SET_HEATER_TEMPERATURE HEATER=%s TARGET=%.1f" % (heater, target))
        if wait:
            self.wait_heat(heater, target)

    def wait_heat(self, heater, target):
        label = 'bed' if heater == 'heater_bed' else 'nozzle'
        while True:
            s = self.status(heater)
            if s['target'] < target - .1:
                raise self.error("The %s heater was switched off" % label)
            if s['temperature'] >= target - 2.:
                return
            self.say("Heating the %s: %.0f of %.0f C" % (label, s['temperature'], target),
                     max(0., min(1., s['temperature'] / target)))
            self.pause(1.)

    def extrude(self, mm, speed, note=None, min_temp=None):
        """Relative extrusion in short pieces, so Stop works. This printer's min_extrude_temp is 10, so check heat here."""
        left, done, sign = abs(mm), 0., 1. if mm > 0 else -1.
        while left > 1e-6:
            s = self.status('extruder')
            if s['temperature'] < (min_temp or 170.) or s['target'] < (min_temp or 170.):
                raise self.error("The nozzle is not hot enough to move filament (%.0f C)" % s['temperature'])
            d = min(left, max(5., speed * 2.))
            self.gcode("M83\nG1 E%.4f F%.1f\nM400" % (sign * d, speed * 60.))
            left -= d
            done += d
            if note:
                self.say("%s: %.0f of %.0f mm" % (note, done, abs(mm)), done / abs(mm))

    # ---- questions. Use as: answer = yield w.ask(...) --------------------------------------
    # clip: the 3D guide shown beside the step, a file in media/guides. None = the one of the wizard, '' = no picture.
    def ask(self, text, choices=None, rows=(), image='', clip=None):
        return {'text': text, 'choices': list(choices or [button('ok', 'Continue', 'primary')]), 'rows': list(rows),
                'image': image, 'clip': clip}

    def number(self, text, unit, low, high, value, step=1., rows=(), choices=(), image='', clip=None):
        return {'text': text, 'rows': list(rows), 'choices': list(choices), 'image': image, 'clip': clip,
                'number': {'unit': unit, 'min': low, 'max': high, 'value': value, 'step': step}}

    def bisect(self, run, low, high, value, text, slow, good, fast, resolution, unit='', digits=2, invert=False, clip=None):
        """Narrow a value down from "too slow" / "good" / "too fast". run(value) performs one try and may return a hint.
        invert: a larger value is the cure for "too fast" instead of "too slow". Returns the value, or None if given up."""
        limits = (low, high)
        while True:
            hint = run(value)
            shown = [row("Setting tried", "%.*f %s" % (digits, value, unit))]
            if hint:
                shown.append(hint)
            reply = yield self.ask(text, [button('slow', slow, 'slow'), button('good', good, 'good'),
                                          button('fast', fast, 'fast'), button('repeat', "Show me again"),
                                          button('type', "Enter a value")], shown, clip=clip)
            if reply == 'good':
                return value
            if reply == 'repeat':
                continue
            if reply == 'type':
                value = yield self.number("Value to try", unit, limits[0], limits[1], value, 10. ** -digits, clip='')
                low, high = limits
                continue
            more = (reply == 'slow') != invert
            if more:
                low = value
            else:
                high = value
            if high - low < resolution:
                at_limit = min(abs(value - limits[0]), abs(value - limits[1])) < resolution
                reply = yield self.ask(
                    "That is the end of the allowed range. Something mechanical may be wrong." if at_limit else
                    "The two answers are now closer together than this setting can resolve. Use the value in between?",
                    [button('use', "Use %.*f" % (digits, (low + high) / 2.), 'primary'),
                     button('restart', "Start the search again"), button('none', "Keep the old setting")])
                if reply == 'use':
                    return (low + high) / 2.
                if reply == 'none':
                    return None
                low, high = limits
            value = (low + high) / 2.

    # ---- saving ------------------------------------------------------------------------------
    def rows_for(self, changes):
        out = []
        for c in changes:
            old = '-' if c.old is None else '%.*f' % (c.digits, c.old) if isinstance(c.old, (int, float)) else c.old
            new = '%.*f' % (c.digits, c.new) if isinstance(c.new, (int, float)) else c.new
            out.append(row(c.label, "%s -> %s %s" % (old, new, c.unit)))
        return out

    def confirm(self, text, changes=(), rows=(), again=True, image=''):
        """Show old -> new. Returns 'save', 'again' or 'discard'."""
        choices = [button('save', "Save", 'primary')]
        if again:
            choices.append(button('again', "Measure again"))
        choices.append(button('discard', "Keep the old value"))
        return (yield self.ask(text, choices, self.rows_for(changes) + list(rows), image, clip=''))

    def store(self, changes, restart=False):
        """Write changes to calibration_saved.cfg. restart: Klipper only reads this option at start."""
        if not self.engine.included:
            raise self.error("calibration_saved.cfg is not included from printer.cfg, so nothing can be saved")
        out = []
        for c in changes:
            out.append((c.section, c.option, '%.*f' % (c.digits, c.new) if isinstance(c.new, (int, float)) else c.new))
        try:
            self.engine.saved.update(out)
        except (OSError, ValueError) as e:
            raise self.error("Could not save: %s" % e)
        if restart:
            self.engine.restart_needed = True

    def material_value(self, material, option):
        try:
            return self.engine.materials.get(material, option)
        except (OSError, ValueError) as e:
            raise self.error(str(e))

    def store_material(self, material, option, value, digits=4):
        try:
            self.engine.materials.set(material, option, value, digits)
        except (OSError, ValueError) as e:
            raise self.error("Could not save: %s" % e)
        # START_PRINT reads the running copy, so no restart is needed
        table = self.user_var('material_parameters')
        if table and material in table:
            table[material][option] = round(value, digits)


def find(lines, pattern, group=1):
    """Last match in captured console lines, or None."""
    for line in reversed(lines):
        m = re.search(pattern, line)
        if m:
            return m.group(group)
    return None
