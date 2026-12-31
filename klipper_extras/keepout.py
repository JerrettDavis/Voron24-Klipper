# Keeps the nozzle out of the box around the front camera.
#  - every G0/G1 (jogs, macros, arcs): travel is routed behind the box, extrusion into it is refused
#  - SDCARD_PRINT_FILE: the whole file is checked first, so a bad print stops before anything heats
# Not covered: moves that bypass G-code (QGL and bed mesh probing), which are configured to stay clear.
import logging
import math
import os
import re

EPS = 1e-6
WORD = re.compile(r'([A-Z*])\s*([^A-Z*\s]*)')   # letter and whatever number follows it
# as Klipper reads it: an optional line number, and no space needed after the command
MOVE = re.compile(r'(?:N\d+\s*)?(G0|G1|G2|G3|G92|G90|G91|M82|M83)(?![\d.])(.*)')
SIZE = re.compile(r'\bSIZE=((?:\d+(?:\.\d+)?_){3}\d+(?:\.\d+)?)(?![\w.])')


class Box:
    """X x_min..x_max, everything in front of y_max, below z_max. The faces themselves are allowed."""

    def __init__(self, x_min=90., x_max=250., y_max=35., z_max=50., detour_y=40.):
        self.x_min, self.x_max, self.y_max, self.z_max = x_min, x_max, y_max, z_max
        self.detour_y = max(detour_y, y_max)

    def inside(self, p):
        return (self.x_min + EPS < p[0] < self.x_max - EPS
                and p[1] < self.y_max - EPS and p[2] < self.z_max - EPS)

    def hits(self, a, b):
        """Does the straight line a-b enter the box?"""
        if a[1] >= self.y_max - EPS and b[1] >= self.y_max - EPS:
            return False                      # nearly every move: keep this cheap
        lo, hi = 0., 1.
        for axis, low, high in ((0, self.x_min, self.x_max), (1, -1e9, self.y_max), (2, -1e9, self.z_max)):
            start, step = a[axis], b[axis] - a[axis]
            low, high = low + EPS, high - EPS
            if abs(step) < EPS:
                if not low < start < high:
                    return False
                continue
            t0, t1 = sorted(((low - start) / step, (high - start) / step))
            lo, hi = max(lo, t0), min(hi, t1)
            if lo >= hi:
                return False
        return True

    def route(self, a, b):
        """Positions [x, y, z, e, ...] to move through to get from a to b, or ValueError."""
        if all(abs(a[i] - b[i]) < EPS for i in range(3)) or not self.hits(a, b):
            return [b]
        if self.inside(a):
            back = abs(a[0] - b[0]) < EPS and b[1] >= a[1] and b[2] >= a[2]
            if not back:
                raise ValueError('the nozzle is in the camera zone: move straight back (+Y) or straight up first')
            return [b]
        if self.inside(b):
            raise ValueError('X%.1f Y%.1f Z%.1f is in the camera zone' % tuple(b[:3]))
        if b[3] > a[3] + EPS:
            raise ValueError('extrusion from X%.1f Y%.1f to X%.1f Y%.1f crosses the camera zone'
                             % (a[0], a[1], b[0], b[1]))
        z = max(a[2], b[2])
        first = [a[0], max(a[1], self.detour_y), z] + list(a[3:])     # back, lifting if the move lifts
        second = [b[0], max(b[1], self.detour_y), z] + list(b[3:])    # across, with any retraction
        path, last = [], a
        for point in (first, second, list(b)):
            if any(abs(point[i] - last[i]) > EPS for i in range(len(point))):
                path.append(point)
                last = point
        return path


def prime_line(box, size, start=(5., 2.5), length=40., margin=5., center=(175., 175.), height=.6):
    """Where Klippain's adaptive prime line (direction X) will go for SIZE, as (a, b)."""
    x_min, y_min, x_max, y_max = [int(float(v)) for v in size.split('_')]
    pos = []
    for value, low, high, mid in ((start[0], x_min, x_max, center[0]), (start[1], y_min, y_max, center[1])):
        if (value > mid and high < mid) or (value < mid and low > mid):
            value = 2 * mid - value
        pos.append(min(max(value, low - margin), high + margin))
    way = -1 if pos[0] > center[0] else 1
    return [pos[0], pos[1], height, 0.], [pos[0] + way * length, pos[1], height, 1.]


def arc_points(a, b, i, j, clockwise):
    cx, cy = a[0] + i, a[1] + j
    radius = math.hypot(i, j)
    start = math.atan2(a[1] - cy, a[0] - cx)
    sweep = math.atan2(b[1] - cy, b[0] - cx) - start
    if clockwise and sweep >= -EPS:
        sweep -= 2 * math.pi
    elif not clockwise and sweep <= EPS:
        sweep += 2 * math.pi
    n = max(1, int(abs(sweep) * radius / 1.))
    for k in range(1, n):
        t = float(k) / n
        yield [cx + radius * math.cos(start + sweep * t), cy + radius * math.sin(start + sweep * t),
               a[2] + (b[2] - a[2]) * t, b[3]]
    yield b


def scan(box, lines, tick=None):
    """First line of a print file that needs the camera zone, as a message, or None."""
    pos = [None, None, None, 0.]
    absolute, absolute_e = True, True
    for number, raw in enumerate(lines, 1):
        if tick is not None and not number % 2000:
            tick()
        line = raw.split(';', 1)[0].strip().upper()
        if not line:
            continue
        move = MOVE.match(line)
        cmd, rest = move.groups() if move else (line.split()[0], '')
        if cmd == 'START_PRINT':
            absolute, absolute_e = True, False      # the macro leaves G90 / M83
            size = SIZE.search(line)
            if size and size.group(1) != '0_0_0_0':
                a, b = prime_line(box, size.group(1))
                if box.hits(a, b):
                    return 'line %d: the prime line for this print would run through the camera zone' % number
        elif cmd in ('G90', 'G91'):
            absolute = cmd == 'G90'                 # M82/M83 survives this, as in Klipper
        elif cmd in ('M82', 'M83'):
            absolute_e = cmd == 'M82'
        elif cmd in ('G0', 'G1', 'G2', 'G3', 'G92'):
            try:
                words = {k: float(v) for k, v in WORD.findall(rest) if k in 'XYZEIJ'}
            except ValueError:
                return 'line %d: cannot read this move, so it cannot be checked' % number
            new = list(pos)
            for index, axis in enumerate('XYZ'):
                if axis in words:
                    base = 0. if absolute or cmd == 'G92' else (pos[index] or 0.)
                    new[index] = base + words[axis]
            if 'E' in words:
                new[3] = words['E'] if (absolute and absolute_e) or cmd == 'G92' else pos[3] + words['E']
            if cmd != 'G92' and new[0] is not None and new[1] is not None:
                b = [new[0], new[1], new[2] if new[2] is not None else 0., new[3]]
                extruding = b[3] > pos[3] + EPS
                if box.inside(b):
                    return 'line %d: X%.1f Y%.1f Z%.1f is in the camera zone' % ((number,) + tuple(b[:3]))
                arc = cmd in ('G2', 'G3')
                if (extruding or arc) and pos[0] is not None and pos[1] is not None:
                    a = [pos[0], pos[1], pos[2] if pos[2] is not None else b[2], pos[3]]
                    points = arc_points(a, b, words.get('I', 0.), words.get('J', 0.), cmd == 'G2') if arc else [b]
                    for point in points:
                        # the guard sees an arc as short straight moves: one ending inside stops even a travel
                        if box.hits(a, point) if extruding else box.inside(point):
                            return 'line %d: the move goes through the camera zone' % number
                        a = point
            pos = new
    return None


class Keepout:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.box = Box(*[config.getfloat(name, default) for name, default in
                         (('x_min', 90.), ('x_max', 250.), ('y_max', 35.), ('z_max', 50.), ('detour_y', 40.))])
        self.z_max = self.box.z_max
        self.enabled = True
        self.next = self.toolhead = None
        self.last = [0., 0., 0., 0.]
        self.printer.register_event_handler('klippy:connect', self._connect)
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('SET_KEEPOUT', self.cmd_SET,
                               desc='Camera zone guard: ENABLE=0|1 Z_MAX=<mm>, until the next restart')

    def _connect(self):
        gcode = self.printer.lookup_object('gcode')
        self.toolhead = self.printer.lookup_object('toolhead')
        # outermost after bed_mesh and friends, so it sees the positions before any correction
        self.next = self.printer.lookup_object('gcode_move').set_move_transform(self, force=True)
        self.print_file = gcode.register_command('SDCARD_PRINT_FILE', None)
        if self.print_file is not None:
            gcode.register_command('SDCARD_PRINT_FILE', self.cmd_PRINT)

    def get_position(self):
        self.last = list(self.next.get_position())
        return list(self.last)

    def move(self, newpos, speed):
        new = list(newpos)
        path = [new]
        if self.enabled and self.box.hits(self.last, new):
            homed = self.toolhead.get_status(self.reactor.monotonic())['homed_axes']
            # homing moves run on made-up positions: leave them alone
            if all(axis in homed for axis in 'xyz'):
                try:
                    path = self.box.route(self.last, new)
                except ValueError as e:
                    raise self.printer.command_error('Keep-out: %s' % e)
        for point in path:
            self.next.move(point, speed)
            self.last = point

    def cmd_PRINT(self, gcmd):
        sdcard = self.printer.lookup_object('virtual_sdcard')
        if self.enabled and not sdcard.is_active():   # busy: let the SD card code say so, without stalling the print
            name = gcmd.get('FILENAME').lstrip('/')
            # the same lookup the SD card code does, so both read the same file
            files = {f.lower(): f for f, size in sdcard.get_file_list(check_subdirs=True)}
            if name.lower() not in files:
                raise gcmd.error('Keep-out: no print file named %s' % name)
            gcmd.respond_info('keep-out: checking %s...' % name)
            try:
                with open(os.path.join(sdcard.sdcard_dirname, files[name.lower()]), errors='replace') as f:
                    problem = scan(self.box, f, tick=lambda: self.reactor.pause(self.reactor.monotonic() + .001))
            except (OSError, ValueError, OverflowError):
                logging.exception('keepout: could not check %s', name)
                raise gcmd.error('Keep-out: could not check %s, so not printing it (see klippy.log)' % name)
            if problem:
                raise gcmd.error('Keep-out: not printing %s, %s. Move the part and slice again.' % (name, problem))
        self.print_file(gcmd)

    def cmd_SET(self, gcmd):
        self.enabled = bool(gcmd.get_int('ENABLE', int(self.enabled), minval=0, maxval=1))
        self.box.z_max = gcmd.get_float('Z_MAX', self.box.z_max, minval=self.z_max)   # only ever more careful
        gcmd.respond_info('keep-out %s, X%.0f-%.0f Y<%.0f Z<%.0f' % (
            'on' if self.enabled else 'OFF', self.box.x_min, self.box.x_max, self.box.y_max, self.box.z_max))


def load_config(config):
    return Keepout(config)
