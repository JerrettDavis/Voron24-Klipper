# Frame, homing, bed, vibration and heater wizards. Nearly all of this is measured, not asked.
import glob, math, os, time

from .runtime import wizard, change, row, button, find


# ---- helpers ---------------------------------------------------------------------------------
def xy_steppers(w):
    return {s.get_name(): s for s in w.toolhead.get_kinematics().get_steppers() if s.get_name() in ('stepper_x', 'stepper_y')}


def home_error(w, axis):
    """Home one axis from the bed centre and return (motor steps - distance Klipper believes) in mm.

    Lost steps or an early stall make the two differ: the motors then really travelled a different distance.
    """
    w.gcode("G90\nG1 X%.1f Y%.1f F9000\nM400" % w.centre())
    steppers = xy_steppers(w)
    w.toolhead.wait_moves()
    before = {n: s.get_mcu_position() for n, s in steppers.items()}
    start = w.toolhead.get_position()
    w.gcode("G28 %s\nM400" % axis)
    w.toolhead.wait_moves()
    travel = [abs(s.get_mcu_position() - before[n]) * s.get_step_dist() for n, s in steppers.items()]
    i = 'XY'.index(axis)
    believed = abs(w.toolhead.get_position()[i] - start[i])
    if w.setting('printer', 'kinematics') == 'corexy':
        # one axis turns both motors by the axis distance
        if abs(travel[0] - travel[1]) > .5:
            raise w.error("The two XY motors moved different distances (%.2f and %.2f mm)" % tuple(travel))
        real = sum(travel) / 2.
    else:
        real = travel[i]
    return real - believed


def psd_file(w, axis, name, extra=''):
    """Resonance sweep along a direction; returns (frequencies, power)."""
    for old in glob.glob('/tmp/resonances_*_%s.csv' % name):
        os.unlink(old)
    w.capture("TEST_RESONANCES AXIS=%s OUTPUT=resonances NAME=%s%s" % (axis, name, extra))
    files = glob.glob('/tmp/resonances_*_%s.csv' % name)
    if not files:
        raise w.error("The resonance test left no data")
    freqs, power = [], []
    with open(files[0]) as f:
        for line in f:
            cells = line.split(',')
            try:
                fr, p = float(cells[0]), float(cells[4])
            except (ValueError, IndexError):
                continue
            freqs.append(fr)
            power.append(p)
    if not freqs:
        raise w.error("The resonance data is empty")
    return freqs, power


def compare_belts(a, b):
    """(peak frequency A, peak frequency B, similarity 0-100, height ratio) of two sweeps."""
    (fa, pa), (fb, pb) = a, b
    n = min(len(pa), len(pb))
    pa, pb = pa[:n], pb[:n]
    peak_a, peak_b = fa[pa.index(max(pa))], fb[pb.index(max(pb))]
    ma, mb = sum(pa) / n, sum(pb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(pa, pb))
    var = math.sqrt(sum((x - ma) ** 2 for x in pa) * sum((y - mb) ** 2 for y in pb))
    return peak_a, peak_b, max(0., 100. * cov / var) if var else 0., max(pa) / max(pb) if max(pb) else 0.


def quiet_speeds(levels):
    """levels: {speed: vibration}. Returns (speeds to avoid, quietest speeds)."""
    ordered = sorted(levels.values())
    median = ordered[len(ordered) // 2]
    loud = [s for s, v in sorted(levels.items()) if v > 1.5 * median]
    return loud, sorted(sorted(levels, key=lambda s: levels[s])[:3])


# ---- wizards ------------------------------------------------------------------------------------
@wizard('sensors', "Sensor check", 'Machine', "Reads every sensor and motor driver. Nothing moves.", 1)
def sensors(w):
    rows, bad = [], 0
    for name, label in (('extruder', "Nozzle"), ('heater_bed', "Bed"), ('temperature_sensor Chamber', "Chamber")):
        s = w.status(name)
        if s:
            t = s['temperature']
            rows.append(row(label + " temperature", "%.1f C" % t, 'ok' if 5. < t < 300. else 'bad'))
    noz, bed = w.status('extruder'), w.status('heater_bed')
    if noz and bed and max(noz['temperature'], bed['temperature']) < 35. and not noz['target'] and not bed['target']:
        gap = abs(noz['temperature'] - bed['temperature'])
        rows.append(row("Nozzle and bed agree when cold", "%.1f C apart" % gap, 'ok' if gap < 4. else 'warn'))
    configured = w.printer.lookup_object('configfile').get_status(w.reactor.monotonic())['settings']
    drivers = sorted(s for s in configured if s.startswith('tmc') and w.obj(s) is not None)
    failed = []
    for i, section in enumerate(drivers):
        w.say("Motor driver " + section, i / float(len(drivers)))
        try:
            w.capture("DUMP_TMC STEPPER=%s REGISTER=IOIN" % section.split()[-1])
        except w.error as e:
            w.check()
            failed.append(section.split()[-1])
    if drivers:
        rows.append(row("Motor drivers answering", "%d of %d%s" % (
            len(drivers) - len(failed), len(drivers), ', not: ' + ', '.join(failed) if failed else ''), 'bad' if failed else 'ok'))
    if w.obj('resonance_tester'):
        w.say("Accelerometer")
        try:
            noise = find(w.capture("MEASURE_AXES_NOISE"), r'noise[^:]*:\s*(.+)')
            values = [float(x) for x in (noise or '').replace(',', ' ').replace('(', ' ').split()
                      if x.replace('.', '', 1).isdigit()]
            rows.append(row("Accelerometer noise", ' / '.join("%.0f" % v for v in values) + " (x / y / z)" if values else 'no reading',
                            'bad' if not values else 'warn' if max(values) > 100. else 'ok'))
        except w.error as e:
            w.check()
            rows.append(row("Accelerometer", str(e), 'bad'))
    if w.obj('probe'):
        w.capture("QUERY_PROBE")
        hit = w.status('probe').get('last_query')
        rows.append(row("Bed probe", "triggered" if hit else "open", 'warn' if hit else 'ok'))
    mmu = w.obj('mmu')
    if mmu is not None:
        rows.append(row("MMU", "enabled" if w.status('mmu')['enabled'] else "disabled", 'ok' if w.status('mmu')['enabled'] else 'warn'))
    follow = w.obj('bt_follow')
    if follow is not None and mmu is not None:
        for gate, lane in enumerate(follow.lanes):
            if lane < 0:
                continue
            entry = mmu.sensor_manager.check_gate_sensor(follow.c.SENSOR_ENTRY_PREFIX, gate)
            leaving = follow.exit_state(lane)
            words = {True: 'filament', False: 'empty', None: 'no switch'}
            # filament after the gears but not before them means a run-out lane or a stuck switch
            forgotten = leaving and entry and mmu.gate_status[gate] == 0
            rows.append(row("Lane for gate %d" % gate, "entry %s, exit %s%s" % (
                words[entry], words[leaving], ", but the MMU says empty" if forgotten else ''),
                'warn' if forgotten or (leaving and entry is False) else 'ok'))
    bad = sum(r['state'] == 'bad' for r in rows)
    warn = sum(r['state'] == 'warn' for r in rows)
    yield w.ask("Problems: %d. Worth a look: %d." % (bad, warn) if bad or warn else "Every sensor answers.",
                [button('ok', "Done", 'primary')], rows)
    if bad:
        raise w.error("%d sensors need attention before calibrating" % bad)
    return "all sensors answer" + (", %d to check" % warn if warn else ''), rows


@wizard('motors', "Motors and fans", 'Machine', "Moves each motor 1 mm and runs each fan. You confirm the right one responds.", 3)
def motors(w):
    names = [('stepper_x', "XY motor rear left, belt B (stepper_x)"), ('stepper_y', "XY motor rear right, belt A (stepper_y)"),
             ('stepper_z', "Z motor 0, front left"), ('stepper_z1', "Z motor 1, rear left"),
             ('stepper_z2', "Z motor 2, rear right"), ('stepper_z3', "Z motor 3, front right"), ('extruder', "Extruder motor")]
    yield w.ask("Each motor will move back and forth by 1 mm, ten times. Keep hands clear of the gantry. "
                "The nozzle must be at least 10 mm above the bed.", [button('ok', "Start", 'primary')])
    rows = []
    for name, label in names:
        if not w.setting(name, 'step_pin'):
            continue
        w.say(label)
        script = "STEPPER_BUZZ STEPPER=%s" % name
        while True:
            w.gcode(script + "\nM400")
            reply = yield w.ask("Did only this motor move? %s" % label,
                                [button('yes', "Yes", 'primary'), button('no', "No or wrong one"), button('repeat', "Repeat")])
            if reply != 'repeat':
                break
        rows.append(row(label, "moves" if reply == 'yes' else "wrong or not moving", 'ok' if reply == 'yes' else 'bad'))
    fans = []
    if w.obj('fan'):
        fans.append(("Part cooling fan", "M106 S255", "M106 S0"))
    for name in sorted(w.printer.lookup_objects('fan_generic')):
        short = name[0].split()[-1]
        fans.append(("Fan '%s'" % short, "SET_FAN_SPEED FAN=%s SPEED=1" % short, "SET_FAN_SPEED FAN=%s SPEED=0" % short))
    for label, on, off in fans:
        w.on_exit(off)
        w.gcode(on)
        reply = yield w.ask("%s is on. Is it spinning?" % label, [button('yes', "Yes", 'primary'), button('no', "No")])
        w.gcode(off)
        rows.append(row(label, "spins" if reply == 'yes' else "does not spin", 'ok' if reply == 'yes' else 'bad'))
    if any(r['state'] == 'bad' for r in rows):
        yield w.ask("Fix these before going on: check the wiring and the pin names in mcu.cfg.", rows=rows)
        raise w.error("Not every motor or fan responds correctly")
    return "%d outputs confirmed" % len(rows), rows


@wizard('homing', "Homing repeatability", 'Motion', "Homes X and Y several times and checks the motor steps against the travel.", 3)
def homing(w):
    yield w.ask("X and Y will home 5 times each. The bed must be clear. Keep a hand near the power switch the first time.",
                [button('ok', "Start", 'primary')])
    w.bed_ok = True      # just asked
    w.home()
    w.go_centre()
    errors = {'X': [], 'Y': []}
    for i in range(5):
        for axis in 'XY':
            w.say("Homing %s, pass %d of 5" % (axis, i + 1), (i * 2 + (axis == 'Y')) / 10.)
            errors[axis].append(home_error(w, axis))
    w.go_centre()
    rows, worst = [], 0.
    for axis in 'XY':
        # the first pass may carry an old position error, later ones show repeatability
        spread = max(abs(e) for e in errors[axis][1:])
        worst = max(worst, spread)
        rows.append(row("%s worst error" % axis, "%.3f mm" % spread, 'ok' if spread <= .1 else 'warn' if spread <= .5 else 'bad'))
    if worst > .5:
        yield w.ask("Homing is not reliable: the stall detection fires early or late. Run tools/tune_homing_speed.py, which "
                    "searches speed and SGTHRS together. Do not change SGTHRS by hand on this machine.", rows=rows)
        raise w.error("Homing error %.2f mm" % worst)
    return "worst error %.3f mm" % worst, rows


@wizard('level', "Gantry level and probe", 'Motion', "Levels the gantry and measures how repeatable the probe is.", 3)
def level(w):
    yield from w.bed_clear(always=True)
    w.home()
    rows = []
    if w.obj('quad_gantry_level'):
        w.say("Levelling the gantry")
        lines = w.capture("QUAD_GANTRY_LEVEL")
        final = find(lines, r'range[: ]+([\d.]+)')
        rows.append(row("Gantry", "level" + (", corners within %s mm" % final if final else ''),
                        'ok' if w.status('quad_gantry_level')['applied'] else 'bad'))
        w.gcode("G28 Z")
    w.go_centre(10.)
    w.say("Probing the same spot 10 times")
    lines = w.capture("PROBE_ACCURACY SAMPLES=10")
    sd, spread = find(lines, r'standard deviation ([\d.]+)'), find(lines, r'range ([\d.]+)')
    if sd is None:
        raise w.error("The probe test gave no result")
    sd = float(sd)
    rows.append(row("Probe scatter", "%.4f mm (range %s)" % (sd, spread), 'ok' if sd < .005 else 'warn' if sd < .01 else 'bad'))
    if sd >= .005:
        yield w.ask("The probe scatters more than 0.005 mm. Clean the nozzle, then check that the TAP carriage slides freely "
                    "and its magnets and screws are tight.", rows=rows, clip='clean_nozzle')
    return "probe scatter %.4f mm" % sd, rows


@wizard('z_offset', "Nozzle height (paper)", 'Motion', "Finds the probe Z offset. You judge the drag on a sheet of paper.", 5)
def z_offset(w):
    # Does its own height steps instead of PROBE_CALIBRATE: KlipperScreen opens its own page whenever a manual probe
    # starts, and an Accept there would go to SAVE_CONFIG, which cannot work on this printer
    running, old = w.setting('probe', 'z_offset'), w.value('probe', 'z_offset')
    if running is None:
        raise w.error("No probe is configured")
    bed = yield w.number("Bed temperature for the test. Use your printing temperature for the best result, 0 for a cold bed. "
                         "The nozzle must be clean.", 'C', 0., 115., 60., 5.)
    yield from w.bed_clear(always=True)
    if bed:
        w.heat('heater_bed', bed)
        w.heat('extruder', 150.)
    w.keep_gcode_state()
    w.home(level=True)
    w.gcode("WIPE_NOZZLE" if w.obj('gcode_macro WIPE_NOZZLE') else "M400")
    w.go_centre(10.)

    def to(z):
        # raw toolhead moves: no mesh, no G-code offset
        w.check()
        w.toolhead.manual_move([None, None, z], 5.)
        w.toolhead.wait_moves()
    w.on_exit(lambda: w.toolhead.manual_move([None, None, max(20., w.toolhead.get_position()[2])], 10.))
    while True:
        yield w.ask("The nozzle will probe the bed first. Keep the paper away until it has gone up again.",
                    [button('ok', "Probe now", 'primary')], clip='tap')
        w.say("Probing")
        w.capture("PROBE")
        contact = w.status('probe')['last_probe_position'][2]      # where the old offset puts the bed
        z, above, below = contact + .5, None, None
        to(contact + 5.)
        yield w.ask("Lay a sheet of ordinary paper under the nozzle.", [button('ok', "Done, lower the nozzle", 'primary')])
        while True:
            to(z)
            close = above is not None and below is not None and above - below < .011
            reply = yield w.ask("Slide the paper. How does it move?" + (" You are within 0.01 mm, so this is as good as it gets." if close else ''),
                                [button('high', "Free: too high", 'slow'), button('good', "Light drag: good", 'good'),
                                 button('low', "Stuck: too low", 'fast'), button('nudge_down', "Down 0.01"),
                                 button('nudge_up', "Up 0.01")], [row("Height above the old zero", "%.3f mm" % (z - contact))])
            if reply == 'good':
                break
            if reply == 'high':
                above = z
                z -= min(.1, (z - below) / 2.) if below is not None and below < z else .1
            elif reply == 'low':
                below = z
                z += min(.1, (above - z) / 2.) if above is not None and above > z else .1
            else:
                z += .01 if reply == 'nudge_up' else -.01
            if z < contact - .5:
                raise w.error("Already 0.5 mm below where the bed should be. Check for a loose nozzle or a probe that does not trigger")
        new = round(running + contact - z, 3)
        to(20.)
        c = change("Probe Z offset", 'probe', 'z_offset', old, new, 'mm')
        text = "The offset changes by %.3f mm." % (new - old)
        if abs(new - old) > .3:
            text += " That is a lot. Check for plastic on the nozzle before saving."
        reply = yield from w.confirm(text, [c])
        if reply == 'save':
            w.store([c], restart=True)
            return "z_offset %.3f mm" % new, w.rows_for([c])
        if reply == 'discard':
            return None
        w.go_centre(10.)


@wizard('first_layer', "First layer, live", 'Printing', "While a first layer prints: too high or too squished? Saves the result.", 3, True)
def first_layer(w):
    running = w.setting('probe', 'z_offset')
    if running is None:
        raise w.error("No probe is configured")
    # Only what is adjusted here counts. The offset already present holds the material's own offset (PET, TPU), which
    # START_PRINT adds again for every print
    start = w.status('gcode_move')['homing_origin'][2]
    # a second run in the same print goes on from what the first one saved; a new print starts from the running value
    this_print = getattr(w.obj('print_stats'), 'print_start_time', None)
    same = this_print is not None and w.engine.layer_print == this_print
    old = w.value('probe', 'z_offset') if same else running
    while True:
        shift = w.status('gcode_move')['homing_origin'][2] - start
        reply = yield w.ask("Look at the lines being printed now. Changes made before opening this page are not counted.",
                            [button('high', "Gaps, round lines: too high", 'slow'), button('good', "Flat and joined: good", 'good'),
                             button('low', "Rough, see-through: too low", 'fast')],
                            [row("Adjusted here", "%+.3f mm" % shift)])
        if reply == 'good':
            break
        step = -.02 if reply == 'high' else .02
        if abs(shift + step) > .3:
            raise w.error("Already %.2f mm away from the saved offset. Run the paper test instead" % shift)
        w.gcode("SET_GCODE_OFFSET Z_ADJUST=%.3f MOVE=%d" % (step, 'z' in w.status('toolhead')['homed_axes']))
    if abs(shift) < .001:
        return "z_offset %.3f mm confirmed" % old, []
    c = change("Probe Z offset", 'probe', 'z_offset', old, old - shift, 'mm')
    if (yield from w.confirm("Save this height for every print? It is used after the next Klipper restart; "
                             "the running print already has it.", [c], again=False)) != 'save':
        return None
    w.store([c], restart=True)
    w.engine.layer_print = this_print
    return "z_offset %.3f mm" % c.new, w.rows_for([c])


@wizard('bed_mesh', "Bed shape", 'Motion', "Maps the bed at printing temperature and tells you which corner is off.", 12)
def bed_mesh(w):
    bed = yield w.number("Bed temperature. Heat changes the shape, so use your printing temperature.", 'C', 0., 115., 100., 5.)
    yield from w.bed_clear(always=True)
    soak = 0.
    if bed:
        soak = yield w.number("How long should the bed soak once it is hot?", 'min', 0., 60., 10., 1.)
        w.heat('heater_bed', bed)
        end = w.reactor.monotonic() + soak * 60.
        while w.reactor.monotonic() < end:
            left = end - w.reactor.monotonic()
            w.say("Soaking, %d:%02d left" % divmod(int(left), 60), 1. - left / (soak * 60.))
            w.pause(min(5., left))
    w.home(level=True)
    w.say("Probing the bed")
    w.capture("BED_MESH_CALIBRATE")
    m = w.status('bed_mesh')['probed_matrix']
    if not m or not m[0]:
        raise w.error("No mesh was measured")
    flat = [z for line in m for z in line]
    spread = max(flat) - min(flat)
    corners = {'front left': m[0][0], 'front right': m[0][-1], 'back left': m[-1][0], 'back right': m[-1][-1]}
    high, low = max(corners, key=corners.get), min(corners, key=corners.get)
    rows = [row("Highest to lowest", "%.3f mm" % spread, 'ok' if spread < .3 else 'warn' if spread < .6 else 'bad'),
            row("Highest corner", "%s (%+.3f mm)" % (high, corners[high])),
            row("Lowest corner", "%s (%+.3f mm)" % (low, corners[low]))]
    yield w.ask("START_PRINT maps the bed for every print, so there is nothing to save." +
                (" Shim or loosen the bed mounts at these corners." if spread >= .3 else ''), rows=rows)
    return "range %.3f mm at %.0f C" % (spread, bed), rows


@wizard('belts', "Belt tension", 'Vibration', "Compares both XY belts with the accelerometer and says which one to tighten.", 5)
def belts(w):
    w.need('resonance_tester', "The accelerometer")
    yield w.ask("The toolhead will shake loudly for about 2 minutes per belt. Remove loose items from the printer.",
                [button('ok', "Start", 'primary')])
    while True:
        yield from w.bed_clear()
        w.home()
        w.say("Shaking belt A", .1)
        a = psd_file(w, '1,-1', 'cal_belt_a')      # same names as Shake&Tune and Voron: only the right motor turns
        w.say("Shaking belt B", .5)
        b = psd_file(w, '1,1', 'cal_belt_b')
        fa, fb, same, ratio = compare_belts(a, b)
        gap = abs(fa - fb)
        rows = [row("Belt A peak", "%.1f Hz" % fa), row("Belt B peak", "%.1f Hz" % fb),
                row("Frequency gap", "%.1f Hz" % gap, 'ok' if gap <= 3. else 'warn' if gap <= 8. else 'bad'),
                row("Curve similarity", "%.0f %%" % same, 'ok' if same >= 85. else 'warn')]
        if gap <= 3.:
            text = "The belts are evenly tensioned."
            if same < 85.:
                text += " The curves still differ, so check for a loose pulley screw, a rough idler or a loose toolhead part."
        else:
            text = ("Belt %s is looser. Tighten its tensioner by a quarter turn, or loosen the other one, then measure again. "
                    "Belt A is driven by the rear right motor, belt B by the rear left one." % ('A' if fa < fb else 'B'))
        reply = yield w.ask(text, [button('again', "Measure again", '' if gap <= 3. else 'primary'),
                                   button('ok', "Accept", 'primary' if gap <= 3. else '')], rows,
                                   clip=('belt_tighten' if gap > 3. else ''))
        if reply == 'ok':
            return "%.1f / %.1f Hz, %.0f %% alike" % (fa, fb, same), rows


@wizard('shaper', "Input shaper", 'Vibration', "Measures ringing on X and Y and picks the best filter for each.", 6)
def shaper(w):
    w.need('resonance_tester', "The accelerometer")
    w.need('input_shaper', "Input shaping")
    yield w.ask("The toolhead will shake loudly for about 2 minutes per axis. Tighten the toolhead and belts first; "
                "a loose part shows up here as ringing.", [button('ok', "Start", 'primary')])
    old = {k: w.value('input_shaper', k) for k in ('shaper_type_x', 'shaper_freq_x', 'shaper_type_y', 'shaper_freq_y')}
    revert = "SET_INPUT_SHAPER SHAPER_TYPE_X=%(shaper_type_x)s SHAPER_FREQ_X=%(shaper_freq_x)s " \
             "SHAPER_TYPE_Y=%(shaper_type_y)s SHAPER_FREQ_Y=%(shaper_freq_y)s" % old
    kept = []
    # Klipper applies the new filter at once; put the old one back unless it was saved
    w.on_exit(lambda: kept or w.gc.run_script_from_command(revert))
    while True:
        yield from w.bed_clear()
        w.home()
        changes, rows, limits = [], [], []
        for i, axis in enumerate('xy'):
            w.say("Measuring %s (Stop takes effect after this sweep)" % axis.upper(), .05 + i * .5)
            got, lines = w.capture_config("SHAPER_CALIBRATE AXIS=%s NAME=cal_wizard" % axis.upper())
            kind = got.get(('input_shaper', 'shaper_type_' + axis))
            freq = got.get(('input_shaper', 'shaper_freq_' + axis))
            if not kind or not freq:
                raise w.error("No result for the %s axis" % axis.upper())
            changes.append(change("%s filter" % axis.upper(), 'input_shaper', 'shaper_type_' + axis, old['shaper_type_' + axis], kind))
            changes.append(change("%s frequency" % axis.upper(), 'input_shaper', 'shaper_freq_' + axis,
                                  old['shaper_freq_' + axis], float(freq), 'Hz', 1))
            limit = find(lines, r"with '%s', suggested max_accel <= (\d+)" % kind)
            left = find(lines, r"shaper '%s' frequency.*vibrations = ([\d.]+)%%" % kind)
            if left:
                rows.append(row("%s ringing left" % axis.upper(), left + " %", 'ok' if float(left) < 5. else 'warn'))
            if limit:
                limits.append(int(limit))
                rows.append(row("%s highest print acceleration" % axis.upper(), limit + " mm/s2"))
        text = "Set the outer wall acceleration in the slicer to %d mm/s2 or less." % min(limits) if limits else "Done."
        reply = yield from w.confirm(text, changes, rows)
        if reply == 'save':
            w.store(changes)
            kept.append(True)
            return "X %s %.1f, Y %s %.1f Hz" % (changes[0].new, changes[1].new, changes[2].new, changes[3].new), \
                w.rows_for(changes) + rows
        if reply == 'discard':
            return None


@wizard('vibration_baseline', "Quick check baseline", 'Vibration',
        "Remembers how the healthy printer vibrates, for the quick check before a print.", 4)
def vibration_baseline(w):
    w.need('resonance_tester', "The accelerometer")
    guard = w.need('printer_guard', "The printer guard")
    bed = yield w.number("Record this when the belts and the input shaper are good. Bed temperature? Use the one you print with; "
                         "0 for a cold printer.", 'C', 0., 115., 100., 5.)
    yield from w.bed_clear()
    if bed:
        w.heat('heater_bed', bed)
    w.home()
    w.keep_limits()
    w.on_exit(lambda: w.obj('input_shaper').enable_shaping())     # a failed sweep leaves it off
    w.go_centre(50.)
    axes = guard.vibration.record(w, bed)
    rows = [row("%s resonance" % a.upper(), "%.1f Hz (repeats within %.1f)" % (axes[a]['peak'], axes[a]['noise'])) for a in 'xy']
    reply = yield w.ask("Saved. Check the vibration before every print? It takes about a minute. Small shifts are corrected for that "
                        "print, large ones are reported.", [button('yes', "Yes, every print", 'primary'), button('no', "No, only when I ask")], rows)
    guard.set_vibration(reply == 'yes')
    return "X %.1f, Y %.1f Hz" % (axes['x']['peak'], axes['y']['peak']), rows


@wizard('vibration', "Quiet print speeds", 'Vibration', "Finds speeds where the motors make the frame vibrate, to avoid in the slicer.", 5)
def vibration(w):
    chip = w.need(w.setting('resonance_tester', 'accel_chip', 'adxl345') or 'adxl345', "The accelerometer")
    yield w.ask("The head will run diagonal lines at speeds from 20 to 300 mm/s.", [button('ok', "Start", 'primary')])
    yield from w.bed_clear()
    w.home()
    w.keep_limits()
    cx, cy = w.centre()
    w.go_centre(50.)
    top = min(300., w.setting('printer', 'max_velocity', 300.))
    speeds = [float(s) for s in range(20, int(top) + 1, 10)]
    accel = 3000.
    w.gcode("SET_VELOCITY_LIMIT ACCEL=%.0f" % accel)
    levels, reach = {}, 80.
    for i, v in enumerate(speeds):
        w.say("%.0f mm/s" % v, i / float(len(speeds)))
        total = 0.
        for sy in (1., -1.):    # each diagonal turns one motor only
            a, b = (cx - reach, cy - sy * reach), (cx + reach, cy + sy * reach)
            w.gcode("G90\nG1 X%.1f Y%.1f F9000\nM400" % a)
            client = chip.start_internal_client()
            w.gcode("G1 X%.1f Y%.1f F%.0f" % (b[0], b[1], v * 60.))
            client.finish_measurements()
            samples = client.get_samples()
            # leave out speeding up and slowing down
            ramp = v / accel + .02
            if samples:
                t0, t1 = samples[0].time + ramp, samples[-1].time - ramp
                samples = [s for s in samples if t0 <= s.time <= t1]
            if len(samples) < 50:
                raise w.error("Too few accelerometer samples at %.0f mm/s" % v)
            n = float(len(samples))
            for axis in ('accel_x', 'accel_y', 'accel_z'):
                values = [getattr(s, axis) for s in samples]
                mean = sum(values) / n
                total += sum((x - mean) ** 2 for x in values) / n
        levels[v] = math.sqrt(total)
    loud, best = quiet_speeds(levels)
    text_loud = ', '.join("%.0f" % s for s in loud) or 'none'
    rows = [row("Avoid (mm/s)", text_loud, 'warn' if loud else 'ok'), row("Quietest (mm/s)", ', '.join("%.0f" % s for s in best))]
    choices = [button('ok', "Done", 'primary')]
    if w.obj('shaketune'):
        choices.append(button('full', "Full Shake&Tune graph (10 min)"))
    image = ''
    if (yield w.ask("Set wall speeds in the slicer away from the loud ones.", choices, rows)) == 'full':
        started = time.time()
        w.say("Shake&Tune is running (Stop takes effect at the end)")
        w.capture("CREATE_VIBRATIONS_PROFILE")
        folder = os.path.expanduser(w.setting('shaketune', 'result_folder', ''))
        new = [f for f in glob.glob(os.path.join(folder, 'vibrations', '*.png')) if os.path.getmtime(f) >= started]
        image = max(new, key=os.path.getmtime) if new else ''
        yield w.ask("The graph is in %s" % (image or folder), rows=rows, image=image)
    return "avoid %s mm/s" % text_loud, rows


@wizard('limits', "Top speed and acceleration", 'Motion', "Raises one limit step by step until the motors lose steps, then backs off.", 6)
def limits(w):
    what = yield w.ask("Which limit? The head runs fast loops well inside the frame, then homes to check for lost steps. "
                       "Keep a hand near the power switch.",
                       [button('accel', "Acceleration", 'primary'), button('speed', "Speed")])
    accel_now, speed_now = w.setting('printer', 'max_accel'), w.setting('printer', 'max_velocity')
    old = accel_now if what == 'accel' else speed_now
    unit, ceiling = ('mm/s2', 20000.) if what == 'accel' else ('mm/s', 600.)
    top = yield w.number("Highest value to try", unit, old, ceiling, min(ceiling, old * 1.5), 500. if what == 'accel' else 25.)
    yield from w.bed_clear(level=True)
    w.home(level=True)
    w.go_centre()
    w.keep_limits()
    normal = "SET_VELOCITY_LIMIT VELOCITY=%.0f ACCEL=%.0f" % (speed_now, accel_now)
    w.say("Checking homing before the test")
    for axis in 'XY':
        home_error(w, axis)     # clears any old position error
        if abs(home_error(w, axis)) > .5:
            raise w.error("Homing is not repeatable. Run the homing wizard first")
    cx, cy = w.centre()
    rx, ry = cx * .7, cy * .7
    n = 6
    values = [old * .8 + (top - old * .8) * i / (n - 1.) for i in range(n)]
    good, failed = None, None
    for i, value in enumerate(values):
        w.say("Trying %.0f %s" % (value, unit), i / float(n))
        v, a = (speed_now, value) if what == 'accel' else (value, accel_now)
        w.gcode("SET_VELOCITY_LIMIT VELOCITY=%.0f ACCEL=%.0f" % (v, a))
        loop = ["G90"]
        for _ in range(6):
            for dx, dy in ((-1, -1), (-1, 1), (1, 1), (1, -1)):
                loop.append("G1 X%.1f Y%.1f F%.0f" % (cx + dx * rx, cy + dy * ry, v * 60.))
        w.gcode('\n'.join(loop + ["G1 X%.1f Y%.1f" % (cx, cy), "M400"]))
        w.gcode(normal)
        try:
            lost = max(abs(home_error(w, axis)) for axis in 'XY')
        except w.error:
            w.check()
            lost = 99.
        if lost > .5:
            failed = value
            w.gcode("G28 X Y")
            w.go_centre()
            break
        good = value
    if good is None:
        raise w.error("Steps were lost even at %.0f %s. Check belts, motor current and binding" % (failed, unit))
    # one step below the failure is the highest pass; keep a tenth in hand when a limit was really found
    pick = good * .9 if failed else good
    pick = float(int(pick / (100. if what == 'accel' else 5.)) * (100 if what == 'accel' else 5))
    rows = [row("Highest pass", "%.0f %s" % (good, unit)),
            row("First failure", "%.0f %s" % (failed, unit) if failed else "none up to the top value")]
    c = change("Highest %s" % ("acceleration" if what == 'accel' else "speed"), 'printer',
               'max_accel' if what == 'accel' else 'max_velocity', old, pick, unit, 0)
    if (yield from w.confirm("This is what the motors can do. Print quality needs less: see the input shaper result.",
                             [c], rows, again=False)) != 'save':
        return None
    w.store([c], restart=True)
    return "%s %.0f %s" % (c.option, pick, unit), w.rows_for([c]) + rows


# ---- heaters --------------------------------------------------------------------------------------
def tune_pid(w, name, label, target):
    from .. import pid_calibrate
    from .. import heaters
    heater = w.need('heaters', "Heating").lookup_heater(name)
    base = heaters.PID_PARAM_BASE
    old = [w.value(name, k) for k in ('pid_kp', 'pid_ki', 'pid_kd')]
    if None in old:
        raise w.error("The %s does not use PID control" % label)
    w.on_exit("SET_HEATER_TEMPERATURE HEATER=%s TARGET=0" % name)
    while True:
        # like PID_CALIBRATE, but it can be stopped and shows its progress
        tune = pid_calibrate.ControlAutoTune(heater, target)
        previous = heater.set_control(tune)
        try:
            heater.set_temp(target)
            while tune.check_busy(0., 0., 0.):
                w.say("Heating cycle %d of 6, %.0f C" % (min(6, len(tune.peaks) // 2 + 1), w.status(name)['temperature']),
                      min(1., len(tune.peaks) / 12.))
                w.pause(1.)
        finally:
            heater.set_control(previous)
        new = list(tune.calc_final_pid())
        before = (previous.Kp, previous.Ki, previous.Kd, previous.temp_integ_max)
        previous.Kp, previous.Ki, previous.Kd = [k / base for k in new]
        previous.temp_integ_max = heater.get_max_power() / previous.Ki if previous.Ki else 0.

        def restore():
            previous.Kp, previous.Ki, previous.Kd, previous.temp_integ_max = before
        kept = []
        w.on_exit(lambda k=kept, r=restore: k or r())
        w.say("Checking the new values")
        w.heat(name, target)
        w.pause(45.)
        seen = []
        for _ in range(60):
            seen.append(w.status(name)['temperature'])
            w.say("Holding at %.0f C: %.1f" % (target, seen[-1]), len(seen) / 60.)
            w.pause(1.)
        off = max(abs(t - target) for t in seen)
        changes = [change("PID " + k[-2:], name, k, o, round(n, 3)) for k, o, n in zip(('pid_kp', 'pid_ki', 'pid_kd'), old, new)]
        rows = [row("Largest error over 1 minute", "%.1f C" % off, 'ok' if off < 1.5 else 'warn')]
        reply = yield from w.confirm("Tuned at %.0f C." % target, changes, rows)
        if reply == 'save':
            w.store(changes)
            kept.append(True)
            return "%.1f / %.2f / %.1f at %.0f C" % (new[0], new[1], new[2], target), w.rows_for(changes) + rows
        if reply == 'discard':
            return None
        restore()
        kept.append(True)


@wizard('pid_bed', "Bed temperature control", 'Heaters', "Tunes the bed heater and checks that it holds steady.", 15)
def pid_bed(w):
    target = yield w.number("Tune at the bed temperature you print with most.", 'C', 40., 115., 100., 5.)
    return (yield from tune_pid(w, 'heater_bed', "bed", target))


@wizard('pid_hotend', "Nozzle temperature control", 'Heaters', "Tunes the nozzle heater with the fan running, as in a print.", 6)
def pid_hotend(w):
    top = w.setting('extruder', 'max_temp', 280.) - 20.
    target = yield w.number("Tune at the nozzle temperature you print with most. Filament may ooze.", 'C', 170., top, min(top, 245.), 5.)
    fan = yield w.number("Part fan speed during the test", '%', 0., 100., 50., 10.)
    yield from w.bed_clear()
    w.park_for_filament()
    if fan and w.obj('fan'):
        w.on_exit("M106 S0")
        w.gcode("M106 S%.0f" % (fan * 2.55))
    return (yield from tune_pid(w, 'extruder', "nozzle", target))


SETUP = [sensors, motors, homing, level, z_offset, pid_bed, pid_hotend, belts, shaper, vibration_baseline, vibration, limits, bed_mesh]
EXTRA = [first_layer]
