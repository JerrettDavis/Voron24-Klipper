#!/usr/bin/env python3
"""Tests for klipper_extras/z_memory.py, no printer needed."""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'klipper_extras'))
import z_memory  # noqa: E402


class Fake:
    """Printer, reactor, toolhead, motion report, gcode and config in one."""
    NOW = 0.

    def __init__(self, path):
        self.path, self.z, self.homed = path, 10., 'xyz'

    def get_printer(self): return self
    def get_reactor(self): return self
    def monotonic(self): return 0.
    def get(self, key, default): return self.path
    def getfloat(self, key, default, **kw): return default
    def register_event_handler(self, *a): pass
    def register_command(self, *a, **kw): pass
    def register_timer(self, *a): pass
    def lookup_object(self, name): return self
    def get_status(self, eventtime):
        return {'homed_axes': self.homed, 'axis_maximum': (350, 350, 310), 'live_position': (0, 0, self.z)}


class Axes:
    def __init__(self, *a): self.a = a
    def get_axes(self): return self.a


class ZMemoryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'z.json')
        self.fake = Fake(self.path)

    def tearDown(self):
        self.dir.cleanup()

    def make(self, synced=True):
        m = z_memory.ZMemory(self.fake)
        m._save = m._write
        m.synced_path = self.dir.name if synced else self.path + '.none'
        m._ready()
        return m

    def stored(self, z, age):
        with open(self.path, 'w') as f:
            json.dump({'z': z, 'time': time.time() - age}, f)

    def test_missing_file(self):
        self.assertEqual(self.make().get_status(0), {'z': None, 'near_top': False, 'fresh': False})

    def test_fresh_stale_future_and_unsynced(self):
        for age, synced, fresh in ((5, True, True), (601, True, False), (-3600, True, False), (5, False, False)):
            self.stored(300, age)
            status = self.make(synced).get_status(0)
            self.assertEqual((status['near_top'], status['fresh']), (True, fresh), (age, synced))

    def test_fake_home_is_not_recorded(self):
        m = self.make()
        m._timer(0)                      # homed_axes says xyz, but no Z home happened
        m._homed(Axes(0, 1), [])         # X/Y home only
        m._timer(0)
        self.assertFalse(os.path.exists(self.path))

    def test_probe_homing_is_recorded_once_the_probe_move_ends(self):
        m = self.make()
        probe = type('Move', (), {'endstops': [(None, 'probe')]})()
        m._move_begin(probe)
        self.fake.z = 465.               # the made-up start position of a homing move
        m._timer(0)
        self.assertFalse(os.path.exists(self.path))
        m._move_end(probe)
        self.fake.z = 10.
        m._timer(0)
        self.assertEqual(self.make().get_status(0)['z'], 10.)

    def test_records_after_z_home_and_stops_at_motor_off(self):
        m = self.make()
        m._homed(Axes(2), [])
        self.fake.z = 300.
        m._timer(0)                      # crossing the threshold writes at once
        self.assertEqual(self.make().get_status(0)['z'], 300.)
        m._motor_off()
        self.fake.z = 5.
        m._timer(0)
        self.assertEqual(self.make().get_status(0)['z'], 300.)


if __name__ == '__main__':
    unittest.main()
