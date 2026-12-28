# BoxTurtle lane feeders and spool wheels that follow a Happy Hare v4 (ERCF) gear drive.
#
# One feeder per gate. While enabled, the selected gate's feeder is attached to whatever drives the filament:
#   gear moves (load/unload, with or without the extruder)  -> feeder shares the gear's motion queue
#   gear synced to the extruder (printing)                  -> feeder is synced to the same extruder
#   extruder only                                           -> feeder detached
# The wheel leads the filament on long feeds, trails it on rewinds, and is nudged every few mm while printing.
#
# Wraps MmuDrive.sync_mode() and MmuDrive.move() on the instance; Happy Hare itself is not modified.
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
        self.attached = None      # feeder number
        self.how = None           # 'gear' or 'extruder'
        self.mark = None
        self.assists = 0
        self.drive = None
        self.printer.register_event_handler('klippy:ready', self._ready)
        self.printer.register_event_handler('mmu:gate_selected', self._gate_selected)
        self.gcode.register_command('BT_FOLLOW', self.cmd_BT_FOLLOW, desc=self.cmd_help)

    def _ready(self):
        from .mmu import mmu_constants as c
        self.c = c
        self.toolhead = self.printer.lookup_object('toolhead')
        self.mmu = self.printer.lookup_object('mmu')
        self.drive = drive = self.mmu.drive(0)
        self.gear = drive.mmu_gear_stepper
        self._sync_mode, self._move = drive.sync_mode, drive.move
        drive.sync_mode, drive.move = self.sync_mode, self.move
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
        return eventtime + .25

    # ---- commands ----------------------------------------------------------
    cmd_help = "BoxTurtle feeders follow the MMU gear: ENABLE=0|1 ASSIST_TIME= ASSIST_DISTANCE= POWER_FORWARD= POWER_REWIND="

    def cmd_BT_FOLLOW(self, gcmd):
        self.assist_s = gcmd.get_float('ASSIST_TIME', self.assist_s, minval=0., maxval=.5)
        self.assist_mm = gcmd.get_float('ASSIST_DISTANCE', self.assist_mm, minval=5.)
        self.p_fwd = gcmd.get_float('POWER_FORWARD', self.p_fwd, minval=0., maxval=1.)
        self.p_rew = gcmd.get_float('POWER_REWIND', self.p_rew, minval=0., maxval=1.)
        en = gcmd.get_int('ENABLE', None, minval=0, maxval=1)
        if en is not None:
            self.enabled = bool(en)
            self._attach()
        gcmd.respond_info("bt_follow: %s" % self.get_status(0))

    def get_status(self, eventtime):
        return {'enabled': self.enabled, 'lane': self.attached, 'follows': self.how, 'assists': self.assists,
                'assist_time': self.assist_s, 'assist_distance': self.assist_mm,
                'power_forward': self.p_fwd, 'power_rewind': self.p_rew}


def load_config(config):
    return BtFollow(config)
