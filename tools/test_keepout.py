#!/usr/bin/env python3
"""Tests for klipper_extras/keepout.py, no printer needed."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'klipper_extras'))
import keepout  # noqa: E402

BOX = keepout.Box()


def pos(x, y, z=5., e=0.):
    return [x, y, z, e]


class RouteTest(unittest.TestCase):
    def check(self, a, b):
        path = BOX.route(a, b)
        last = a
        for point in path:
            self.assertFalse(BOX.hits(last, point), (a, b, path))
            last = point
        self.assertEqual(path[-1], b)
        return path

    def test_crossings_go_behind(self):
        for a, b in ((pos(25, 10), pos(325, 10)), (pos(325, 10), pos(25, 10)),
                     (pos(175, 60), pos(25, 5)), (pos(175, 60), pos(325, 5)),
                     (pos(25, 10, 80), pos(325, 10, 5)), (pos(85, 4.5), pos(175, 100))):
            self.assertGreater(len(self.check(a, b)), 1, (a, b))

    def test_random_travel_never_enters_the_box(self):
        rnd = random.Random(1)
        for _ in range(3000):
            a, b = [pos(rnd.uniform(0, 350), rnd.uniform(0, 350), rnd.uniform(0, 80)) for _ in range(2)]
            if not BOX.inside(a) and not BOX.inside(b):
                self.check(a, b)

    def test_clear_moves_are_untouched(self):
        for a, b in ((pos(25, 35), pos(325, 35)), (pos(25, 10, 60), pos(325, 10, 60)), (pos(20, 0), pos(80, 0, e=1))):
            self.assertEqual(BOX.route(a, b), [b])

    def test_retraction_is_kept(self):
        path = self.check(pos(25, 10, e=5.), pos(325, 10, e=4.))
        self.assertEqual(path[-1][3], 4.)
        self.assertTrue(all(4. <= p[3] <= 5. for p in path))

    def test_refused(self):
        for a, b in ((pos(25, 10), pos(325, 10, e=1.)), (pos(175, 200), pos(175, 20)),
                     (pos(175, 20), pos(200, 20)), (pos(175, 20), pos(175, 10)), (pos(175, 100, 60), pos(175, 10, 5))):
            with self.assertRaises(ValueError, msg=(a, b)):
                BOX.route(a, b)

    def test_way_out(self):
        for b in (pos(175, 65), pos(175, 20, 60)):
            self.assertEqual(BOX.route(pos(175, 20), b), [b])


class ScanTest(unittest.TestCase):
    def scan(self, text):
        return keepout.scan(BOX, text.splitlines())

    def test_good_file(self):
        self.assertIsNone(self.scan('START_PRINT SIZE=100_40_250_250\nG90\nM83\nG1 Z0.2\nG1 X25 Y10\n'
                                    'G1 X80 Y10 E1\nG1 X325 Y10\nG1 X175 Y100\nG1 Y40 E1'))

    def test_extrusion_and_travel_into_the_box(self):
        self.assertIn('line 4', self.scan('M83\nG1 Z0.2\nG1 X25 Y10\nG1 X325 Y10 E1'))
        self.assertIn('line 2', self.scan('G1 Z0.2\nG1 X175 Y20'))

    def test_tall_print_may_overhang_above(self):
        self.assertIsNone(self.scan('M83\nG1 Z60\nG1 X25 Y10\nG1 X325 Y10 E1'))

    def test_absolute_extrusion_and_arcs(self):
        self.assertIn('line 4', self.scan('M82\nG92 E0\nG1 X25 Y10 Z1\nG1 X325 Y10 E2'))
        # half circle from the left of the zone, bulging forward into it
        self.assertIn('line 3', self.scan('M83\nG1 X80 Y60 Z1\nG3 X260 Y60 I90 J0 E5'))
        self.assertIsNone(self.scan('M83\nG1 X80 Y60 Z1\nG2 X260 Y60 I90 J0 E5'))

    def test_g90_does_not_change_extrusion_mode(self):
        self.assertIn('line 6', self.scan('M83\nG90\nG1 X25 Y10 Z1\nG1 X80 Y10 E5\nG1 X25 Y10\nG1 X325 Y10 E1'))

    def test_lines_klipper_accepts_are_checked(self):
        for move in ('G1X325Y10E1', 'N7 G1 X325 Y10 E1', 'G1 X+325 Y10 E1', 'g1 x325 y10 e1'):
            self.assertIn('line 3', self.scan('M83\nG1 X25 Y10 Z1\n' + move), move)
        self.assertIn('cannot read', self.scan('G1 X1.2.3 Y10'))
        self.assertIsNone(self.scan('START_PRINT SIZE=1..2_3_4_5\nG10\nG11'))

    def test_travel_arc_through_the_box(self):
        self.assertIn('line 2', self.scan('G1 X80 Y60 Z1\nG3 X260 Y60 I90 J0'))

    def test_prime_line(self):
        self.assertIn('prime line', self.scan('START_PRINT SIZE=60_10_85_80'))
        self.assertIsNone(self.scan('START_PRINT SIZE=60_40_85_80'))


class Printer:
    command_error = ValueError

    def __init__(self):
        self.moved, self.homed = [], 'xyz'

    def get_printer(self): return self
    def get_reactor(self): return self
    def monotonic(self): return 0.
    def getfloat(self, name, default): return default
    def register_event_handler(self, *a): pass
    def register_command(self, *a, **kw): pass
    def lookup_object(self, name): return self
    def get_status(self, t): return {'homed_axes': self.homed}
    def move(self, point, speed): self.moved.append(point)
    def get_position(self): return pos(25, 10)


class TransformTest(unittest.TestCase):
    def test_moves_and_homing(self):
        p = Printer()
        k = keepout.Keepout(p)
        k.next = k.toolhead = p
        k.get_position()
        k.move(pos(325, 10), 100)
        self.assertEqual(len(p.moved), 3)
        with self.assertRaises(ValueError):
            k.move(pos(175, 10), 100)
        self.assertEqual(k.last, pos(325, 10))
        p.moved, p.homed = [], ''
        k.move(pos(175, 10), 100)
        self.assertEqual(p.moved, [pos(175, 10)])


if __name__ == '__main__':
    unittest.main()
