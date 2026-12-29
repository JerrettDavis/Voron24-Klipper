"""Simulated-lane tests for bt_follow assisted loading: python -m unittest tools/test_bt_follow_load.py"""
import ast, contextlib, os, sys, types, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'klipper_extras'))
import bt_follow

ENCODER = 0.  # tip position is measured from the encoder, negative = upstream


class Lane:
    """Fake mmu + feeder. The tip only moves once pushed onto the gears (grip_after mm of feeder travel)."""
    def __init__(self, tip, grip_after=0., stuck_at=None, exit_at=-900., pull_out_after=None):
        self.tip, self.grip_after, self.stuck_at, self.exit_at = tip, grip_after, stuck_at, exit_at
        self.pull_out_after = pull_out_after
        self.enc = self.travel = 0.
        self.slip = 0.
        self.gears_at = None    # going back past this, only the spool can pull the filament
        self.pulse_pulls = 0.
        self.entry_at = None  # tip position where the entry switch opens
        self.log, self.native, self.status, self.moves = [], 0, None, []
        self.servo = 'down'
        self.sensor_manager = types.SimpleNamespace(check_gate_sensor=lambda name, g: self.entry())
        self.gate_maps = types.SimpleNamespace(set_gate_status=lambda g, s: setattr(self, 'status', s),
                                               reset_gate=lambda g: setattr(self, 'reset', True))
        self.gate_selected, self.printing, self.reset, self.saved = 0, False, False, {}

    def entry(self):
        if self.entry_at is not None:
            return self.tip > self.entry_at
        return self.pull_out_after is None or self.travel < self.pull_out_after

    gate_status = [1]

    def mmu_unit(self):
        return types.SimpleNamespace(p=types.SimpleNamespace(gate_preload_parking_distance=-16.))

    def is_in_print(self):
        return self.printing

    def selector(self):
        return types.SimpleNamespace(filament_release=lambda: setattr(self, 'servo', 'up'))

    @contextlib.contextmanager
    def wrap_suspend_insert_events(self):
        yield

    @contextlib.contextmanager
    def wrap_suspend_filament_monitoring(self):
        yield

    def get_encoder_distance(self, dwell=False):
        return self.enc

    def log_always(self, m): self.log.append(m)
    log_warning = log_debug = log_always

    def move(self, d, speed, accel, **kw):
        assert self.servo == 'up'
        self.moves.append((d, speed))
        self.travel += abs(d)
        if self.slip and d < 0:
            d *= 1. - self.slip
        if d > 0 and self.grip_after > 0:
            slip = min(d, self.grip_after)
            self.grip_after -= slip
            d -= slip
        new = self.tip + d
        if self.gears_at is not None and d < 0:
            new = max(new, min(self.tip, self.gears_at))
        if self.stuck_at is not None:
            new = min(new, self.stuck_at)
        self.enc += abs(max(new, ENCODER) - max(self.tip, ENCODER))
        self.tip = new
        return d, False


def make(lane, exit_switch=True):
    b = bt_follow.BtFollow.__new__(bt_follow.BtFollow)
    b.mmu, b.enabled, b.how, b.attached, b.lanes = lane, True, 'gear', 0, [0]
    b.c = types.SimpleNamespace(SENSOR_ENTRY_PREFIX='mmu_entry', GATE_UNKNOWN=-1)
    b.exit_pins = exit_switch
    b.exit_state = lambda n: (lane.tip > lane.exit_at) if exit_switch else None
    b.move = b._move = lane.move
    b.pickup_speed, b.pickup_max, b.feed_speed, b.feed_max, b.load_back = 8., 240., 100., 1500., 30.
    lane.motor = True
    b._feeder = lambda n: types.SimpleNamespace(
        do_enable=lambda on: setattr(lane, 'motor', on), stepper=types.SimpleNamespace(get_rotation_distance=lambda: (lane.rotation, 200)))
    b.lengths, b.readings, b.opened, b.closed_at = {}, {}, {}, {}
    b.minor, b.major, lane.rotation = 15., 50., 20.
    b.variables = types.SimpleNamespace(allVariables=lane.saved)
    b._save = lambda name, value: lane.saved.__setitem__(name, ast.literal_eval(str(value)))
    lane.pulses = 0
    def pulse(n):
        lane.pulses += 1
        lane.tip -= lane.pulse_pulls
    b._pulse_rewind = pulse
    b.unload_clear = 40.
    lane.native_eject = 0
    b._eject = lambda: setattr(lane, 'native_eject', lane.native_eject + 1)
    b._preload = lambda pending=None: setattr(lane, 'native', lane.native + 1)
    return b


class T(unittest.TestCase):
    def test_fresh_insert_is_gripped_slowly_then_fed_to_just_behind_the_encoder(self):
        l = Lane(-930., grip_after=40.)
        make(l).preload_gate()
        self.assertEqual(l.native, 1)
        self.assertAlmostEqual(l.tip, -30., delta=1.)
        self.assertEqual(l.moves[0][1], 8.)
        self.assertFalse(l.motor)  # released, so the filament can be pulled by hand

    def test_exit_switch_already_made_skips_the_slow_pickup(self):
        l = Lane(-500.)
        make(l).preload_gate()
        self.assertEqual(l.native, 1)
        self.assertTrue(all(s == 100. for _, s in l.moves))

    def test_never_gripped_stops_after_pickup_max(self):
        l = Lane(-930., grip_after=1e9)
        make(l).preload_gate()
        self.assertEqual((l.native, l.status), (0, -1))
        self.assertLessEqual(l.travel, 240.)
        self.assertFalse(l.motor)

    def test_blocked_tube_stops_at_feed_max(self):
        l = Lane(-800., stuck_at=-300.)
        make(l).preload_gate()
        self.assertEqual((l.native, l.status), (0, -1))
        self.assertLessEqual(l.travel, 1600.)

    def test_filament_pulled_back_out_stops(self):
        l = Lane(-930., grip_after=1e9, pull_out_after=50.)
        make(l).preload_gate()
        self.assertEqual(l.native, 0)
        self.assertLessEqual(l.travel, 60.)

    def test_works_without_an_exit_switch(self):
        l = Lane(-930., grip_after=40.)
        make(l, exit_switch=False).preload_gate()
        self.assertEqual(l.native, 1)
        self.assertAlmostEqual(l.tip, -30., delta=1.)

    def test_already_parked_filament(self):
        l = Lane(-16.)
        make(l).preload_gate()
        self.assertEqual(l.native, 1)
        self.assertAlmostEqual(l.tip, -30., delta=1.)

    def test_gate_without_a_feeder_uses_the_plain_preload(self):
        l = Lane(-930.)
        b = make(l)
        b.how = b.attached = None
        b.preload_gate()
        self.assertEqual((l.native, l.travel), (1, 0.))

    # ---- unloading. The box exit switch is at -900, the tip is parked at -16
    def test_unload_without_a_known_length_stops_just_past_the_switch_and_learns_it(self):
        l = Lane(-16.)
        l.entry_at = -935.
        b = make(l)
        b.eject_gate()
        self.assertTrue(-900. - 100. <= l.tip <= -930.)
        self.assertTrue(l.reset)
        self.assertFalse(l.motor)
        self.assertAlmostEqual(b.lengths[0], 900., delta=60.)

    def test_unload_with_a_known_length_is_one_long_move_then_short_steps(self):
        l = Lane(-16.)
        l.entry_at = -935.
        b = make(l)
        b.lengths[0] = 900.
        b.eject_gate()
        self.assertLess(l.moves[0][0], -700.)
        self.assertTrue(all(m[0] >= -10. for m in l.moves[1:-1]))
        self.assertAlmostEqual(l.tip, -940., delta=11.)

    def test_unload_of_slipping_filament_keeps_going_until_the_switch_opens(self):
        l = Lane(-16.)
        l.slip = .3
        b = make(l)
        b.lengths[0] = 900.
        b.eject_gate()
        self.assertLess(l.tip, -900.)
        self.assertTrue(l.reset)

    def test_unload_that_never_clears_the_switch_is_bounded_and_not_called_done(self):
        l = Lane(-16.)
        l.slip = 1.
        make(l).eject_gate()
        self.assertFalse(l.reset)
        self.assertEqual(l.status, -1)
        self.assertLessEqual(l.travel, 1600.)

    def test_unload_in_a_print_is_left_to_happy_hare(self):
        l = Lane(-16.)
        l.printing = True
        make(l).eject_gate()
        self.assertEqual((l.native_eject, l.travel), (1, 0.))

    def test_unload_with_no_filament_at_the_box_is_left_to_happy_hare(self):
        l = Lane(-16., pull_out_after=0.)
        make(l).eject_gate()
        self.assertEqual((l.native_eject, l.travel), (1, 0.))

    def test_known_distance_is_fed_in_one_move_with_little_overshoot(self):
        l = Lane(-930., grip_after=40.)
        b = make(l)
        b.lengths[0] = 900.
        b.preload_gate()
        fast = [d for d, s in l.moves if s == 100.]
        self.assertEqual(fast[0], 840.)
        self.assertEqual(set(fast[1:-1]), {20.})
        self.assertAlmostEqual(l.tip, -30., delta=1.)
        self.assertEqual(l.native, 1)

    def test_blocked_lane_stops_300_mm_past_its_distance(self):
        l = Lane(-930., grip_after=40., stuck_at=-300.)
        b = make(l)
        b.lengths[0] = 900.
        b.preload_gate()
        self.assertEqual((l.native, l.status), (0, -1))
        self.assertLessEqual(l.travel, 60. + 900. + 300. + 100.)   # grip, distance, margin, last step
        self.assertIn('the lane is 900 mm long', ' '.join(l.log))

    def test_distance_stays_once_three_runs_agree(self):
        b = make(Lane(-16.))
        for mm in (905., 900., 903.):
            b._measured(0, mm, 'load')
        self.assertEqual(b.lengths[0], 900.)
        b._measured(0, 870., 'load')
        self.assertEqual(b.lengths[0], 900.)
        self.assertEqual(b.mmu.saved['bt_lane_load_0'], [5, 0, 3, -30])
        self.assertIn('small difference', b.mmu.log[-1])
        b._measured(0, 980., 'unload')
        self.assertIn('large difference', b.mmu.log[-1])
        self.assertIsNone(b.drift(0))

    def test_three_runs_off_the_same_way_are_a_drift(self):
        b = make(Lane(-16.))
        b.lengths[0] = 900.
        for mm in (900., 901., 930., 925., 935.):
            b._measured(0, mm, 'load')
        self.assertEqual(b.drift(0), ('load', 30.))
        b._measured(0, 902., 'load')
        self.assertIsNone(b.drift(0))

    def test_only_ten_runs_are_kept(self):
        b = make(Lane(-16.))
        for i in range(25):
            b._measured(0, 900. + i % 3, 'unload')
        self.assertEqual(len(b.readings[0]['unload']), 10)

    def test_new_feeder_calibration_rescales_the_distance_and_forgets_old_runs(self):
        b = make(Lane(-16.))
        for mm in (900., 940., 940., 940.):
            b._measured(0, mm, 'load')
        b.mmu.rotation = 22.
        b._rescale(0)
        self.assertAlmostEqual(b.lengths[0], 990.)
        self.assertIsNone(b.drift(0))

    def test_command_shows_sets_and_forgets(self):
        b, said = make(Lane(-16.)), []
        b._measured(0, 900., 'load')
        def run(**p):
            get = lambda k, d=None, **kw: p.get(k, d)
            b.cmd_BT_LANES(types.SimpleNamespace(get_int=get, get_float=get, respond_info=said.append, error=ValueError))
            return said[-1]
        self.assertIn('Gate 0: 900 mm; loads +0', run())
        self.assertIn('Gate 0: 850 mm', run(GATE=0, LENGTH=850.))
        self.assertIn('not measured yet', run(GATE=0, RESET=1))
        self.assertRaises(ValueError, run, RESET=1)

    def test_load_learns_the_length(self):
        l = Lane(-930., grip_after=40.)
        b = make(l)
        b.preload_gate()
        self.assertAlmostEqual(b.lengths[0], 900., delta=11.)

    def test_unload_keeps_clearing_until_the_entry_switch_opens(self):
        l = Lane(-16.)
        l.entry_at = -985.
        make(l).eject_gate()
        self.assertTrue(-1010. <= l.tip <= -985.)

    def test_second_unload_with_the_tip_between_the_switches_does_not_rewind_the_whole_length(self):
        l = Lane(-950.)
        l.entry_at = -985.
        b = make(l)
        b.lengths[0] = 900.
        b.eject_gate()
        self.assertEqual(l.native_eject, 0)
        self.assertLessEqual(l.travel, 60.)
        self.assertEqual(b.lengths[0], 900.)

    def test_spool_wheel_pulls_the_end_out_once_the_gears_have_let_go(self):
        l = Lane(-16.)
        l.entry_at, l.gears_at, l.pulse_pulls = -935., -910., 20.
        make(l).eject_gate()
        self.assertEqual(l.pulses, 2)
        self.assertTrue(any("can be removed" in m for m in l.log))

    def test_end_left_in_the_entry_is_reported_as_such(self):
        l = Lane(-16.)
        l.entry_at, l.gears_at = -935., -910.
        make(l).eject_gate()
        self.assertEqual(l.pulses, 5)
        self.assertTrue(any("pull it gently" in m for m in l.log))
        self.assertFalse(any("can be removed" in m for m in l.log))

    # ---- inserts Happy Hare did not report
    def watch(self, samples, status=0, busy=False):
        l = Lane(-930.)
        b = make(l)
        l.gate_status, l.is_enabled, l.action = [status], True, 0
        sent, state = [], [None]
        l.sensor_manager = types.SimpleNamespace(check_gate_sensor=lambda name, g: state[0])
        b.c.ACTION_IDLE, b.c.GATE_EMPTY = 0, 0
        b.opened, b.closed_at = {}, {}
        b._busy = lambda: busy
        b._send_insert = sent.append
        for i, x in enumerate(samples):
            state[0] = x
            b._watch_entries(i * .25)
        return sent

    def test_missed_insert_is_sent_once(self):
        self.assertEqual(self.watch([True] * 4 + [False] + [True] * 30), [0])

    def test_filament_that_never_left_is_not_an_insert(self):
        self.assertEqual(self.watch([True] * 40), [])

    def test_insert_happy_hare_already_handled_is_left_alone(self):
        self.assertEqual(self.watch([False] + [True] * 30, status=-1), [])

    def test_brief_contact_is_not_an_insert(self):
        self.assertEqual(self.watch([False, True, True, False] * 8), [])

    def test_waits_while_gcode_is_running(self):
        self.assertEqual(self.watch([False] + [True] * 30, busy=True), [])


if __name__ == '__main__':
    unittest.main()
