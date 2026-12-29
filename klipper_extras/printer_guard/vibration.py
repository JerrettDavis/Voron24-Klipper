# Quick vibration check: a short sweep around the two known resonances, compared with a baseline made by the same sweep.
#
# A small shift (temperature, belt settling) is followed for the running print only. A large one means something mechanical
# changed: the filter stays as it is and a full calibration is suggested. The limits are provisional until this printer
# has collected some history.
import math, os, time

from ..cal_wizard import motion

REACH = 20.             # Hz to each side of the known resonance
FOLLOW = .08            # up to this relative shift the filter follows
MIN_SHIFT = 1.5         # Hz, below this nothing changed
STRENGTH = 2.5          # this much stronger or weaker is a mechanical change
DIRECTIONS = {'x': 'X', 'y': 'Y'}


def find_peak(freqs, power, low, high):
    """(frequency, height, at_edge) of the strongest resonance between low and high."""
    pts = [(f, p) for f, p in zip(freqs, power) if low <= f <= high]
    if len(pts) < 8:
        raise ValueError("only %d readings" % len(pts))
    smooth = [sum(p for _, p in pts[max(0, i - 1):i + 2]) / len(pts[max(0, i - 1):i + 2]) for i in range(len(pts))]
    top = max(range(len(pts)), key=lambda i: smooth[i])
    near = range(max(0, top - 2), min(len(pts), top + 3))
    total = sum(smooth[i] for i in near)
    if total <= 0.:
        raise ValueError("no vibration was measured")
    return sum(pts[i][0] * smooth[i] for i in near) / total, smooth[top], top < 2 or top > len(pts) - 3


def judge(base, freq, height, edge):
    """'ok', 'small', 'large' or 'unclear' against one axis of the baseline."""
    if edge:
        return 'unclear'
    ratio = height / base['height'] if base['height'] else 0.
    shift = abs(freq - base['peak'])
    if ratio > STRENGTH or ratio < 1. / STRENGTH or shift > FOLLOW * base['peak']:
        return 'large'
    return 'ok' if shift <= max(MIN_SHIFT, 2. * base['noise']) else 'small'


def measure(w, axis, centre):
    low, high = max(5., centre - REACH), min(133., centre + REACH)
    freqs, power = motion.psd_file(w, DIRECTIONS[axis], 'guard_' + axis,
                                   " FREQ_START=%.1f FREQ_END=%.1f HZ_PER_SEC=2" % (low, high))
    try:
        return find_peak(freqs, power, low, high)
    except ValueError as e:
        raise w.error("The quick vibration sweep of %s failed: %s" % (axis.upper(), e))


class Vibration:
    def __init__(self, guard):
        self.guard, self.printer = guard, guard.printer
        self.followed = None        # {'x': (original, set)} while a print runs with a shifted filter

    # ---- the live filter
    def live(self):
        """{'x': (type, frequency), ...} as Klipper uses it now."""
        shaper = self.printer.lookup_object('input_shaper', None)
        out = {}
        for s in (shaper.get_shapers() if shaper is not None else ()):
            if s.axis in DIRECTIONS:
                out[s.axis] = (s.params.shaper_type, round(float(s.params.shaper_freq), 1))
        return out

    def problem(self):
        """Why no check is possible, or ''."""
        if self.printer.lookup_object('resonance_tester', None) is None:
            return "there is no accelerometer"
        base = self.guard.health.get('baseline')
        if not base:
            return "there is no baseline yet"
        now = self.live()
        if any(list(now.get(a, ())) != list(base['axes'][a]['shaper']) for a in DIRECTIONS):
            return "the input shaper changed since the baseline"
        done = self.guard.cal.history.data
        if any(done.get(n, {}).get('time', 0) > base['time'] for n in ('belts', 'shaper')):
            return "belts or input shaper were calibrated after the baseline"
        return ''

    def record(self, w, bed):
        """Two rounds; their difference is what the method cannot resolve."""
        live = self.live()
        if any(a not in live or live[a][1] < 10. for a in DIRECTIONS):
            raise w.error("Calibrate the input shaper first")
        runs = []
        for i in range(2):
            for a in 'xy':
                w.say("Round %d, %s axis" % (i + 1, a.upper()), len(runs) / 4.)
                runs.append((a,) + measure(w, a, live[a][1]))
        axes = {}
        for a in 'xy':
            (f1, h1, e1), (f2, h2, e2) = [r[1:] for r in runs if r[0] == a]
            if e1 or e2:
                raise w.error("The %s resonance is not near the saved filter frequency (%.1f Hz). Run the input shaper wizard"
                              % (a.upper(), live[a][1]))
            if abs(f1 - f2) > 4.:
                raise w.error("Two sweeps of %s disagree (%.1f and %.1f Hz). Check for loose parts" % (a.upper(), f1, f2))
            axes[a] = {'centre': live[a][1], 'shaper': list(live[a]), 'peak': round((f1 + f2) / 2., 2),
                       'noise': round(abs(f1 - f2), 2), 'height': (h1 + h2) / 2.}
        self.guard.health.update(baseline={'time': int(time.time()), 'bed': bed, 'axes': axes}, checks=[])
        self.guard.save_health()
        for code in ('vibration_changed', 'vibration_drift', 'vibration_baseline'):
            self.guard.clear(code)
        return axes

    def check(self, w, printing):
        """Returns console text. Raises command_error if nothing could be measured."""
        why = self.problem()
        if why:
            self.guard.raise_issue(code='vibration_baseline', level='warn', title="The vibration check has nothing to compare with",
                                   text="It was skipped because %s. Record a baseline." % why, wizard='vibration_baseline')
            raise w.error(why)
        base = self.guard.health['baseline']['axes']
        live, found, words = self.live(), {}, []
        shaper = self.printer.lookup_object('input_shaper')
        w.keep_limits()
        try:
            w.go_centre(50.)
            for a in 'xy':
                f, h, edge = measure(w, a, base[a]['centre'])
                found[a] = (f, h, judge(base[a], f, h, edge))
        finally:
            # Klipper leaves the filter off when a sweep fails half way; does nothing if it is on
            shaper.enable_shaping()
            w.clean_up()
        for a in 'xy':
            f, h, verdict = found[a]
            words.append("%s %.1f Hz (baseline %.1f, %s)" % (a.upper(), f, base[a]['peak'], {
                'ok': 'unchanged', 'small': 'slightly shifted', 'large': 'CHANGED', 'unclear': 'no clear peak'}[verdict]))
        checks = (self.guard.health.get('checks') or []) + [
            {'time': int(time.time()), 'x': round(found['x'][0], 2), 'y': round(found['y'][0], 2),
             'xv': found['x'][2], 'yv': found['y'][2]}]
        self.guard.health['checks'] = checks[-60:]
        self.guard.save_health()
        verdicts = [found[a][2] for a in 'xy']
        text = "Vibration check: " + ', '.join(words) + "."
        if 'large' in verdicts:
            self.guard.raise_issue(
                code='vibration_changed', level='act', title="The printer vibrates differently than before",
                text=', '.join(words) + ". Check for a loose toolhead, belt or pulley, then calibrate the belts, the input shaper and "
                "a new baseline.", wizard='belts')
            return text + " The filter was left alone. A full calibration is recommended."
        self.guard.clear('vibration_changed')
        self._drift(checks, base)
        small = [a for a in 'xy' if found[a][2] == 'small']
        if small and printing:
            self.followed = self.followed or {}
            for a in small:
                new = round(live[a][1] * found[a][0] / base[a]['peak'], 1)
                self.followed[a] = (live[a][1], new)
                w.gcode("SET_INPUT_SHAPER SHAPER_FREQ_%s=%.1f" % (a.upper(), new))
            text += " The filter follows for this print: " + ', '.join(
                "%s %.1f -> %.1f Hz" % ((a.upper(),) + self.followed[a]) for a in small) + "."
        return text

    def _drift(self, checks, base):
        for a in 'xy':
            last = checks[-3:]
            if len(last) == 3 and all(c[a + 'v'] == 'small' for c in last) and len({c[a] > base[a]['peak'] for c in last}) == 1:
                self.guard.raise_issue(
                    code='vibration_drift', level='warn', title="The %s resonance has moved for good" % a.upper(),
                    text="Three checks in a row were off in the same direction (now %.1f, baseline %.1f Hz). Check the belts, then "
                    "calibrate the input shaper." % (last[-1][a], base[a]['peak']), wizard='shaper')
                return
        self.guard.clear('vibration_drift')

    def restore(self):
        """After the print: back to the saved filter, unless someone changed it meanwhile. Returns G-code or ''."""
        followed, self.followed = self.followed, None
        live = self.live()
        return '\n'.join("SET_INPUT_SHAPER SHAPER_FREQ_%s=%.1f" % (a.upper(), old) for a, (old, new) in (followed or {}).items()
                         if a in live and abs(live[a][1] - new) < .06)
