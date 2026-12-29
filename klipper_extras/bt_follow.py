# BoxTurtle lane feeders and spool wheels that follow a Happy Hare v4 (ERCF) gear drive.
#
# One feeder per gate. While enabled, the selected gate's feeder is attached to whatever drives the filament:
#   gear moves (load/unload, with or without the extruder)  -> feeder shares the gear's motion queue
#   gear synced to the extruder (printing)                  -> feeder is synced to the same extruder
#   extruder only                                           -> feeder detached
# The wheel leads the filament on long feeds, trails it on rewinds, and is nudged every few mm while printing.
#
# Assisted load: MMU_PRELOAD (which Happy Hare runs when a gate's entry switch closes) first has the feeder grip the
# new filament and push it down the tube to the ERCF encoder, servo up. Happy Hare then homes and parks it as usual.
#
# Assisted unload: MMU_EJECT GATE=n rewinds a parked lane out of the tube with the feeder and spool wheel, servo up, until
# the switch after the feeder opens. Never pull a loaded lane by hand: that back-drives the feeder.
#
# Lane distance: feeder switch to ERCF encoder. It is a property of the tube, so it is measured on the first loads and then kept.
# Every later load and unload is compared with it: a small or large difference is reported and remembered, and three in a row the
# same way ask for a calibration (Printer guard). BT_LANES shows them.
#
# Wraps MmuDrive.sync_mode(), MmuDrive.move() and the controller's _preload_gate() and _eject_from_gate() on the
# instance; Happy Hare itself is not modified.
import logging

# values from extras/mmu/mmu_constants.py are imported at connect so a Happy Hare change fails loudly


class BtFollow:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        # feeder number for each gate, -1 = no usable feeder
        self.lanes = config.getintlist('lanes')
        self.enabled = config.getboolean('enabled', False)
        self.p_fwd = config.getfloat('power_forward', 0.30, minval=0., maxval=1.)
        self.p_rew = config.getfloat('power_rewind', 1.0, minval=0., maxval=1.)
        self.lead_fwd = config.getfloat('lead_forward', 0.20, minval=0.)
        self.kick_fwd = config.getfloat('kick_forward', 0.35, minval=0.)
        self.lead_rew = config.getfloat('lead_rewind', 0.25, minval=0.)
        self.early_rew = config.getfloat('early_stop_rewind', 0.20, minval=0.)
        self.short = config.getfloat('short_move', 300., above=0.)
        self.kick_short = config.getfloat('kick_short', 0.08, minval=0.)
        self.assist_mm = config.getfloat('assist_distance', 30., above=0.)
        self.assist_s = config.getfloat('assist_time', 0.06, minval=0.)
        # assisted load
        self.pickup_speed = config.getfloat('pickup_speed', 8., above=0.)
        self.pickup_max = config.getfloat('pickup_distance_max', 240., above=0.)
        self.feed_speed = config.getfloat('feed_speed', 100., above=0.)
        self.feed_max = config.getfloat('feed_distance_max', 1500., above=0.)
        self.load_back = config.getfloat('load_retract', 30., above=0.)
        # rewind after the switch opens, so the tip is out of the gears: at least this, then until the entry switch opens
        self.unload_clear = config.getfloat('unload_clear', 40., minval=0.)
        self.opened, self.closed_at = {}, {}      # entry switch history by gate, see _watch_entries
        self.lengths = {}         # feeder number -> mm from its switch to the ERCF encoder, see _measured
        self.readings = {}        # feeder number -> {'load': [...], 'unload': [...]}, mm more or less than that, newest last
        self.minor = config.getfloat('deviation_minor', 15., above=0.)       # readings repeat within about 10 mm
        self.major = config.getfloat('deviation_major', 50., above=self.minor)
        # optional: the switch just after each feeder's gears, by feeder number. High = filament.
        self.exit_pins = config.getlist('exit_switch_pins', None)
        self.exits = {}
        if self.exit_pins:
            buttons = self.printer.load_object(config, 'buttons')
            for i, pin in enumerate(self.exit_pins):
                buttons.register_buttons([pin], lambda et, state, i=i: self.exits.__setitem__(i, bool(state)))
        self.attached = None      # feeder number
        self.how = None           # 'gear' or 'extruder'
        self.mark = None
        self.assists = 0
        self.drive = None
        self.printer.register_event_handler('klippy:ready', self._ready)
        self.printer.register_event_handler('mmu:gate_selected', self._gate_selected)
        self.gcode.register_command('BT_FOLLOW', self.cmd_BT_FOLLOW, desc=self.cmd_help)
        self.gcode.register_command('BT_LANES', self.cmd_BT_LANES, desc=self.cmd_BT_LANES_help)

    def _ready(self):
        from .mmu import mmu_constants as c
        self.c = c
        self.toolhead = self.printer.lookup_object('toolhead')
        self.mmu = self.printer.lookup_object('mmu')
        self.drive = drive = self.mmu.drive(0)
        self.gear = drive.mmu_gear_stepper
        self._sync_mode, self._move = drive.sync_mode, drive.move
        drive.sync_mode, drive.move = self.sync_mode, self.move
        self._preload = self.mmu._preload_gate
        self.mmu._preload_gate = self.preload_gate
        self._eject = self.mmu._eject_from_gate
        self.mmu._eject_from_gate = self.eject_gate
        self.variables = self.printer.lookup_object('save_variables', None)
        if self.variables is not None:
            for i in range(12):
                v = self.variables.allVariables.get('bt_lane_length_%d' % i)
                if v:
                    self.lengths[i] = float(v)
                self.readings[i] = {k: [float(x) for x in self.variables.allVariables.get('bt_lane_%s_%d' % (k, i)) or []]
                                    for k in ('load', 'unload')}
        self.reactor.register_timer(self._assist, self.reactor.monotonic() + 1.)

    # ---- feeder attachment -------------------------------------------------
    def _feeder(self, n):
        return self.printer.lookup_object('mmu_stepper bt_feed_%d' % n)

    def _lane(self):
        g = self.mmu.gate_selected
        return self.lanes[g] if 0 <= g < len(self.lanes) and self.lanes[g] >= 0 else None

    def _detach(self, off=True):
        if self.attached is None:
            return
        n, self.attached, self.how, self.mark = self.attached, None, None, None
        f = self._feeder(n)
        f.switch_to_manual_mode()
        if off:
            f.do_enable(False)

    def _attach(self):
        mode = self.drive.get_sync_mode()
        n = self._lane() if self.enabled else None
        how = None
        if n is not None:
            if mode in (self.c.DRIVE_UNSYNCED, self.c.DRIVE_EXTRUDER_SYNCED_TO_GEAR):
                how = 'gear'
            elif mode == self.c.DRIVE_GEAR_SYNCED_TO_EXTRUDER:
                how = 'extruder'
        if how is None:
            self._detach()
            return
        if (self.attached, self.how) == (n, how):
            return
        self._detach(off=self.attached != n)
        f = self._feeder(n)
        if how == 'gear':
            f.switch_to_manual_mode()
            f.sync_to_manual_stepper(self.gear.get_name())
        else:
            f.switch_to_extruder_mode()
            f.sync_to_extruder(self.drive.mmu_extruder_stepper.get_name())
        self.attached, self.how, self.mark = n, how, None

    def _gate_selected(self, gate, prev_gate):
        if self.drive is not None:
            self._attach()

    def sync_mode(self, mode):
        if mode != self.drive._sync_mode:
            # a follower must leave the gear's queue before the gear changes mode
            self._detach(off=False)
        res = self._sync_mode(mode)
        self._attach()
        return res

    # ---- wheel -------------------------------------------------------------
    def _pin(self, n, what, t, v):
        self.printer.lookup_object('pwm_tool bt_wheel_%d_%s' % (n, what))._set_pin(t, v)

    def _wheel(self, n, t, fwd, power):
        self._pin(n, 'rewind' if fwd else 'forward', t, 0.)
        self._pin(n, 'forward' if fwd else 'rewind', t, power)
        self._pin(n, 'enable', t, 1. if power else 0.)

    def _wheel_off(self, n, t):
        for w in ('enable', 'forward', 'rewind'):
            self._pin(n, w, t, 0.)

    def move(self, dist, speed, accel, homing_move=0, endstop_name="default"):
        n = self.attached if self.how == 'gear' else None
        if n is None:
            return self._move(dist, speed, accel, homing_move=homing_move, endstop_name=endstop_name)
        d = abs(dist)
        if accel <= 0.:
            secs = d / speed
        elif d * accel >= speed * speed:
            secs = d / speed + speed / accel
        else:
            secs = 2. * (d / accel) ** .5
        t = self.toolhead.get_last_move_time()
        if dist > 0. and d >= 20.:
            self._wheel(n, t, True, 1.)
            if d >= self.short:
                self._pin(n, 'forward', t + self.kick_fwd, self.p_fwd)
                self.toolhead.dwell(self.lead_fwd)
            else:
                self._pin(n, 'forward', t + self.kick_short, self.p_fwd)
                if not homing_move:
                    self._wheel_off(n, t + max(secs / 2., self.kick_short))
        elif dist < 0. and secs > self.lead_rew + self.early_rew + .1:
            self._wheel(n, t + self.lead_rew, False, self.p_rew)
            if not homing_move:
                self._wheel_off(n, t + secs - self.early_rew)
        try:
            return self._move(dist, speed, accel, homing_move=homing_move, endstop_name=endstop_name)
        finally:
            self._wheel_off(n, self.toolhead.get_last_move_time())

    def _nudge(self, n, t):
        self._wheel(n, t, True, 1.)
        self._wheel_off(n, t + self.assist_s)

    def _assist(self, eventtime):
        n = self.attached
        if n is not None and self.how == 'extruder':
            s = self.gear.stepper
            pos = s.get_mcu_position() * s.get_step_dist()
            if self.mark is None or pos < self.mark - 50.:
                self.mark = pos
            elif pos - self.mark >= self.assist_mm:
                self.mark = pos
                # Schedule from the end of the queued motion, like SET_PIN does. A time based on the MCU clock can
                # fall before steps that were already flushed, and the late message shuts the MCU down
                # ("Timer too close").
                self.toolhead.register_lookahead_callback(lambda pt, n=n: self._nudge(n, pt))
                self.assists += 1
        try:
            self._watch_entries(eventtime)
        except Exception:
            logging.exception("bt_follow: entry switch check failed")
        return eventtime + .25

    # ---- assisted load -----------------------------------------------------
    def exit_state(self, n):
        # True/False = filament at the switch after the feeder, None = no switch configured
        return self.exits.get(n, False) if self.exit_pins else None

    def _step(self, mover, dist, speed):
        # one feeder move with the ERCF servo up; returns what the ERCF encoder saw
        start = self.mmu.get_encoder_distance(dwell=True)
        mover(dist, speed, 400.)
        seen = self.mmu.get_encoder_distance(dwell=True) - start
        self.mmu.log_debug("bt_follow: fed %.1f at %.0f mm/s, encoder saw %.1f" % (dist, speed, seen))
        return seen

    def _feed_to_gate(self, n):
        # Returns None when the tip is just behind the encoder, else the reason it is not
        gate = self.mmu.gate_selected
        def gone():
            return self.mmu.sensor_manager.check_gate_sensor(self.c.SENSOR_ENTRY_PREFIX, gate) is False
        self.mmu.selector().filament_release()
        seen = 0.
        gripped = self.exit_state(n) is False
        if not self.exit_state(n):
            # slow and without the wheel, until the gears have the tip. No switch: a fixed distance
            limit = self.pickup_max if self.exit_pins else min(60., self.pickup_max)
            fed = 0.
            while not self.exit_state(n) and seen < 6. and fed < limit:
                if gone():
                    return "it was pulled out again"
                seen = self._step(self._move, 10., self.pickup_speed)
                fed += 10.
            if self.exit_pins and not self.exit_state(n) and seen < 6.:
                return "the feeder did not grip it within %.0f mm" % fed
        self._rescale(n)
        fed, known = 0., self.lengths.get(n) if gripped else None
        limit = min(self.feed_max, known + 300.) if known else self.feed_max
        while seen < 6.:
            if gone():
                return "it was pulled out again"
            if fed >= limit:
                return "it did not reach the ERCF after %.0f mm%s" % (
                    fed, ", the lane is %.0f mm long. It slips or something blocks the tube" % known if known else "")
            if known and not fed and known > 160.:
                d = known - 60.                     # one move to just short of the encoder, then small steps
            else:
                d = 20. if known and fed < known + 60. else 100.
            seen = self._step(self.move, d, self.feed_speed)
            fed += d
        if gripped:
            self._measured(n, fed - seen, 'load')
        # back behind the encoder, so Happy Hare's own preload can home to it
        self._step(self.move, -(seen + self.load_back), self.feed_speed)
        return None

    def _busy(self):
        return self.gcode.get_mutex().test()

    def _send_insert(self, gate):
        self.reactor.register_callback(lambda et: self.gcode.run_script(
            "__MMU_SENSOR_INSERT SENSOR=%s_%d GATE=%d EVENTTIME=%.3f" % (self.c.SENSOR_ENTRY_PREFIX, gate, gate, et)))

    def _watch_entries(self, now):
        # Happy Hare drops switch events for 0.5 s after each one, so filament pulled out and pushed straight back in
        # is never reported. If a switch opened, has been closed for 1.5 s and the gate is still marked empty, report it.
        mmu = self.mmu
        if not mmu.is_enabled:
            return
        for gate, n in enumerate(self.lanes):
            state = mmu.sensor_manager.check_gate_sensor(self.c.SENSOR_ENTRY_PREFIX, gate)
            if n < 0 or state is None:
                continue
            if not state:
                self.opened[gate] = True
                self.closed_at.pop(gate, None)
            elif self.opened.get(gate):
                if mmu.gate_status[gate] != self.c.GATE_EMPTY:
                    self.opened[gate] = False      # reported normally
                elif self._busy() or mmu.action != self.c.ACTION_IDLE:
                    self.closed_at.pop(gate, None)
                elif now - self.closed_at.setdefault(gate, now) >= 1.5:
                    self.opened[gate] = False
                    self._send_insert(gate)

    # ---- lane distance -----------------------------------------------------
    def _save(self, name, value):
        if self.variables is not None:
            self.gcode.run_script_from_command("SAVE_VARIABLE VARIABLE=%s VALUE=%s" % (name, value))

    def _rotation(self, n):
        return self._feeder(n).stepper.get_rotation_distance()[0]

    def _save_length(self, n, mm):
        self.lengths[n] = mm
        self._save('bt_lane_length_%d' % n, '%.0f' % mm)
        self._save('bt_lane_rotation_%d' % n, '%.4f' % self._rotation(n))

    def _save_readings(self, n):
        for kind, values in self.readings[n].items():
            self._save('bt_lane_%s_%d' % (kind, n), '[%s]' % ','.join('%.0f' % v for v in values))

    def _rescale(self, n):
        # The distance is in feeder mm. A newly calibrated feeder counts the same tube differently, and old readings say nothing
        if self.variables is None or not self.lengths.get(n):
            return
        old, new = float(self.variables.allVariables.get('bt_lane_rotation_%d' % n) or 0.), self._rotation(n)
        if not old or abs(old - new) > .001:
            self._save_length(n, self.lengths[n] * new / old if old else self.lengths[n])
            if old:
                self.readings[n] = {'load': [], 'unload': []}
                self._save_readings(n)

    def _measured(self, n, mm, kind, coarse=False):
        if mm <= 100.:
            return
        log, known = self.readings.setdefault(n, {'load': [], 'unload': []}), self.lengths.get(n)
        if not known:
            self._save_length(n, mm)
            self.mmu.log_always("Gate %d: BoxTurtle to ERCF is %.0f mm, saved" % (self.mmu.gate_selected, mm))
            if coarse:
                return
            known = mm
        elif mm < known - 1. and sum(map(len, log.values())) < 3:
            # Still settling. Slip only ever makes the tube look longer, so the shortest of the first readings is the best one
            for values in log.values():
                values[:] = [v + known - mm for v in values]
            self._save_length(n, mm)
            known = mm
        off = mm - known
        log[kind] = (log[kind] + [round(off)])[-10:]
        self._save_readings(n)
        if abs(off) > self.minor:
            large = abs(off) > self.major
            (self.mmu.log_warning if large else self.mmu.log_always)(
                "Gate %d: this %s took %.0f mm, %.0f mm %s than the lane's %.0f mm (%s difference)"
                % (self.mmu.gate_selected, kind, mm, abs(off), "more" if off > 0. else "less", known, "large" if large else "small"))

    def drift(self, gate):
        """(kind, mm) if the last three loads or unloads of a gate were all off the same way, else None."""
        log = self.readings.get(self.lanes[gate]) or {}
        for kind in ('load', 'unload'):
            last = (log.get(kind) or [])[-3:]
            if len(last) == 3 and (min(last) > self.minor or max(last) < -self.minor):
                return kind, sum(last) / 3.
        return None

    cmd_BT_LANES_help = "BoxTurtle to ERCF distance of each lane and how far the last runs were off. GATE= with RESET=1 or LENGTH="

    def cmd_BT_LANES(self, gcmd):
        gate = gcmd.get_int('GATE', None, minval=0, maxval=len(self.lanes) - 1)
        reset, length = gcmd.get_int('RESET', 0), gcmd.get_float('LENGTH', None, minval=100., maxval=self.feed_max)
        if reset or length is not None:
            n = self.lanes[gate] if gate is not None else -1
            if n < 0:
                raise gcmd.error("BT_LANES: name a GATE that has a feeder")
            self.readings[n] = {'load': [], 'unload': []}
            self._save_readings(n)
            if length is not None:
                self._save_length(n, length)
            else:
                self.lengths.pop(n, None)
                self._save('bt_lane_length_%d' % n, 0)
        rows = []
        for g, n in enumerate(self.lanes):
            if n < 0 or gate not in (None, g):
                continue
            log = self.readings.get(n) or {}
            runs = ["%ss %s" % (k, ' '.join('%+.0f' % v for v in log[k])) for k in ('load', 'unload') if log.get(k)]
            rows.append("Gate %d: %s" % (g, "%.0f mm%s" % (self.lengths[n], ''.join("; " + r for r in runs)) if self.lengths.get(n)
                                         else "not measured yet, the next load does it"))
        gcmd.respond_info("BoxTurtle to ERCF distance, and mm more or less in the last runs:\n" + '\n'.join(rows))

    def _at_entry(self, gate):
        return self.mmu.sensor_manager.check_gate_sensor(self.c.SENSOR_ENTRY_PREFIX, gate) is True

    def _pulse_rewind(self, n):
        t = self.toolhead.get_last_move_time()
        self._wheel(n, t, False, self.p_rew)
        self._wheel_off(n, t + .3)

    def _rewind_from_gate(self, n):
        # Returns None when the tip is out of the feeder, else the reason it is not
        mmu, gate = self.mmu, self.mmu.gate_selected
        def clear():
            return (self.exit_state(n) is False
                    or mmu.sensor_manager.check_gate_sensor(self.c.SENSOR_ENTRY_PREFIX, gate) is False)
        # in the tube with a trustworthy position; not a tip already between the two switches
        parked = mmu.gate_status[gate] >= 1 and self.exit_state(n)
        park = abs(mmu.mmu_unit().p.gate_preload_parking_distance)
        mmu.selector().filament_release()
        self._rescale(n)
        done, creep = 0., 0
        known = self.lengths.get(n)
        if parked and known:
            # one long move to just short of the switch, the rest in small steps
            done = max(0., known - park - 60.)
            if done:
                self._step(self.move, -done, self.feed_speed)
            creep = 20
        while not clear():
            if done >= self.feed_max:
                return "the switch after the feeder is still closed after %.0f mm" % done
            d, creep = (10. if creep > 0 else 50.), creep - 1
            self._step(self.move, -d, self.feed_speed)
            done += d
        if parked and self.exit_state(n) is False:
            self._measured(n, done + park, 'unload', coarse=not known)
        self._step(self._move, -self.unload_clear, 30.)
        # the gears have let go by now, only the spool can draw the end past the entry switch
        for _ in range(5):
            if not self._at_entry(gate):
                break
            self._pulse_rewind(n)
            self._step(self._move, -20., 30.)
        return None

    def eject_gate(self):
        n = self.attached if self.how == 'gear' else None
        mmu, gate = self.mmu, self.mmu.gate_selected
        if (n is None or mmu.is_in_print() or self.exit_state(n) is None
                or mmu.sensor_manager.check_gate_sensor(self.c.SENSOR_ENTRY_PREFIX, gate) is False):
            return self._eject()
        try:
            mmu.log_always("Rewinding gate %d onto its spool..." % gate)
            with mmu.wrap_suspend_filament_monitoring(), mmu.wrap_suspend_insert_events():
                problem = self._rewind_from_gate(n)
            if problem:
                mmu.gate_maps.set_gate_status(gate, self.c.GATE_UNKNOWN)
                mmu.log_warning("Gate %d: rewind stopped, %s. Do not pull the filament by hand" % (gate, problem))
                return
            mmu.gate_maps.reset_gate(gate)
            self.opened[gate] = False      # lifting the filament out must not count as an insert
            if self._at_entry(gate):
                mmu.log_always("Gate %d is out of the feeder but still at the entry switch, pull it gently" % gate)
            else:
                mmu.log_always("Gate %d is out of the feeder, the filament can be removed" % gate)
        finally:
            self._feeder(n).do_enable(False)

    def preload_gate(self, pending=None):
        n = self.attached if self.how == 'gear' else None
        if n is None:
            return self._preload(pending=pending)
        mmu, gate = self.mmu, self.mmu.gate_selected
        try:
            mmu.log_always("Feeding gate %d from the BoxTurtle..." % gate)
            with mmu.wrap_suspend_filament_monitoring(), mmu.wrap_suspend_insert_events():
                problem = self._feed_to_gate(n)
            if problem:
                mmu.gate_maps.set_gate_status(gate, self.c.GATE_UNKNOWN)
                mmu.log_warning("Gate %d: filament not loaded, %s. Fix it, then MMU_PRELOAD GATE=%d"
                                % (gate, problem, gate))
                return
            return self._preload(pending=pending)
        finally:
            # let go, so filament can be pushed in or pulled out by hand; the next move turns it back on
            self._feeder(n).do_enable(False)

    # ---- commands ----------------------------------------------------------
    cmd_help = ("BoxTurtle feeders follow the MMU gear: ENABLE=0|1 ASSIST_TIME= ASSIST_DISTANCE= POWER_FORWARD= POWER_REWIND= "
                "KICK_FORWARD= LEAD_REWIND= EARLY_STOP_REWIND= (until restart; the wheels wizard saves them)")

    def cmd_BT_FOLLOW(self, gcmd):
        self.assist_s = gcmd.get_float('ASSIST_TIME', self.assist_s, minval=0., maxval=.5)
        self.assist_mm = gcmd.get_float('ASSIST_DISTANCE', self.assist_mm, minval=5.)
        self.p_fwd = gcmd.get_float('POWER_FORWARD', self.p_fwd, minval=0., maxval=1.)
        self.p_rew = gcmd.get_float('POWER_REWIND', self.p_rew, minval=0., maxval=1.)
        self.kick_fwd = gcmd.get_float('KICK_FORWARD', self.kick_fwd, minval=0., maxval=2.)
        self.lead_rew = gcmd.get_float('LEAD_REWIND', self.lead_rew, minval=0., maxval=2.)
        self.early_rew = gcmd.get_float('EARLY_STOP_REWIND', self.early_rew, minval=0., maxval=2.)
        en = gcmd.get_int('ENABLE', None, minval=0, maxval=1)
        if en is not None:
            self.enabled = bool(en)
            self._attach()
        gcmd.respond_info("bt_follow: %s" % self.get_status(0))

    def get_status(self, eventtime):
        return {'enabled': self.enabled, 'lane': self.attached, 'follows': self.how, 'assists': self.assists,
                'assist_time': self.assist_s, 'assist_distance': self.assist_mm,
                'power_forward': self.p_fwd, 'power_rewind': self.p_rew, 'kick_forward': self.kick_fwd,
                'lead_rewind': self.lead_rew, 'early_stop_rewind': self.early_rew,
                'lane_lengths': dict(self.lengths), 'lane_readings': {n: dict(v) for n, v in self.readings.items()},
                'exit_switches': [self.exit_state(i) for i in range(len(self.exit_pins or ()))]}


def load_config(config):
    return BtFollow(config)
