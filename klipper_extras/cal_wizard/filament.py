# Extruder and per-filament wizards. The printer draws its own test pieces; the person reads them.
import math

from .runtime import wizard, change, row, button
from .mmu import pick_gate, ready

# nozzle, bed: starting points offered for each entry of the material table
TEMPS = {'PLA': (215., 60.), 'PET': (240., 80.), 'ABS': (245., 100.), 'TPU': (225., 50.)}


class Pen:
    """Draws lines with explicit extrusion, in small G-code chunks so Stop works."""
    def __init__(self, w, layer=.2, width=.45, retract=.5, retract_speed=40.):
        self.w, self.layer, self.width = w, layer, width
        d = w.setting('extruder', 'filament_diameter', 1.75)
        self.filament_area = math.pi * d * d / 4.
        self.retract, self.retract_speed, self.x, self.y, self.z = retract, retract_speed, None, None, 0.
        self.lines, self.flow = [], 1.

    def amount(self, mm, width=None):
        # cross-section of a flattened line: a rectangle with round ends
        wd = width or self.width
        area = self.layer * (wd - self.layer) + math.pi * self.layer ** 2 / 4.
        return mm * area / self.filament_area * self.flow

    def flush(self):
        if self.lines:
            self.w.gcode("G90\nM83\n" + '\n'.join(self.lines))
            self.lines = []

    def height(self, z):
        self.z = z
        self.lines.append("G1 Z%.3f F600" % z)

    def travel(self, x, y, speed=200., retract=True):
        r = self.retract if retract else 0.
        if r:
            self.lines.append("G1 E%.4f F%.0f" % (-r, self.retract_speed * 60.))
        self.lines.append("G1 X%.3f Y%.3f F%.0f" % (x, y, speed * 60.))
        if r:
            self.lines.append("G1 E%.4f F%.0f" % (r, self.retract_speed * 60.))
        self.x, self.y = x, y

    def line(self, x, y, speed, width=None):
        e = self.amount(math.hypot(x - self.x, y - self.y), width)
        self.lines.append("G1 X%.3f Y%.3f E%.5f F%.0f" % (x, y, e, speed * 60.))
        self.x, self.y = x, y

    def square(self, cx, cy, half, speed):
        self.travel(cx - half, cy - half)
        for dx, dy in ((1, -1), (1, 1), (-1, 1), (-1, -1)):
            self.line(cx + dx * half, cy + dy * half, speed)


def pick_material(w):
    table = w.user_var('material_parameters') or {}
    if not table:
        raise w.error("variables.cfg has no material table")
    reply = yield w.ask("Which material?", [button(m.lower(), m) for m in table])
    return next(m for m in table if m.lower() == reply)


def with_filament(w, material, bed=True):
    """Heat, then make sure filament is in the nozzle. Everything is undone at the end. Returns the nozzle temperature."""
    saved = w.value('probe', 'z_offset')
    if bed and saved != w.setting('probe', 'z_offset'):
        raise w.error("A new nozzle height is saved but not in use yet. Restart Klipper first")
    nozzle_t, bed_t = TEMPS.get(material, (230., 60.))
    nozzle = yield w.number("Nozzle temperature for this %s" % material, 'C', 170., w.setting('extruder', 'max_temp', 280.) - 10., nozzle_t, 5.)
    w.keep_gcode_state()
    if bed:
        bed_t = yield w.number("Bed temperature", 'C', 0., 115., bed_t, 5.)
        w.heat('heater_bed', bed_t, wait=False)
    mmu = w.obj('mmu')
    gate = None
    if mmu is not None and mmu.is_enabled and mmu.filament_pos == 0:
        ready(w)
        gate = yield from pick_gate(w, "Which gate holds the %s?" % material)
    # level now: the nozzle is the probe, and a hot loaded one leaves plastic on the bed and reads wrong
    yield from w.bed_clear(level=True)
    w.home(level=True)
    w.park_for_filament()
    w.heat('extruder', nozzle)
    if gate is not None:
        w.on_exit(lambda: mmu.filament_pos == 0 or w.gc.run_script_from_command("MMU_UNLOAD"))
        w.say("Loading gate %d" % gate)
        w.capture("MMU_SELECT GATE=%d" % gate)
        w.capture("MMU_LOAD")
    elif mmu is None or not mmu.is_enabled:
        yield w.ask("Push filament into the extruder until the gears grip it.", [button('ok', "Load 60 mm", 'primary')],
                    clip='extruder_insert')
        w.extrude(60., 5., "Loading")
    if mmu is not None and mmu.is_enabled:
        # keep gear and feeder moving with the extruder, or it has to drag the filament through them
        w.on_exit("MMU_SYNC_GEAR_MOTOR SYNC=0")
        w.capture("MMU_SYNC_GEAR_MOTOR SYNC=1")
    return nozzle


def start_piece(w, material, z_first=.2):
    """Clear bed, level, wipe, then lift away at the end. Returns a Pen above the first layer."""
    yield from w.bed_clear(always=True)
    if w.obj('heater_bed') and w.status('heater_bed')['target']:
        w.wait_heat('heater_bed', w.status('heater_bed')['target'])
    w.home()
    w.gcode("G92 E0\nM220 S100\nM221 S100")
    if w.obj('gcode_macro WIPE_NOZZLE'):
        w.gcode("WIPE_NOZZLE")
    table = (w.user_var('material_parameters') or {}).get(material, {})
    offset = float(table.get('additional_z_offset', 0.))
    pen = Pen(w, retract=float(table.get('retract_length', .5)), retract_speed=float(table.get('retract_speed', 40.)))
    pen.offset = offset
    top = w.setting('stepper_z', 'position_max', 300.)

    def lift():
        s = w.status('toolhead')
        if s['homed_axes'] == 'xyz':
            w.gc.run_script_from_command("M106 S0\nG90\nG1 Z%.1f F900" % min(top - 5., s['position'][2] + 15.))
    w.on_exit(lift)
    pen.z = z_first + offset
    w.bed_ok = False        # from here on there is something on it
    return pen


def prime(pen, x, y, length=60.):
    # the head may be low over the brush or the bucket behind the bed: up first, then across, only then down
    now = pen.w.status('toolhead')['position'][2]
    if now < 20.:
        pen.lines.append("G1 Z20 F900")
    pen.travel(x, y, retract=False)
    pen.height(pen.z)
    pen.line(x + length, y, 20., .6)


# ---- wizards ---------------------------------------------------------------------------------------------
@wizard('extruder', "Extruder distance", 'Extruder', "Feed 100 mm, measure what is left. Makes every extrusion the right length.", 8)
def extruder(w):
    mmu = w.obj('mmu')
    if mmu is not None and mmu.is_enabled and mmu.filament_pos != 0:
        raise w.error("Unload the MMU first (MMU_UNLOAD): this test uses a loose piece of filament")
    yield w.ask("You need a loose piece of filament, about 50 cm, a ruler and a marker. Take the bowden tube off the extruder.",
                [button('ok', "Ready", 'primary')], clip='extruder_tube')
    temp = yield w.number("Nozzle temperature for this filament", 'C', 180., 270., 230., 5.)
    w.keep_gcode_state()
    yield from w.bed_clear()
    w.park_for_filament()
    w.heat('extruder', temp)
    w.gcode("M221 S100")
    old = w.value('extruder', 'rotation_distance')
    kept = []

    def use(rd):
        w.gc.run_script_from_command("SET_EXTRUDER_ROTATION_DISTANCE EXTRUDER=extruder DISTANCE=%.5f" % rd)
    w.on_exit(lambda: kept or use(old))
    use(old)
    fed = 0.
    while True:
        reply = yield w.ask("Push the filament into the extruder until it stops, and keep light pressure on it. "
                            "Does plastic come out of the nozzle?",
                            [button('feed', "Feed 20 mm", '' if fed else 'primary'), button('ok', "Yes, it comes out", 'primary' if fed else '')],
                            clip='extruder_insert')
        if reply == 'ok':
            break
        w.extrude(20., 4., "Feeding")
        fed += 20.
    rd, rows = old, []
    while True:
        yield w.ask("Mark the filament exactly 120 mm above the extruder inlet.", [button('ok', "Marked, feed 100 mm", 'primary')], rows,
                    clip='extruder_mark')
        # slow, so the hotend cannot hold it back
        w.extrude(100., 2., "Feeding")
        left = yield w.number("Measure from the extruder inlet to your mark.", 'mm', 0., 119., 20., .5, rows)
        real = 120. - left
        new = round(rd * real / 100., 4)
        rows = rows + [row("Commanded 100 mm", "fed %.1f mm" % real, 'ok' if abs(real - 100.) <= .5 else 'warn')]
        use(new)
        c = change("Extruder rotation distance", 'extruder', 'rotation_distance', old, new, '', 4)
        text = "The new value is active now. Measure again to check it: 20 mm should be left."
        if abs(new / old - 1.) > .1:
            text = "That is more than 10 % off. Check the gear ratio, the mark and for slipping before saving. " + text
        reply = yield from w.confirm(text, [c], rows)
        if reply == 'discard':
            return None
        if reply == 'save':
            w.store([c])
            kept.append(True)
            break
        rd = new
    reply = yield w.ask("Saved. Push the loose filament back out?", [button('yes', "Yes", 'primary'), button('no', "No")])
    if reply == 'yes':
        w.extrude(5., 5.)
        w.extrude(-90., 20., "Pulling back")
    return "rotation distance %.4f" % new, w.rows_for([c])


def draw_pa(w, pen, values, slow=20., fast=100., gap=4.):
    """One line per value: slow, fast, slow. Every fifth line is longer, so they can be counted."""
    cx, cy = w.centre()
    y0 = cy - gap * (len(values) - 1) / 2.
    prime(pen, cx - 50., y0 - 10., 100.)
    pen.flush()
    for i, v in enumerate(values):
        w.say("Line %d of %d" % (i + 1, len(values)), i / float(len(values)))
        y = y0 + i * gap
        pen.travel(cx - 50., y)
        pen.flush()
        w.gcode("SET_PRESSURE_ADVANCE EXTRUDER=extruder ADVANCE=%.5f" % v)
        pen.line(cx - 25., y, slow)
        pen.line(cx + 25., y, fast)
        pen.line(cx + (60. if (i + 1) % 5 == 0 else 50.), y, slow)
        pen.flush()
    w.gcode("M400")


@wizard('pressure_advance', "Pressure advance", 'Filament', "Prints lines with rising values. You pick the most even one.", 10)
def pressure_advance(w):
    material = yield from pick_material(w)
    old = w.material_value(material, 'pressure_advance')
    now = w.status('extruder')['pressure_advance']
    w.on_exit("SET_PRESSURE_ADVANCE EXTRUDER=extruder ADVANCE=%.5f" % now)
    yield from with_filament(w, material)
    low, step, n, value = 0., .008 if material == 'TPU' else .005, 16, None
    for round_ in ("first", "fine"):
        pen = yield from start_piece(w, material)
        accel = w.status('toolhead')['max_accel']
        w.on_exit("SET_VELOCITY_LIMIT ACCEL=%.0f" % accel)
        w.gcode("SET_VELOCITY_LIMIT ACCEL=%.0f" % min(accel, 3000.))
        values = [low + i * step for i in range(n)]
        draw_pa(w, pen, values)
        w.gcode("G91\nG1 Z20 F900\nG90\nM400")
        pick = yield w.number("Count from the front. The single line at the very front does not count; every 5th line is longer. "
                              "Which line is the most even where the speed changes? Too low shows a bulge where it slows down, "
                              "too high shows a gap.", 'line', 1., float(n), (n + 1) // 2, 1.,
                              [row("Line 1", "%.4f" % values[0]), row("Line %d" % n, "%.4f" % values[-1])],
                              [button('none', "None is good")])
        if pick == 'none':
            raise w.error("No usable line. Check the first layer height and the filament, then try again")
        value = values[int(round(pick)) - 1]
        if round_ == "first":
            low, step, n = max(0., value - step), step / 5., 11
            if (yield w.ask("Print a finer set around %.4f?" % value, [button('yes', "Yes", 'primary'), button('no', "Good enough")])) == 'no':
                break
    c = change("%s pressure advance" % material, '', '', old, value, '', 4)
    if (yield from w.confirm("START_PRINT uses this for every %s print. Turn pressure advance off in the slicer." % material, [c], again=False)) != 'save':
        return None
    w.store_material(material, 'pressure_advance', value)
    return "%s %.4f" % (material, value), w.rows_for([c])


@wizard('flow', "Flow", 'Filament', "Prints a thin box. You measure the wall with a caliper.", 10)
def flow(w):
    material = yield from pick_material(w)
    yield from with_filament(w, material)
    pen = yield from start_piece(w, material)
    cx, cy = w.centre()
    prime(pen, cx - 30., cy - 40.)
    for i in range(3):      # brim
        pen.square(cx, cy, 20. + pen.width * (3 - i), 30.)
    layers = 40
    for i in range(layers):
        w.say("Layer %d of %d" % (i + 1, layers), i / float(layers))
        if i == 2 and material != 'ABS':
            pen.lines.append("M106 S128")
        pen.height(.2 * (i + 1) + pen.offset)
        pen.square(cx, cy, 20., 30. if i == 0 else 40.)
        pen.flush()
    w.gcode("M106 S0\nG91\nG1 Z30 F900\nG90\nM400")
    walls = []
    for side in ("front", "right", "back", "left"):
        walls.append((yield w.number("Measure the wall thickness at the middle of the %s side, near the top. Do not squeeze." % side,
                                     'mm', .2, .9, pen.width, .01, [row("Expected", "%.2f mm" % pen.width)])))
    mean, spread = sum(walls) / 4., max(walls) - min(walls)
    factor = pen.width / mean
    rows = [row("Average wall", "%.3f mm (wanted %.2f)" % (mean, pen.width)),
            row("Spread", "%.2f mm" % spread, 'ok' if spread <= .04 else 'warn'),
            row("Multiply the slicer flow ratio by", "%.3f" % factor, 'ok' if abs(factor - 1.) < .08 else 'warn')]
    text = "Flow is a slicer setting: in Orca, Filament > Flow ratio. New value = present value x %.3f." % factor
    if abs(factor - 1.) >= .08:
        text += " This is a big change, so run the extruder distance wizard first."
    yield w.ask(text, [button('ok', "Done", 'primary')], rows)
    return "%s: flow x %.3f" % (material, factor), rows


@wizard('max_flow', "Highest flow", 'Filament', "Extrudes faster and faster. You say when the extruder clicks or the strand gets thin.", 6)
def max_flow(w):
    # The encoder cannot judge this: with the MMU gear in step it only sees the gear, and without it the filament would
    # have to drag the stopped BoxTurtle feeder along
    material = yield from pick_material(w)
    temp = yield from with_filament(w, material, bed=False)
    d = w.setting('extruder', 'filament_diameter', 1.75)
    area = math.pi * d * d / 4.
    fastest = w.setting('extruder', 'max_extrude_only_velocity', 50.)
    good, rows = None, []
    for f in (8., 11., 14., 17., 20., 24., 28., 32., 36.):
        if f / area > fastest:
            break
        while True:
            w.extrude(40., f / area, "%.0f mm3/s" % f)
            reply = yield w.ask("That was %.0f mm3/s. How did it go?" % f,
                                [button('good', "Smooth", 'good'), button('fast', "Clicking or thin strand", 'fast'), button('repeat', "Repeat")], rows)
            if reply != 'repeat':
                break
        rows = rows + [row("%.0f mm3/s" % f, "smooth" if reply == 'good' else "too fast", 'ok' if reply == 'good' else 'bad')]
        if reply == 'fast':
            break
        good = f
    if good is None:
        raise w.error("Too fast even at 8 mm3/s. Check for a partial clog and the nozzle temperature")
    pick = good * .85
    yield w.ask("In Orca, set Filament > Max volumetric speed to %.0f mm3/s for this %s at %.0f C." % (pick, material, temp),
                [button('ok', "Done", 'primary')], rows)
    return "%s: %.0f mm3/s" % (material, pick), rows


def tower(w, pen, material, bands, apply, layers=15):
    """Two square posts. apply(band, pen) sets up each band; a ridge marks where a band starts."""
    cx, cy = w.centre()
    posts, half = (cx - 30., cx + 30.), 8.
    prime(pen, cx - 40., cy - 30.)
    for x in posts:
        for i in range(4):
            pen.square(x, cy, half + pen.width * (4 - i), 30.)
    total, k = layers * len(bands), 0
    for band in bands:
        pen.flush()
        apply(band, pen)
        for i in range(layers):
            w.say("%s, layer %d of %d" % (band, k + 1, total), k / float(total))
            if k == 2:
                pen.lines.append("M106 S%d" % (60 if material == 'ABS' else 255))
            pen.height(.2 * (k + 1) + pen.offset)
            speed = 25. if k == 0 else 40.
            for x in posts:
                if i == 0:
                    pen.square(x, cy, half + .5, speed)     # the ridge
                pen.square(x, cy, half, speed)
                pen.square(x, cy, half - pen.width, speed)
            pen.flush()
            k += 1
    w.gcode("M106 S0\nG91\nG1 Z20 F900\nG90\nM400")


@wizard('retraction', "Retraction", 'Filament', "Prints two posts with rising retraction. You pick the first clean band.", 20)
def retraction(w):
    material = yield from pick_material(w)
    old = w.material_value(material, 'retract_length')
    yield from with_filament(w, material)
    pen = yield from start_piece(w, material)
    # a direct drive needs little; more than 2 mm pulls soft plastic into the cold end
    bands = [.4, .8, 1.2, 1.6, 2., 2.4] if material == 'TPU' else [.2, .4, .6, .8, 1., 1.3]

    def apply(band, p):
        p.retract = band
    tower(w, pen, material, bands, apply)
    reply = yield w.ask("Ridges separate the bands; band 1 is at the bottom. Which is the lowest band without strings or blobs?",
                        [button('b%d' % i, "Band %d: %.1f mm" % (i + 1, b)) for i, b in enumerate(bands)] +
                        [button('none', "All have strings")])
    if reply == 'none':
        yield w.ask("Strings at every length usually mean wet filament or too much heat. Dry it, or run the temperature wizard.")
        return None
    value = bands[int(reply[1:])]
    c = change("%s retraction" % material, '', '', old, value, 'mm', 2)
    if (yield from w.confirm("Used by START_PRINT for firmware retraction. If the slicer does its own retraction, enter it there too.",
                             [c], again=False)) != 'save':
        return None
    w.store_material(material, 'retract_length', value, 2)
    return "%s %.1f mm" % (material, value), w.rows_for([c])


@wizard('temperature', "Print temperature", 'Filament', "Prints a tower that gets cooler as it grows. You pick the best band.", 20)
def temperature(w):
    material = yield from pick_material(w)
    top = yield from with_filament(w, material)
    pen = yield from start_piece(w, material)
    bands = [t for t in (top - 5. * i for i in range(7)) if t >= 175.]

    def apply(band, p):
        w.gcode("SET_HEATER_TEMPERATURE HEATER=extruder TARGET=%.0f" % band)
    tower(w, pen, material, bands, apply)
    reply = yield w.ask("Band 1, at the bottom, is the hottest. Try to snap the bands and look at strings and corners. Which is best?",
                        [button('b%d' % i, "Band %d: %.0f C" % (i + 1, b)) for i, b in enumerate(bands)])
    best = bands[int(reply[1:])]
    yield w.ask("In Orca, set Filament > Nozzle temperature to %.0f C for this %s." % (best, material), [button('ok', "Done", 'primary')])
    return "%s %.0f C" % (material, best), []


SETUP = [extruder, temperature, max_flow, pressure_advance, retraction, flow]
