#!/usr/bin/env python3
"""Every picture the wizards and the printer guard ask for exists, and every guide is reachable.   python3 tools/test_guides.py"""
import ast, json, os, re, subprocess, sys, unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
MEDIA = os.path.join(ROOT, 'media', 'guides')
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import test_cal_wizard as wiz       # loads the wizards with a fake Klipper
sys.path.insert(0, os.path.join(ROOT, 'klipper_extras', 'printer_guard'))
import rules


def read(*path):
    with open(os.path.join(ROOT, *path), encoding='utf8') as f:
        return f.read()


GUIDES = json.loads(read('media', 'guides', 'guides.json'))


def step_clips():
    """All clip= texts in the wizard sources, also inside an if or a table lookup."""
    out = set()
    for f in ('motion', 'filament', 'mmu', 'runtime'):
        for node in ast.walk(ast.parse(read('klipper_extras', 'cal_wizard', f + '.py'))):
            if isinstance(node, ast.keyword) and node.arg == 'clip':
                out |= {n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'WHEEL_CLIP':
                out |= {v.value for v in node.value.values}
    return out - {''}


class Guides(unittest.TestCase):
    def test_files(self):
        have = {}
        for f in os.listdir(MEDIA):
            name, ext = os.path.splitext(f)
            if ext in ('.mp4', '.jpg'):
                have.setdefault(ext, set()).add(name)
                self.assertGreater(os.path.getsize(os.path.join(MEDIA, f)), 5000, f)
        self.assertEqual(have['.mp4'], set(GUIDES))
        self.assertEqual(have['.jpg'], set(GUIDES))

    def test_every_wizard_has_one(self):
        for w in wiz.cal_wizard.ALL:
            self.assertIn(wiz.cal_wizard.CLIPS.get(w.name, w.name), GUIDES, w.name)

    def test_steps(self):
        clips = step_clips()
        self.assertGreater(len(clips), 10)
        self.assertEqual(clips - set(GUIDES), set())

    def test_guard(self):
        codes = {r.code for r in rules.RULES}
        self.assertEqual({c for c in rules.CLIPS.values()} - set(GUIDES), set())
        self.assertEqual(set(rules.CLIPS) - codes - {'probe_dirty'}, set(), "picture for a problem that does not exist")
        self.assertEqual(rules.clip_for('lane_exit_4'), 'lane_switches')
        self.assertEqual(rules.clip_for('estop'), '')

    def test_words(self):
        for name, g in GUIDES.items():
            self.assertTrue(g['group'] and g['title'] and g['caption'].endswith('.'), name)
            self.assertLessEqual(len(g['title']), 24, name)      # one line under a small picture

    def test_films_play_on_the_pi(self):
        """H.264, 4:2:0, small: what the Pi decodes easily and every browser plays."""
        for name, g in GUIDES.items():
            r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=codec_name,pix_fmt,width,height,duration',
                                '-of', 'json', os.path.join(MEDIA, name + '.mp4')], capture_output=True, text=True)
            s = json.loads(r.stdout)['streams'][0]
            self.assertEqual((s['codec_name'], s['pix_fmt'], s['width'], s['height']), ('h264', 'yuv420p', 960, 600), name)
            self.assertAlmostEqual(float(s['duration']), g['seconds'], delta=.2, msg=name)


class Steps(unittest.TestCase):
    """What the touchscreen is told."""
    def test_default_and_override(self):
        r = wiz.cal_wizard.Runtime.__new__(wiz.cal_wizard.Runtime)
        self.assertIsNone(r.ask("x")['clip'])
        self.assertEqual(r.ask("x", clip='tap')['clip'], 'tap')
        self.assertEqual(next(r.confirm("x"))['clip'], '')
        self.assertEqual(next(r.bed_clear(always=True))['clip'], 'bed_clear')

    def test_panel_never_plays_while_busy(self):
        src = read('klipperscreen', 'panels', 'cal_wizard.py')
        busy = src[src.index('def draw_busy'):src.index('def update_busy')]
        self.assertRegex(busy, r'show_clip\([^\n]*play=False')

    def test_pressure_advance_film_has_the_order_of_the_print(self):
        """draw_pa puts the lowest value in front; the film must too, or people count from the wrong side."""
        scene = read('tools', 'explainers', 'scenes_filament.py')
        ys = ast.literal_eval(re.search(r'L, ys = 40\., (\(.*?\))', scene).group(1))
        self.assertEqual(list(ys), sorted(ys))
        at = {k: float(re.search(r'"%s: \w+", \.20, (\.\d+)' % k, scene).group(1)) for k in ('Too low', 'Too high')}
        self.assertGreater(at['Too low'], at['Too high'])       # lower in the picture = in front
        self.assertIn('y = y0 + i * gap', read('klipper_extras', 'cal_wizard', 'filament.py'))

    def test_panel_never_plays_during_a_print(self):
        src = read('klipperscreen', 'panels', 'cal_wizard.py')
        self.assertRegex(src[src.index('def show_clip'):src.index('def enlarge')], r'play = play and .*!= "printing"')

    def test_panel_keeps_the_film_when_only_a_number_changes(self):
        src = read('klipperscreen', 'panels', 'cal_wizard.py')
        redraw = src[src.index('def show_state'):src.index('def message')]
        self.assertLess(redraw.index('.remove(self.clip)'), redraw.index('self.box.remove(child)'))


if __name__ == '__main__':
    unittest.main()
