# ERCF and BoxTurtle wizards. The ERCF encoder is the measuring instrument; one ruler reading at gate 0 anchors all of it.
import contextlib

from .runtime import wizard, change, row, button, find


# ---- helpers ------------------------------------------------------------------------------------
@contextlib.contextmanager
def hh_errors(w):
    # Happy Hare raises its own exception type; turn it into one the engine shows as a normal message
    try:
        yield
    except Exception as e:
        if type(e).__name__ == 'MmuError':
            raise w.error(str(e))
        raise


def ready(w, unloaded=True):
    mmu = w.need('mmu', "The MMU")
    if not mmu.is_enabled:
        raise w.error("The MMU is disabled. MMU ENABLE=1 first")
    if mmu.is_in_print():
        raise w.error("The MMU is busy with a print")
    if unloaded and mmu.filament_pos != 0:
        raise w.error("Filament is in the toolhead or its state is unknown. Run MMU_UNLOAD or MMU_RECOVER first")
    if not w.status('mmu').get('is_homed', True):
        w.say("Homing the selector")
        w.capture("MMU_HOME")
    return mmu


def usable_gates(w, filament=True, feeder=False):
    mmu, follow = w.obj('mmu'), w.obj('bt_follow')
    out = []
    for gate in range(mmu.num_gates):
        if gate in w.engine.skip_gates or (filament and mmu.gate_status[gate] < 1):
            continue
        if feeder and (follow is None or gate >= len(follow.lanes) or follow.lanes[gate] < 0):
            continue
        out.append(gate)
    return out


def pick_gate(w, text, **which):
    gates = usable_gates(w, **which)
    if not gates:
        raise w.error("No suitable gate has filament. Load one first")
    reply = yield w.ask(text, [button('g%d' % g, "Gate %d" % g) for g in gates])
    return int(reply[1:])


class InBowden:
    """Filament of one gate held a little past the encoder, put back however the wizard ends."""
    def __init__(self, w, gate):
        self.w, self.mmu, self.loaded, self.out = w, w.obj('mmu'), False, 0.
        w.say("Bringing gate %d filament to the encoder" % gate)
        with hh_errors(w), self.mmu.wrap_sync_gear_to_extruder():
            self.mmu.select_gate(gate)
            self.mmu._load_gate(allow_retry=False)
            self.loaded = True
            w.on_exit(self.put_back)
        w.check()

    def put_back(self):
        if not self.loaded:
            return
        self.loaded = False
        try:
            with hh_errors(self.w), self.mmu.wrap_sync_gear_to_extruder():
                self.mmu.selector().filament_drive()
                # the long way in one move, stopping short: pulling the tip out of the gear needs a hand to fix
                if self.out > 60.:
                    self.mmu.move_filament(None, 40. - self.out, speed=60., wait=True)
                self.mmu._unload_gate(extra_homing=150.)
                self.mmu.set_filament_pos_state(0)
        except Exception:
            self.mmu.set_filament_pos_state(-1)
            raise

    def gear(self, mm, speed=None):
        """Move with the gear; returns what the encoder saw."""
        self.w.check()
        # no wrap_sync_gear_to_extruder() here: leaving it opens the servo, and the filament must stay gripped while
        # the person cuts and measures it. put_back() ends with the wrap and lets go
        with hh_errors(self.w):
            self.mmu.selector().filament_drive()
            before = self.mmu.get_encoder_distance(dwell=True)
            self.mmu.move_filament(None, mm, speed=speed, wait=True)
            seen = abs(self.mmu.get_encoder_distance(dwell=True) - before)
            self.out += seen if mm > 0 else -seen
            return seen


def follower(w, gate):
    """The bt_follow module with this gate's feeder attached to the gear, servo up. Returns (module, feeder number)."""
    follow = w.need('bt_follow', "The BoxTurtle")
    mmu = w.obj('mmu')
    if not follow.enabled:
        w.on_exit("BT_FOLLOW ENABLE=0")
        w.gcode("BT_FOLLOW ENABLE=1")
    with hh_errors(w), mmu.wrap_sync_gear_to_extruder():
        mmu.select_gate(gate)
    follow._attach()
    if follow.attached is None or follow.how != 'gear':
        raise w.error("The feeder for gate %d did not attach" % gate)
    mmu.selector().filament_release()
    n = follow.attached
    w.on_exit(lambda: (follow._wheel_off(n, w.toolhead.get_last_move_time()), follow._feeder(n).do_enable(False)))
    return follow, n


def feed(w, follow, mm, speed, wheel=True, held=None):
    w.check()
    with hh_errors(w):
        seen = abs(follow._step(follow.move if wheel else follow._move, mm, speed))
    if held is not None:
        held.out += seen if mm > 0 else -seen
    w.check()
    return seen


def config_section(w):
    return 'mmu_unit_parameters %s' % w.obj('mmu').mmu_unit().name


# ---- ERCF ------------------------------------------------------------------------------------------
@wizard('selector', "Selector positions", 'MMU', "You centre the selector on each gate by hand; the printer measures where it is.", 10)
def selector(w):
    mmu = ready(w)
    sel = mmu.selector()
    old = list(sel.selector_offsets)
    done, rows = [], []
    gates = [g for g in range(mmu.num_gates) if g not in w.engine.skip_gates]
    which = yield w.ask("Which gates?", [button('all', "All gates"), button('one', "One gate", 'primary')])
    if which == 'one':
        reply = yield w.ask("Which gate?", [button('g%d' % g, "Gate %d" % g) for g in gates])
        gates = [int(reply[1:])]
    w.on_exit("MMU_HOME")
    for gate in gates:
        w.capture("MMU_SERVO POS=up")
        w.capture("MMU_MOTORS_OFF")
        reply = yield w.ask("Slide the selector by hand until it is centred on gate %d. A short piece of filament pushed "
                            "through the gate and the selector shows when it is in line. Take it out again." % gate,
                            [button('ok', "Centred", 'primary'), button('skip', "Skip this gate"), button('end', "Finish")])
        if reply == 'end':
            break
        if reply == 'skip':
            continue
        w.say("Measuring gate %d" % gate)
        w.capture("MMU_CALIBRATE_SELECTOR GATE=%d EXTRAPOLATE=0" % gate)
        new = sel.selector_offsets[gate]
        moved = abs(new - old[gate]) if old[gate] >= 0 else 0.
        rows.append(row("Gate %d" % gate, "%.1f -> %.1f mm" % (old[gate], new), 'warn' if moved > 2. else 'ok'))
        done.append(gate)
    if not done:
        return None
    w.capture("MMU_HOME")
    return "%d gates measured" % len(done), rows


@wizard('selector_speed', "Selector speed", 'MMU', "Finds the fastest selector speed that loses no steps.", 5)
def selector_speed(w):
    ready(w)
    mmu, section = w.obj('mmu'), config_section(w)
    stepper = mmu.selector().selector_stepper.stepper
    old = mmu.selector().p.selector_move_speed
    final = [old]
    w.on_exit(lambda: w.gc.run_script_from_command("MMU_TEST_CONFIG selector_move_speed=%.1f QUIET=1" % final[0]))
    last = max(usable_gates(w, filament=False))

    def home_steps():
        w.capture("MMU_HOME")
        w.capture("MMU_SELECT GATE=0")
        w.toolhead.wait_moves()
        return stepper.get_mcu_position()
    home_steps()
    good, rows = None, []
    for i, speed in enumerate((40., 60., 80., 100., 130., 160., 200.)):
        w.say("%.0f mm/s" % speed, i / 7.)
        w.gcode("MMU_TEST_CONFIG selector_move_speed=%.1f QUIET=1" % old)
        before = home_steps()
        w.gcode("MMU_TEST_CONFIG selector_move_speed=%.1f QUIET=1" % speed)
        for gate in (last, 0, last // 2, last, 1, last, 0):
            w.capture("MMU_SELECT GATE=%d" % gate)
        w.gcode("MMU_TEST_CONFIG selector_move_speed=%.1f QUIET=1" % old)
        lost = abs(home_steps() - before) * stepper.get_step_dist()
        rows.append(row("%.0f mm/s" % speed, "%.2f mm lost" % lost, 'ok' if lost < .4 else 'bad'))
        if lost >= .4:
            break
        good = speed
    if good is None:
        raise w.error("The selector loses steps even at 40 mm/s. Check the servo 'move' angle and the belt")
    pick = max(40., round(good * .75 / 5.) * 5.)
    c = change("Selector speed", section, 'selector_move_speed', old, pick, 'mm/s', 0)
    if (yield from w.confirm("A quarter is kept in hand.", [c], rows, again=False)) != 'save':
        return None
    w.store([c])
    final[0] = pick
    return "%.0f mm/s" % pick, rows


@wizard('servo', "Servo grip", 'MMU', "Finds the servo angle that grips without slipping, using the encoder.", 5)
def servo(w):
    mmu = ready(w)
    sel = mmu.selector()
    gate = yield from pick_gate(w, "Which gate should be used for the test? It needs filament in it.")
    arm = getattr(sel, 'servo', None)
    if arm is None or not hasattr(arm, 'servo_angles'):
        raise w.error("This MMU has no grip servo")
    old, up = arm.servo_angles['down'], arm.servo_angles['up']
    held = InBowden(w, gate)
    release = 1 if up > old else -1
    saved = []

    def restore():
        if not saved:
            arm.servo_angles['down'] = old
        sel.filament_release()
    results = []
    w.on_exit(restore)
    # from slightly tighter than now towards open; the loosest angle that still grips spares the servo and the filament
    for i in range(-1, 6):
        angle = old + release * 4 * i
        if not 0 <= angle <= 180:
            continue
        w.say("Angle %d" % angle, (i + 1) / 7.)
        sel.filament_release()
        arm.servo_angles['down'] = angle
        seen = (held.gear(80., 60.) + held.gear(-80., 60.)) / 160.
        results.append((angle, seen))
        if seen < .8:
            # bring it back with the known angle
            break
    sel.filament_release()
    arm.servo_angles['down'] = old
    best = max(s for _, s in results)
    if best < .9:
        raise w.error("No angle grips: at best %.0f %% of the movement arrives. Check the servo arm and the top hat" % (best * 100.))
    firm = [a for a, s in results if s >= best - .02]
    # keep 4 degrees of extra pressure beyond the loosest angle that still held
    pick = firm[-1] - release * 4 if len(firm) > 1 else firm[-1]
    rows = [row("Angle %d" % a, "%.0f %% arrives" % (s * 100.), 'ok' if s >= best - .02 else 'warn') for a, s in results]
    reply = yield w.ask("Suggested angle: %d (now %d)." % (pick, old),
                        [button('save', "Save", 'primary'), button('discard', "Keep the old value")], rows)
    if reply != 'save':
        return None
    sel.filament_release()
    arm._set_servo_angle(pick)
    arm._servo_save_pos('down')
    saved.append(True)
    return "down %d" % pick, rows


@wizard('gear', "Gear distance, gate 0", 'MMU', "The one MMU measurement that needs a ruler. Everything else is compared with it.", 5)
def gear(w):
    mmu = ready(w)
    if mmu.gate_status[0] < 1:
        raise w.error("Gate 0 has no filament. Load it first")
    cal = mmu.mmu_unit().calibrator
    yield w.ask("Pull the bowden tube out of the MMU outlet, after the encoder, so the filament can come out freely.",
                [button('ok', "It is open", 'primary')], clip='outlet_tube')
    held = InBowden(w, 0)
    old = cal.get_gear_rd(0)
    kept = []
    w.on_exit(lambda: kept or cal.apply_gear_rd(old, 0))
    length, out = 200., 0.
    while True:
        reply = yield w.ask("Is filament sticking out of the outlet?",
                            [button('yes', "Yes", 'primary'), button('more', "No, feed 20 mm")], clip='outlet_cut')
        if reply == 'yes':
            break
        if out > 300.:
            raise w.error("Fed 300 mm and nothing came out. Check the filament path")
        held.gear(20., 30.)
        out += 20.
    rows, rd = [], old
    while True:
        yield w.ask("Cut the filament flush with the outlet, unless it already is.", [button('ok', "Cut, feed 200 mm", 'primary')],
                    clip='outlet_cut')
        held.gear(length, 40.)
        got = yield w.number("Measure what came out, straightened, from the outlet to the tip.", 'mm', 120., 280., length, .5, rows)
        new = round(rd * got / length, 4)
        rows = rows + [row("Commanded %.0f mm" % length, "measured %.1f mm" % got, 'ok' if abs(got - length) <= 1. else 'warn')]
        held.gear(-length, 40.)
        cal.apply_gear_rd(new, 0)
        rd = new
        c = change("Gate 0 rotation distance", '', '', old, new, '', 4)
        reply = yield from w.confirm("The new value is active now. Measuring once more should give %.0f mm. After saving, run the encoder wizard: it depends on this." % length, [c], rows)
        if reply == 'discard':
            return None
        if reply == 'save':
            # update_gear_rd scales the bowden length from the value it still has on record
            cal.update_gear_rd(new, 0)
            kept.append(True)
            break
    w.say("Putting the filament back")
    held.put_back()
    yield w.ask("Push the bowden tube back into the outlet.", [button('ok', "Done", 'primary')], clip='outlet_tube_back')
    return "rotation distance %.4f" % new, rows


@wizard('encoder', "Encoder", 'MMU', "Compares encoder counts with the gate 0 gear.", 4)
def encoder(w):
    mmu = ready(w)
    if mmu.gate_status[0] < 1:
        raise w.error("Gate 0 has no filament. Load it first")
    enc = mmu.mmu_unit().encoder
    held = InBowden(w, 0)
    old = enc.get_resolution()
    while True:
        moves = []
        for i, sign in enumerate((1, -1) * 3):
            w.say("Pass %d of 6" % (i + 1), i / 6.)
            moves.append(held.gear(sign * 400.) / 400.)
        ratio = sum(moves) / len(moves)
        if ratio < .5:
            raise w.error("The encoder saw only %.0f %% of the movement. Check the grip and the encoder wheel" % (ratio * 100.))
        spread = (max(moves) - min(moves)) * 100.
        new = old / ratio
        c = change("Encoder resolution", '', '', old, new, 'mm', 4)
        rows = [row("Spread between passes", "%.1f %%" % spread, 'ok' if spread < 1.5 else 'warn')]
        if abs(ratio - 1.) > .2:
            rows.append(row("Change", "%.0f %%" % ((1. / ratio - 1.) * 100.), 'bad'))
        reply = yield from w.confirm("A large spread means the filament slips in the gear or in the encoder.", [c], rows)
        if reply == 'discard':
            return None
        if reply == 'save':
            break
    from ..mmu import mmu_constants as c_
    enc.set_resolution(new)
    mmu.var_manager.set(c_.VARS_MMU_ENCODER_RESOLUTION, round(new, 4), namespace=enc.name, write=True)
    mmu.mmu_unit().calibrator.mark_calibrated(c_.CALIBRATED_ENCODER)
    return "%.4f mm per count" % new, rows


@wizard('gates', "Gear distance, other gates", 'MMU', "Measures every other loaded gate with the encoder.", 15)
def gates(w):
    mmu = ready(w)
    todo = [g for g in usable_gates(w) if g != 0]
    if not todo:
        raise w.error("No gate besides gate 0 has filament")
    cal = mmu.mmu_unit().calibrator
    empty = [g for g in range(1, mmu.num_gates) if g not in todo]
    yield w.ask("Gates %s will be measured, about a minute each.%s" % (
        ', '.join(map(str, todo)), " Skipped, no filament: %s." % ', '.join(map(str, empty)) if empty else ''),
        [button('ok', "Start", 'primary')])
    rows, results, reference = [], [], cal.get_gear_rd(0)
    for i, gate in enumerate(todo):
        w.say("Gate %d" % gate, i / float(len(todo)))
        old = cal.get_gear_rd(gate)
        try:
            held = InBowden(w, gate)
            moves = [held.gear(sign * 400.) / 400. for sign in (1, -1, 1, -1)]
            held.put_back()
        except w.error as e:
            w.check()
            rows.append(row("Gate %d" % gate, "failed: %s" % e, 'bad'))
            # put_back stays on the exit list; do not carry on with filament in an unknown place
            break
        new = old * sum(moves) / len(moves)
        fine = abs(new / reference - 1.) < .2
        rows.append(row("Gate %d" % gate, "%.4f -> %.4f" % (old, new), 'ok' if fine and max(moves) - min(moves) < .02 else 'bad'
                        if not fine else 'warn'))
        if fine:
            results.append((gate, new))
    if not results:
        yield w.ask("No gate gave a usable result.", rows=rows)
        raise w.error("No gate could be measured")
    reply = yield w.ask("Save these values? Gates marked as a problem are left as they are.",
                        [button('save', "Save", 'primary'), button('discard', "Keep the old values")], rows)
    if reply != 'save':
        return None
    for gate, new in results:
        cal.update_gear_rd(new, gate)
    return "%d gates" % len(results), rows


@wizard('bowden', "Bowden length", 'MMU', "Feeds filament until it touches the extruder gears and measures the way.", 6)
def bowden(w):
    mmu = ready(w)
    cal = mmu.mmu_unit().calibrator
    gate = yield from pick_gate(w, "Which gate should be used? All gates share this length.")
    old = cal.get_bowden_length(gate)
    guess = yield w.number("Rough length of the tube from the MMU to the extruder", 'mm', 200., 2000., old if old > 0 else 1000., 10.)
    while True:
        w.say("Feeding to the extruder, 3 times (Stop takes effect at the end)")
        w.capture("MMU_SELECT GATE=%d" % gate)
        got = find(w.capture("MMU_CALIBRATE_BOWDEN BOWDEN_LENGTH=%.0f REPEATS=3 SAVE=0" % guess), r'bowden length is ([\d.]+)')
        if got is None:
            raise w.error("Happy Hare gave no bowden length. See the console")
        new = float(got)
        c = change("Bowden length", '', '', old if old > 0 else None, new, 'mm', 1)
        rows = []
        if old > 0 and abs(new - old) > 15.:
            rows.append(row("Difference", "%.1f mm" % (new - old), 'warn'))
        reply = yield from w.confirm("", [c], rows)
        if reply == 'discard':
            return None
        if reply == 'save':
            cal.update_bowden_length(new, gate)
            cal.update_clog_detection_length(cal.calc_clog_detection_length(new), push=True)
            return "%.1f mm" % new, w.rows_for([c])


@wizard('mmu_speed', "Loading speed", 'MMU', "Raises the filament speed until the gear starts to slip.", 5)
def mmu_speed(w):
    mmu = ready(w)
    gate = yield from pick_gate(w, "Which gate? Use the one with the heaviest spool.")
    p, section = mmu.mmu_unit().p, config_section(w)
    names = ('gear_load_speed', 'gear_from_filament_buffer_speed', 'gear_unload_speed')
    held = InBowden(w, gate)
    base = (held.gear(400., 50.) + held.gear(-400., 50.)) / 800.
    good, rows = None, []
    for i, speed in enumerate((80., 100., 120., 150., 180., 220.)):
        w.say("%.0f mm/s" % speed, i / 6.)
        # back at a safe speed, by the distance that really went out
        out = held.gear(400., speed)
        held.gear(-out, 50.)
        kept = out / 400. / base
        rows.append(row("%.0f mm/s" % speed, "%.1f %% arrives" % (kept * 100.), 'ok' if kept > .97 else 'bad'))
        if kept <= .97:
            break
        good = speed
    if good is None:
        raise w.error("The gear slips even at 80 mm/s. Check the servo grip and that the spool turns freely")
    pick = round(good * .8 / 5.) * 5.
    changes = [change(n.replace('_', ' '), section, n, getattr(p, n), pick, 'mm/s', 0) for n in names]
    if (yield from w.confirm("A fifth is kept in hand for heavier spools.", changes, rows, again=False)) != 'save':
        return None
    w.store(changes)
    for n in names:
        w.gcode("MMU_TEST_CONFIG %s=%.1f QUIET=1" % (n, pick))
    return "%.0f mm/s" % pick, rows


@wizard('residual', "Filament left in the hotend", 'MMU', "Tunes how far a new filament is pushed in after a cut.", 12)
def residual(w):
    ready(w)
    section = 'mmu_toolhead default'
    old = w.value(section, 'toolhead_residual_filament')
    if old is None:
        raise w.error("toolhead_residual_filament is not set")
    gate = yield from pick_gate(w, "Which gate should be loaded and unloaded for this test?")
    temp = yield w.number("Nozzle temperature for this filament", 'C', 180., 270., 230., 5.)
    yield from w.bed_clear()
    w.park_for_filament()
    w.heat('extruder', temp)
    saved = []
    w.on_exit(lambda: w.gc.run_script_from_command(
        "MMU_TEST_CONFIG toolhead_residual_filament=%.1f QUIET=1" % (saved[0] if saved else old)))
    w.on_exit(lambda: w.obj('mmu').filament_pos == 0 or w.gc.run_script_from_command("MMU_UNLOAD"))
    w.capture("MMU_SELECT GATE=%d" % gate)

    def attempt(value):
        w.gcode("MMU_TEST_CONFIG toolhead_residual_filament=%.1f QUIET=1" % value)
        w.say("Unload, cut and load with %.1f mm" % value)
        if w.obj('mmu').filament_pos != 0:
            w.capture("MMU_UNLOAD")
        w.capture("MMU_LOAD")
    value = yield from w.bisect(attempt, 5., 55., old, "Look at the nozzle after the load. What came out?",
                                "A long blob: pushed too far", "Just a little", "Nothing: not far enough", 1., 'mm', 1)
    if value is None:
        return None
    c = change("Filament left after a cut", section, 'toolhead_residual_filament', old, value, 'mm', 1)
    if (yield from w.confirm("", [c], again=False)) != 'save':
        return None
    w.store([c])
    saved.append(value)
    return "%.1f mm" % value, w.rows_for([c])


# ---- BoxTurtle -----------------------------------------------------------------------------------------
@wizard('lane_switches', "Lane switches", 'BoxTurtle',
        "You take the filament out and put it back; the printer checks that both switches of the lane follow.", 4)
def lane_switches(w):
    follow, mmu = w.need('bt_follow', "The BoxTurtle"), w.need('mmu', "The MMU")
    gates = [g for g, n in enumerate(follow.lanes) if n >= 0 and g not in w.engine.skip_gates]
    entry = lambda g: mmu.sensor_manager.check_gate_sensor(follow.c.SENSOR_ENTRY_PREFIX, g)
    leaving = lambda g: follow.exit_state(follow.lanes[g])
    words = {True: 'filament', False: 'empty', None: 'no switch'}
    if not any(leaving(g) is not None for g in gates):
        raise w.error("The switches behind the feeders are not configured")
    # suspicious lanes first
    odd = [g for g in gates if (entry(g) is True) != (leaving(g) is True)]
    reply = yield w.ask("Which lane? You need to stand at the BoxTurtle.",
                        [button('g%d' % g, "Gate %d%s" % (g, ' (check)' if g in odd else ''), 'primary' if g in odd else '')
                         for g in odd + [g for g in gates if g not in odd]])
    gate = int(reply[1:])

    def seen(want):
        """Give the switches 3 s to follow. Returns (rows, wrong switches)."""
        for _ in range(12):
            if entry(gate) is want and leaving(gate) is want:
                break
            w.pause(.25)
        found = (("Entry switch", entry(gate)), ("Switch behind the feeder", leaving(gate)))
        return [row(n, words[v], 'ok' if v is want else 'bad') for n, v in found], [n for n, v in found if v is not want]

    if leaving(gate):
        # whatever the MMU believes: only a person can tell filament from a stuck switch
        reply = yield w.ask("The switch behind the feeder reports filament. Is there really filament in this lane? Do not pull on it: "
                            "that turns the feeder backwards.",
                            [button('eject', "Yes, rewind it", 'primary'), button('stuck', "No, the lane is empty"),
                             button('other', "Stop here")])
        if reply == 'other':
            return None
    else:
        reply = ''
    if reply == 'eject':
        if not entry(gate):
            raise w.error("The end of the filament has already passed the entry switch, so it cannot be rewound. Use up the rest first, "
                          "then test this lane")
        ready(w)
        w.say("Rewinding")
        w.capture("MMU_EJECT GATE=%d" % gate)
    text, rows = "Lift the end of the filament out of gate %d. It must come freely. Both switches must let go." % gate, []
    if reply == 'stuck':
        text = "Check that nothing is left in gate %d, not even a broken piece." % gate
    while True:
        reply = yield w.ask(text, [button('ok', "The lane is empty", 'primary'), button('end', "Stop here")], rows, clip='lane_empty')
        if reply == 'end':
            return None
        rows, wrong = seen(False)
        if not wrong:
            break
        text = ("%s still reports filament. Look for a broken piece inside. If there is none, the switch does not let go: loosen its "
                "screws and move it a little away from the filament path, then check again." % ' and '.join(wrong))
    text = ("Good, both let go. Now cut the tip straight and push the filament in until the feeder takes it. The lane loads by itself. "
            "Wait until it has stopped.")
    while True:
        reply = yield w.ask(text, [button('ok', "It has stopped", 'primary'), button('end', "Stop here")], rows, clip='lane_insert')
        if reply == 'end':
            return None
        rows, wrong = seen(True)
        if not wrong:
            return "gate %d: both switches follow" % gate, rows
        if len(wrong) == 2 or wrong[0].startswith('Entry'):
            text = ("The entry switch does not see the filament. If it is pushed in far enough, move the switch a little closer to the "
                    "filament path, then check again.")
        else:
            text = ("The entry switch works, the one behind the feeder does not see the filament. If the feeder holds the filament, move "
                    "that switch a little closer to the path. If it does not, cut the tip straight and push it in again.")


@wizard('feeder', "Feeder distance", 'BoxTurtle', "Matches each lane feeder to the ERCF encoder.", 10)
def feeder(w):
    ready(w)
    todo = usable_gates(w, feeder=True)
    if not todo:
        raise w.error("No lane with a feeder has filament")
    reply = yield w.ask("Measure one lane or every loaded lane?",
                        [button('all', "All: gates " + ', '.join(map(str, todo)), 'primary')] + [button('g%d' % g, "Gate %d" % g) for g in todo])
    if reply != 'all':
        todo = [int(reply[1:])]
    rows, changes, apply = [], [], []
    for i, gate in enumerate(todo):
        held = InBowden(w, gate)
        follow, n = follower(w, gate)
        w.say("Gate %d, feeder %d" % (gate, n), i / float(len(todo)))
        moves = [feed(w, follow, mm, 60., held=held) / 300. for mm in (300., -300., 300., -300.)]
        held.put_back()
        ratio = sum(moves) / 4.
        stepper = follow._feeder(n).stepper
        old = stepper.get_rotation_distance()[0]
        fine = .9 < ratio < 1.1
        new = old * ratio
        rows.append(row("Feeder %d" % n, "%.4f -> %.4f%s" % (old, new, '' if fine else " (too far off, not saved)"), 'ok' if fine else 'bad'))
        if fine:
            changes.append(change("Feeder %d" % n, 'mmu_stepper bt_feed_%d' % n, 'rotation_distance', old, new, '', 4))
            apply.append((stepper, new))
    if not changes:
        yield w.ask("No lane gave a usable result. Check for slipping filament or a blocked tube.", rows=rows)
        raise w.error("No feeder could be measured")
    reply = yield w.ask("Save these values?", [button('save', "Save", 'primary'), button('discard', "Keep the old values")], rows)
    if reply != 'save':
        return None
    w.store(changes)
    for stepper, new in apply:
        stepper.set_rotation_distance(new)
    return "%d feeders" % len(changes), rows


@wizard('feeder_current', "Feeder motor power", 'BoxTurtle', "Finds the lowest current that still pulls the spool, then adds a margin.", 5)
def feeder_current(w):
    ready(w)
    gate = yield from pick_gate(w, "Which lane? Use the one with the heaviest spool: one setting serves all lanes.", feeder=True)
    held = InBowden(w, gate)
    follow, n = follower(w, gate)
    old = w.value('tmc2209 mmu_stepper bt_feed_%d' % n, 'run_current')
    if old is None:
        raise w.error("The feeder has no TMC2209 section")
    normal = "SET_TMC_CURRENT STEPPER=bt_feed_%d CURRENT=%.2f" % (n, old)
    kept_new = []
    w.on_exit(lambda: kept_new or w.gc.run_script_from_command(normal))
    good, rows = None, []
    base = (feed(w, follow, 200., 60., held=held) + feed(w, follow, -200., 60., held=held)) / 400.
    if base < .8:
        raise w.error("The feeder already slips at %.2f A" % old)
    for i, current in enumerate((.8, .7, .6, .5, .4, .3)):
        w.say("%.1f A" % current, i / 6.)
        w.gcode("SET_TMC_CURRENT STEPPER=bt_feed_%d CURRENT=%.2f" % (n, current))
        out = feed(w, follow, 200., follow.feed_speed, held=held)
        w.gcode(normal)
        if out > 2.:
            feed(w, follow, -out, 60., held=held)
        kept = out / 200. / base
        rows.append(row("%.1f A" % current, "%.0f %% arrives" % (kept * 100.), 'ok' if kept > .96 else 'bad'))
        if kept <= .96:
            break
        good = current
    if good is None:
        raise w.error("The feeder stalls at 0.8 A. Check for a jammed gear or a spool that does not turn")
    # the motors are rated 1.0 A; stay below that
    pick = min(.9, round(good * 1.35, 2))
    lanes = sorted(x for x in follow.lanes if x >= 0)
    changes = [change("All feeders" if x == lanes[0] else "Feeder %d" % x, 'tmc2209 mmu_stepper bt_feed_%d' % x, 'run_current',
                      w.value('tmc2209 mmu_stepper bt_feed_%d' % x, 'run_current'), pick, 'A', 2) for x in lanes]
    if (yield from w.confirm("Lowest current that worked: %.1f A." % good, changes[:1], rows, again=False)) != 'save':
        return None
    w.store(changes)
    for x in lanes:
        w.gcode("SET_TMC_CURRENT STEPPER=bt_feed_%d CURRENT=%.2f" % (x, pick))
    kept_new.append(True)
    return "%.2f A" % pick, rows


# what the eye sees -> (bt_follow attribute, config option, question, too slow, too fast, low, high, resolution, larger is faster)
WHEEL = {
    'power_fwd': ('p_fwd', 'power_forward', "Watch the spool while it feeds OUT, in the middle of the move.",
                  "Too slow: filament pulls tight", "Too fast: loose loops", .15, 1., .03, True),
    'kick': ('kick_fwd', 'kick_forward', "Watch the first half second of feeding OUT (full power to get the spool going).",
             "Starts too slowly, tugs", "Jumps ahead, loops", .05, 1., .04, True),
    'power_rew': ('p_rew', 'power_rewind', "Watch the spool while it winds IN, in the middle of the move.",
                  "Too slow: loops form", "Too fast: filament taut", .4, 1., .04, True),
    'lead_rew': ('lead_rew', 'lead_rewind', "Watch the START of winding in. The feeder pushes first, then the wheel starts.",
                 "Wheel starts too late: loops", "Wheel starts too early: tugs", .0, .8, .04, False),
    'early_rew': ('early_rew', 'early_stop_rewind', "Watch the END of winding in. The wheel stops a little before the feeder.",
                  "Stops too early: loops stay", "Stops too late: tugs", .0, .8, .04, False),
    'nudge': ('assist_s', 'assist_time', "The wheel now gives a short push every few cm, as during a print.",
              "Too weak: filament pulls tight", "Too strong: loops build up", .01, .3, .01, True),
}
WHEEL_CLIP = {'power_rew': 'wheels_in', 'lead_rew': 'wheels_in', 'early_rew': 'wheels_in'}     # the others feed out


@wizard('wheels', "Spool wheels", 'BoxTurtle', "Watch the spool and say too slow, good or too fast. The wheels have no sensor.", 8)
def wheels(w):
    ready(w)
    follow = w.need('bt_follow', "The BoxTurtle")
    gate = yield from pick_gate(w, "Which lane? Use a half-full spool: one setting serves all lanes.", feeder=True)
    lane = follow.lanes[gate]
    if follow.lengths.get(lane, 0.) < 600. or not follow.exit_state(lane):
        raise w.error("Gate %d must be parked at the ERCF with a known tube length. Run MMU_PRELOAD GATE=%d first" % (gate, gate))
    follow, n = follower(w, gate)
    start = {a[0]: getattr(follow, a[0]) for a in WHEEL.values()}
    final = dict(start)

    def cycle(value=None):
        w.say("Winding in 400 mm, then feeding out 400 mm")
        feed(w, follow, -400., follow.feed_speed)
        w.pause(1.5)
        feed(w, follow, 400., follow.feed_speed)

    def printing(value=None):
        w.say("Feeding slowly with pushes, then winding in")
        for _ in range(8):
            feed(w, follow, follow.assist_mm, 15., wheel=False)
            follow._nudge(n, w.toolhead.get_last_move_time())
        w.toolhead.wait_moves()

    def attempt(key):
        def run(value):
            setattr(follow, WHEEL[key][0], value)
            if key != 'nudge':
                return cycle()
            feed(w, follow, -8 * follow.assist_mm, follow.feed_speed)
            w.pause(1.)
            printing()
        return run
    yield w.ask("Open the BoxTurtle so you can see the spool of gate %d. It will wind in and feed out 40 cm at a time." % gate,
                [button('ok', "Start", 'primary')])
    # the tip has moved a little by the end; let the normal preload park it again, with the settings that stay
    w.on_exit("MMU_PRELOAD GATE=%d" % gate)
    w.on_exit(lambda: [setattr(follow, k, v) for k, v in final.items()])
    cycle()
    while True:
        changes = [change(o.replace('_', ' '), 'bt_follow', o, start[a], getattr(follow, a), 's' if a not in ('p_fwd', 'p_rew') else '', 3)
                   for a, o in ((v[0], v[1]) for v in WHEEL.values()) if abs(getattr(follow, a) - start[a]) > 1e-6]
        reply = yield w.ask("What should be adjusted?", [
            button('power_fwd', "Feeding out: speed"), button('kick', "Feeding out: start"),
            button('power_rew', "Winding in: speed"), button('lead_rew', "Winding in: start"),
            button('early_rew', "Winding in: end"), button('nudge', "Pushes while printing"),
            button('show', "Show me again"), button('done', "All good" + (", save" if changes else ''), 'primary')], w.rows_for(changes))
        if reply == 'show':
            cycle()
            continue
        if reply == 'done':
            break
        attr, option, text, slow, fast, low, high, res, larger = WHEEL[reply]
        before = getattr(follow, attr)
        value = yield from w.bisect(attempt(reply), low, high, before, text, slow, "Good", fast, res,
                                    '' if attr in ('p_fwd', 'p_rew') else 's', 2, invert=not larger,
                                                clip=(WHEEL_CLIP.get(reply, 'wheels_out')))
        setattr(follow, attr, before if value is None else value)
    if changes:
        w.store(changes)
        final.update({a: getattr(follow, a) for a in final})
    return "%d settings changed" % len(changes), w.rows_for(changes)


SETUP = [selector, selector_speed, servo, gear, encoder, gates, bowden, mmu_speed, lane_switches, feeder, feeder_current, wheels, residual]
