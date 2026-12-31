# Remembers the last real Z height across restarts, so homing does not lift blindly into the top of the frame.
# It only ever removes or blocks a lift: it never relaxes the camera keep-out, and X/Y are never stored
# (the head gets pushed by hand).
import json
import logging
import os
import threading
import time

SYNCED = '/run/systemd/timesync/synchronized'   # the Pi has no battery clock: no sync, no trust in ages
CHECK = 2.0
HEARTBEAT = 30.0


class ZMemory:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.path = os.path.expanduser(config.get('path', '~/printer_data/z_memory.json'))
        self.max_age = config.getfloat('max_age', 600., above=0.)
        self.margin = config.getfloat('top_margin', 30., above=0.)
        self.synced_path = SYNCED
        self.z_max = None
        self.trusted = False
        self.probing = False
        self.lock = threading.Lock()
        self.z, self.stamp = self._load()
        self.printer.register_event_handler('klippy:ready', self._ready)
        self.printer.register_event_handler('homing:home_rails_end', self._homed)
        self.printer.register_event_handler('homing:homing_move_begin', self._move_begin)
        self.printer.register_event_handler('homing:homing_move_end', self._move_end)
        self.printer.register_event_handler('stepper_enable:motor_off', self._motor_off)
        self.printer.lookup_object('gcode').register_command(
            'Z_MEMORY_FORGET', self.cmd_FORGET,
            desc='Drop the remembered Z height, after checking there is room to lift')

    def _load(self):
        try:
            with open(self.path) as f:
                data = json.load(f)
            return float(data['z']), float(data['time'])
        except (OSError, ValueError, KeyError, TypeError):
            return None, 0.

    def _write(self, data):
        with self.lock:
            try:
                if data is None:
                    if os.path.exists(self.path):
                        os.remove(self.path)
                    return
                with open(self.path + '.tmp', 'w') as f:
                    json.dump(data, f)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(self.path + '.tmp', self.path)
            except OSError:
                logging.exception('z_memory: could not write %s', self.path)

    def _save(self, data):
        # off the reactor: a slow SD card must not stall a print
        threading.Thread(target=self._write, args=(data,)).start()

    def _near_top(self, z):
        return z is not None and self.z_max is not None and z > self.z_max - self.margin

    def _sample(self, eventtime, force=False):
        if not self.trusted or self.probing:
            return
        toolhead = self.printer.lookup_object('toolhead')
        if 'z' not in toolhead.get_status(eventtime)['homed_axes']:
            return
        report = self.printer.lookup_object('motion_report').get_status(eventtime)
        z, now = float(report['live_position'][2]), time.time()
        if force or self._near_top(z) != self._near_top(self.z) or now - self.stamp >= HEARTBEAT:
            self.z, self.stamp = z, now
            self._save({'z': z, 'time': now})

    def _timer(self, eventtime):
        self._sample(eventtime)
        return eventtime + CHECK

    def _ready(self):
        toolhead = self.printer.lookup_object('toolhead')
        self.z_max = toolhead.get_status(self.reactor.monotonic())['axis_maximum'][2]
        self.reactor.register_timer(self._timer, self.reactor.NOW)

    def _homed(self, homing_state, rails):
        # Only a real Z home counts: SET_KINEMATIC_POSITION fakes a position and sends no event
        if 2 in homing_state.get_axes():
            self.trusted = True
            self._sample(self.reactor.monotonic(), force=True)

    # Klipper homes Z with the probe without sending home_rails_end, so watch the probe moves themselves
    @staticmethod
    def _is_probe(hmove):
        return any(name == 'probe' for _, name in hmove.endstops)

    def _move_begin(self, hmove):
        # the position is made up while the probe is still looking for the bed
        if self._is_probe(hmove):
            self.probing = True

    def _move_end(self, hmove):
        if self._is_probe(hmove):
            self.probing = False
            self.trusted = True

    def _motor_off(self, *args):
        self._sample(self.reactor.monotonic(), force=True)
        self.trusted = False

    def cmd_FORGET(self, gcmd):
        self.z, self.stamp = None, 0.
        self._save(None)
        gcmd.respond_info('z_memory: forgotten')

    def get_status(self, eventtime):
        age = time.time() - self.stamp
        return {'z': self.z, 'near_top': self._near_top(self.z),
                'fresh': self.z is not None and os.path.exists(self.synced_path) and 0. <= age < self.max_age}


def load_config(config):
    return ZMemory(config)
