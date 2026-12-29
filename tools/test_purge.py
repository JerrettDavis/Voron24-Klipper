#!/usr/bin/env python3
"""Runs the real purge/wipe/park macros (Klipper's template rules) and checks where filament leaves the nozzle.

Needs the printer's Klippain and Happy Hare macros, which are not in this repo:
  python tools/test_purge.py [CONFIG_DIR]     default ~/printer_data/config, else .cache/emblem/pi
wipe.cfg, variables.cfg and mmu_macro_vars.cfg come from this repo. WIPE_CFG / MACRO_VARS replace the first and the last."""
import ast, os, re, shlex, sys, unittest
import jinja2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def cfgdir():
    for d in (os.environ.get('PURGE_CFG'), os.path.expanduser('~/printer_data/config'), os.path.join(ROOT, '.cache/emblem/pi')):
        if d and os.path.isdir(os.path.join(d, 'mmu/macros')): return d
CFG = cfgdir()
WIPE = os.environ.get('WIPE_CFG', os.path.join(ROOT, 'wipe.cfg'))
MVARS = os.environ.get('MACRO_VARS', os.path.join(ROOT, 'mmu/base/mmu_macro_vars.cfg'))
ENV = jinja2.Environment('{%', '%}', '{', '}')
BUCKET = (50., 350.)

class D(dict):
    def __getattr__(self, k):
        try: return self[k]
        except KeyError: raise AttributeError(k)
class P(list):
    x = property(lambda s: s[0]); y = property(lambda s: s[1]); z = property(lambda s: s[2])

def sections(path):
    """Klipper's reading: '#' and ' ;' comments go, an indented line continues the option before it"""
    sec = opt = None; out = {}
    for l in open(path, encoding='utf8'):
        l = l.rstrip('\n').rstrip('\r'); l = l.split('#', 1)[0] if '#' in l else l
        l = re.sub(r'\s;.*$', '', l)
        if not l.strip(): continue
        m = re.match(r'\[(.+?)\]', l)
        if m: sec = out.setdefault(m.group(1), {}); opt = None; continue
        if sec is None: continue
        if l[0] in ' \t' and opt: sec[opt] += '\n' + l; continue
        m = re.match(r'([\w%]+)\s*[:=]\s?(.*)$', l)
        if m: opt = m.group(1); sec[opt] = m.group(2)
    return out

class Sim:
    def __init__(self, purge_z=5, part_z=2.0, start=(175.6, 210.2), poly=((135, 125), (215, 224)), layer=9):
        self.pos = [start[0], start[1], part_z, 0.]; self.abs = True; self.erel = True; self.fan = 0.4
        self.saved = {}; self.log = []; self.t = 0.; self.phase = 'print'; self.msgs = []; self.f = 100.
        self.objs = {}; files = [os.path.join(CFG, 'mmu/macros', f) for f in ('mmu_sequence.cfg', 'mmu_purge.cfg', 'mmu_cut_tip.cfg')]
        files += [os.path.join(CFG, 'macros/helpers/nozzle_cleaning.cfg'), MVARS, os.path.join(ROOT, 'variables.cfg'), WIPE]
        for f in files:
            for s, o in sections(f).items():
                if s.startswith('gcode_macro '): self.objs.setdefault(s, {}).update(o)
        self.vars = {}
        for s, o in self.objs.items():
            self.vars[s] = {k[9:]: self.lit(v) for k, v in o.items() if k.startswith('variable_')}
        if 'gcode_macro _BUCKET' in self.vars and purge_z is not None: self.vars['gcode_macro _BUCKET']['purge_z'] = purge_z
        self.poly = [D(name='A', polygon=[[poly[0][0], poly[0][1]], [poly[1][0], poly[1][1]]])] if poly else []
        self.layer = layer; self.remaining = 32.
    @staticmethod
    def lit(v):
        try: return ast.literal_eval(v.strip())
        except (ValueError, SyntaxError): return v.strip()
    def printer(self):
        p = D({k: D(v) for k, v in self.vars.items()})
        p.update(gcode_move=D(gcode_position=P(self.pos), homing_origin=P([0, 0, 0, 0])),
                 toolhead=D(homed_axes='xyz', position=P(self.pos), axis_minimum=P([0, 0, -5]), axis_maximum=P([350, 350, 310]),
                            max_accel=3500., estimated_print_time=self.t + 1000),
                 extruder=D(can_extrude=True, temperature=245., target=245.), fan=D(speed=self.fan), pause_resume=D(is_paused=False),
                 print_stats=D(state='printing', info=D(current_layer=self.layer, total_layer=12)), exclude_object=D(objects=self.poly),
                 configfile=D(config=D(extruder=D(filament_diameter='1.75'))),
                 mmu=D(print_state='printing', operation='toolchange', enabled=True, toolchange_purge_volume=85.4,
                       extruder_filament_remaining=self.remaining if self.phase == 'load' else 0., slicer_tool_map=D(purge_volumes=[]),
                       clog_runout_detected=False))
        return p
    def run(self, text, params=None, raw=''):
        for l in text.split('\n'): self.line(l.strip())
    def macro(self, name, params, raw=''):
        o = self.objs['gcode_macro ' + name]
        def err(m): raise RuntimeError(m)
        ctx = dict(self.vars['gcode_macro ' + name], printer=self.printer(), params=D(params), rawparams=raw, action_raise_error=err)
        self.run(ENV.from_string(o['gcode']).render(ctx))
    def line(self, l):
        l = l.split(';')[0].strip()
        if not l: return
        cmd, _, rest = l.partition(' '); cmd = cmd.upper()
        if cmd in ('G0', 'G1'):
            old = list(self.pos); f = re.search(r'F([\d.]+)', rest)
            if f: self.f = float(f.group(1)) / 60
            for a, v in re.findall(r'([XYZE])\s*([+-]?[\d.]+)', rest):
                i = 'XYZE'.index(a); v = float(v)
                self.pos[i] = self.pos[i] + v if (self.erel if i == 3 else not self.abs) else v
            d = max(abs(a - b) for a, b in zip(old, self.pos)); self.t += d / self.f
            self.log.append((self.phase, old, list(self.pos), self.fan)); return
        if cmd == 'G90': self.abs = True; return
        if cmd == 'G91': self.abs = False; return
        if cmd == 'M83': self.erel = True; return
        if cmd == 'M82': self.erel = False; return
        if cmd == 'G92': return
        if cmd == 'G4': n = float(re.search(r'P([\d.]+)', rest).group(1)) / 1000; self.t += n; self.log.append((self.phase, 'dwell', n, list(self.pos), self.fan)); return
        if cmd == 'M106': self.fan = float(re.search(r'S([\d.]+)', rest).group(1)) / 255; return
        kv = dict(re.findall(r'(\w+)=("[^"]*"|\\"[^"]*\\"|\{[^}]*\}|\S+)', rest))
        if cmd == 'SAVE_GCODE_STATE': self.saved[kv['NAME']] = (self.abs, self.erel); return
        if cmd == 'RESTORE_GCODE_STATE':
            assert kv.get('MOVE', '0') == '0', l
            self.abs, self.erel = self.saved[kv['NAME']]; return
        if cmd == 'SET_GCODE_VARIABLE':
            kv = dict(x.split('=', 1) for x in shlex.split(rest))      # as Klipper does it
            self.vars['gcode_macro ' + kv['MACRO']][kv['VARIABLE'].lower()] = ast.literal_eval(kv['VALUE']); return
        if cmd == 'RESPOND': self.msgs.append(rest); return
        if 'gcode_macro ' + cmd in self.objs: self.macro(cmd, {k.upper(): v.strip('"') for k, v in kv.items()}, rest); return
        assert cmd in ('MMU_LOG', 'SET_VELOCITY_LIMIT', '_MMU_EVENT', 'M400', '_LOW_TEMP_CHECK', 'M104'), 'unknown command ' + l
    def swap(self):
        """The order Happy Hare calls things in (checked against mmu.log of the first ABS swap)"""
        self.line('_MMU_SAVE_POSITION'); self.line('_MMU_PARK OPERATION=toolchange')
        self.phase = 'unload'; self.line('_MMU_PRE_UNLOAD'); self.phase = 'cut'; self.line('_MMU_CUT_TIP')
        self.phase = 'unload'; self.line('_MMU_POST_FORM_TIP'); self.line('G1 E-38.5 F1080'); self.line('_MMU_POST_UNLOAD')
        self.phase = 'load'; self.line('_MMU_PRE_LOAD'); self.line('G1 E29.5 F960'); self.phase = 'purge'
        self.line('_MMU_PURGE'); self.phase = 'post'; self.line('_MMU_POST_LOAD')
        self.phase = 'return'; self.line('_MMU_RESTORE_POSITION')
        return self

def over(p): return abs(p[0] - BUCKET[0]) < 1 and abs(p[1] - BUCKET[1]) < 1
def at_bucket_push(e): return e[1] != 'dwell' and e[2][3] > e[1][3]

@unittest.skipUnless(CFG, "needs the printer's macros")
class Swap(unittest.TestCase):
    def moves(self, s): return [e for e in s.log if e[1] != 'dwell']
    def test_every_push_is_over_the_bucket(self):
        s = Sim().swap()
        for ph, a, b, *_ in self.moves(s):
            if b[3] > a[3] and ph not in ('cut', 'return'): self.assertTrue(over(a) and over(b), (ph, a, b))
    def test_cut_leaves_only_after_pulling_back(self):
        s = Sim().swap(); e = [x for x in self.moves(s) if x[0] == 'cut']; first = next(i for i, x in enumerate(e) if x[1][:2] != x[2][:2])
        self.assertTrue(all(over(x[2]) for x in e[:first])); self.assertLessEqual(e[first][1][3] - self.moves(s)[0][1][3], -25)
    def test_purges_at_purge_height(self):
        s = Sim(purge_z=5).swap(); z = {b[2] for ph, a, b, *_ in self.moves(s) if ph in ('load', 'purge') and b[3] > a[3]}
        self.assertEqual(z, {5})
    def test_never_travels_sideways_below_the_bucket_plane(self):
        for part in (2., 40.):
            s = Sim(purge_z=5, part_z=part).swap(); plane = max(15, part + 5)
            for ph, a, b, *_ in self.moves(s):
                # sideways from or to the bucket column
                if a[:2] != b[:2] and (over(a) or over(b)): self.assertGreaterEqual(min(a[2], b[2]), 15, (ph, a, b))
                # over the plate
                if a[:2] != b[:2] and min(a[1], b[1]) < 300 and ph != 'print': self.assertGreaterEqual(min(a[2], b[2]), plane, (ph, a, b))
    def test_strand_is_broken_before_leaving(self):
        s = Sim().swap(); i = max(k for k, e in enumerate(s.log) if e[0] == 'purge' and at_bucket_push(e))
        pulled = wait = 0.; fan = 0
        for e in s.log[i + 1:]:
            if e[1] == 'dwell': wait += e[2]; fan = max(fan, e[4]); continue
            if e[1][:2] != e[2][:2]: break
            pulled += e[1][3] - e[2][3]
        self.assertGreaterEqual(pulled, 10); self.assertGreaterEqual(wait, 5); self.assertEqual(fan, 1)
    def test_returns_from_the_bucket_not_from_the_brush(self):
        s = Sim().swap(); a = [e for e in self.moves(s) if e[0] == 'return' and e[1][:2] != e[2][:2]][0]
        self.assertTrue(over(a[1]), a); self.assertEqual(a[2][:2], [175.6, 210.2])
    def test_retraction_adds_up(self):
        s = Sim().swap(); m = [e for e in self.moves(s) if e[0] == 'post']
        self.assertAlmostEqual(m[-1][2][3], m[0][1][3]); last = [e for e in self.moves(s) if e[0] == 'return'][-1]
        self.assertAlmostEqual(last[2][3] - last[1][3], 2); self.assertEqual(s.pos[2], 2.0)
    def test_scrubs_enough_with_the_fan_off(self):
        s = Sim().swap(); scrub = [e for e in self.moves(s) if e[0] == 'post' and e[1][2] == e[2][2] == .5]
        self.assertGreaterEqual(sum(e[1][1] != e[2][1] for e in scrub), 48); self.assertGreaterEqual(sum(e[1][0] != e[2][0] for e in scrub), 48)
        self.assertEqual({e[3] for e in scrub}, {0})
    def test_fan_and_modes_restored(self):
        s = Sim().swap(); self.assertAlmostEqual(s.fan, 0.4, 2); self.assertTrue(s.abs and s.erel)
    def test_not_lowered_beside_a_part_at_the_back(self):
        s = Sim(purge_z=5, poly=((20, 200), (200, 330))).swap()
        self.assertTrue(all(b[2] >= 15 for ph, a, b, *_ in self.moves(s) if ph in ('load', 'purge'))); self.assertTrue(s.msgs)
    def test_tall_part_without_outline_is_not_lowered(self):
        s = Sim(purge_z=5, part_z=40., poly=None).swap()
        self.assertTrue(all(b[2] >= 15 for ph, a, b, *_ in self.moves(s) if ph in ('load', 'purge')))
    def test_tall_part_still_purges_low(self):
        s = Sim(purge_z=None, part_z=80.).swap()
        self.assertEqual({b[2] for ph, a, b, *_ in self.moves(s) if ph in ('load', 'purge') and b[3] > a[3]}, {15})
    def test_start_print_purge(self):
        s = Sim(purge_z=5, start=BUCKET, part_z=15., layer=0); s.phase = 'purge'; s.line('PURGE TEMP=245')
        self.assertEqual({b[2] for ph, a, b, *_ in self.moves(s) if b[3] > a[3]}, {5}); self.assertEqual(s.pos[2], 15)

if __name__ == '__main__':
    unittest.main(verbosity=1)
