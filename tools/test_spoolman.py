#!/usr/bin/env python3
"""The lane pages match the boxes, and SPOOL_SET sends the right commands. Needs jinja2.   python3 tools/test_spoolman.py"""
import ast, asyncio, configparser, importlib.util, json, os, re, types, unittest

import jinja2

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def read(*path):
    with open(os.path.join(ROOT, *path), encoding='utf8') as f:
        return f.read()


def functions(*names):
    """Functions and constants of bt_lanes.py that need no GTK."""
    tree = ast.parse(read('klipperscreen', 'panels', 'bt_lanes.py'))
    keep = [n for n in tree.body if getattr(n, 'name', None) in names
            or (isinstance(n, ast.Assign) and n.targets[0].id in names)]
    scope = {'re': re}
    exec(compile(ast.Module(keep, []), 'bt_lanes', 'exec'), scope)
    return scope


class Refused(Exception):
    pass


def spool_set(mmu=None, **params):
    """Render the macro as Klipper does. Returns (commands, calls to Moonraker)."""
    body = read('spoolman.cfg').split('\ngcode:\n')[1]
    body = '\n'.join(l for l in body.split('\n') if not l.strip().startswith('#'))
    calls = []

    def refuse(msg):
        raise Refused(msg)
    state = dict(num_gates=12, spoolman_support='push', gate_spool_id=[5, 6] + [-1] * 10, filament='Unloaded', gate=0, **{})
    state.update(mmu or {})
    text = jinja2.Environment('{%', '%}', '{', '}').from_string(body).render(
        params={k: str(v) for k, v in params.items()}, printer={'mmu': state}, action_raise_error=refuse,
        action_call_remote_method=lambda name, **kw: calls.append((name, kw)) or '')
    return [l.strip() for l in text.split('\n') if l.strip()], calls


class Lanes(unittest.TestCase):
    def test_top_box_is_on_top(self):
        s = functions('BOXES', 'lane_name')
        self.assertEqual([b for b, _ in s['BOXES']], ['Top', 'Middle', 'Bottom'])
        self.assertEqual([s['lane_name'](g) for g in (0, 3, 4, 7, 8, 11)],
                         ['Bottom 1', 'Bottom 4', 'Middle 1', 'Middle 4', 'Top 1', 'Top 4'])

    def test_gate_without_feeder_is_greyed_out(self):
        lanes = re.search(r'^lanes:(.*)$', read('mmu', 'staged', 'boxturtle_follow.cfg'), re.M).group(1)
        unused = functions('unused_gates')['unused_gates']
        self.assertEqual(unused({'bt_follow': {'lanes': lanes}}), {9})
        self.assertEqual(unused(None), set())

    def test_no_brackets_outside_section_names(self):
        """KlipperScreen refuses the whole file, also for a bracket in a comment."""
        for line in read('KlipperScreen.conf').split('\n'):
            self.assertTrue(']' not in line or re.fullmatch(r'\[[^\]]+\]', line), line)

    def test_menu_opens_pages_that_exist(self):
        c = configparser.ConfigParser()
        c.read_string(read('KlipperScreen.conf'))
        for s in c.sections():
            if c.has_option(s, 'panel'):
                self.assertTrue(os.path.exists(os.path.join(ROOT, 'klipperscreen', 'panels', c[s]['panel'] + '.py')), s)
        self.assertEqual([c['menu __main boxturtle ' + n]['panel'] for n in ('load', 'unload', 'filament')],
                         ['bt_load', 'bt_unload', 'bt_filament'])


class SpoolSet(unittest.TestCase):
    EMPTY = 'MMU_GATE_MAP GATE=%d SPOOLID=-1 NAME="" MATERIAL="" VENDOR="" COLOR="" QUIET=1'

    def test_new_spool(self):
        commands, calls = spool_set(GATE=3, SPOOLID=9)
        self.assertEqual(commands, [self.EMPTY % 3, 'MMU_GATE_MAP GATE=3 SPOOLID=9 QUIET=1'])
        self.assertEqual(calls, [('spoolman_refresh', dict(fix=False, silent=True)), ('spool_sync_claim', dict(spool_id=9))])

    def test_moved_spool_empties_the_lane_it_leaves(self):
        self.assertEqual(spool_set(GATE=3, SPOOLID=5)[0],
                         [self.EMPTY % 0, self.EMPTY % 3, 'MMU_GATE_MAP GATE=3 SPOOLID=5 QUIET=1'])

    def test_no_spool(self):
        commands, calls = spool_set(GATE=1, SPOOLID=0)
        self.assertEqual(commands, [self.EMPTY % 1])
        self.assertEqual([c[0] for c in calls], ['spoolman_refresh'])

    def test_loaded_lane_counts_against_the_new_spool(self):
        def active(**kw):
            return [c[1]['spool_id'] for c in spool_set(dict(filament='Loaded'), **kw)[1] if c[0] == 'spoolman_set_active_spool']
        self.assertEqual(active(GATE=0, SPOOLID=9), [9])
        self.assertEqual(active(GATE=0, SPOOLID=0), [None])
        self.assertEqual(active(GATE=4, SPOOLID=5), [None])     # the loaded spool turns out to be elsewhere
        self.assertEqual(active(GATE=4, SPOOLID=9), [])

    def test_refuses(self):
        for kw in (dict(GATE=12, SPOOLID=1), dict(GATE=0), dict(SPOOLID=1)):
            self.assertRaises(Refused, spool_set, **kw)
        self.assertRaises(Refused, spool_set, dict(spoolman_support='off'), GATE=0, SPOOLID=1)


class Component(unittest.TestCase):
    """spool_sync with a made-up Moonraker and Spoolman."""
    def setUp(self):
        spec = importlib.util.spec_from_file_location('spool_sync', os.path.join(ROOT, 'moonraker_components', 'spool_sync.py'))
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.spools = {5: {'id': 5, 'extra': {'active_tray': '"ams_1"', 'tag': '"ab"'}}, 6: {'id': 6, 'extra': {'active_tray': '""'}},
                       7: {'id': 7, 'extra': {'active_tray': '"ams_2"'}}, 8: {'id': 8}}
        self.mmu, self.state, self.gcode, self.sent = [5, 6, -1, 8], 'standby', [], []

        async def request(method, url, body=None, attempts=1):
            self.sent.append((method, url, body))
            path = url.split('/v1/')[1].split('/')
            found = self.spools.get(int(path[1])) if len(path) > 1 else list(self.spools.values())

            def check():
                if found is None:
                    raise RuntimeError('404')
            return types.SimpleNamespace(raise_for_status=check, json=lambda: found)

        async def query(objects):
            return {'mmu': {'gate_spool_id': self.mmu}, 'print_stats': {'state': self.state}}

        async def run(script):
            self.gcode.append(script)
        parts = dict(http_client=types.SimpleNamespace(request=request), klippy_apis=types.SimpleNamespace(query_objects=query, run_gcode=run),
                     spoolman=types.SimpleNamespace(spoolman_url='http://x/api', connected=lambda: True))
        timer = types.SimpleNamespace(start=lambda delay=0: None, stop=lambda: None)
        loop = types.SimpleNamespace(register_timer=lambda f: timer, get_loop_time=lambda: 100.)
        self.methods = {}
        server = types.SimpleNamespace(get_event_loop=lambda: loop, lookup_component=lambda n, d=None: parts.get(n, d),
                                       register_remote_method=self.methods.__setitem__)
        config = types.SimpleNamespace(get_server=lambda: server, getfloat=lambda n, d, minval=0: d)

        async def make():
            sync = self.module.load_component(config)
            await sync.component_init()
            return sync
        self.sync = asyncio.run(make())
        self.server_parts = parts

    def run_(self, call):
        async def go():
            self.sync.lock = asyncio.Lock()
            return await call()
        return asyncio.run(go())


class Sync(Component):
    def test_claim_removes_only_the_tray(self):
        self.run_(lambda: self.methods['spool_sync_claim'](spool_id=7))
        self.assertEqual(self.sent[-1], ('PATCH', 'http://x/api/v1/spool/7', {'extra': {'active_tray': None}}))

    def test_claim_leaves_other_spools_alone_and_survives_errors(self):
        for sid in (6, 8, 99, None, 0):
            self.run_(lambda: self.methods['spool_sync_claim'](spool_id=sid))
        self.assertNotIn('PATCH', [s[0] for s in self.sent])

    def test_lane_is_freed_when_its_spool_is_in_a_tray(self):
        self.assertEqual(self.run_(lambda: self.sync.tick(0.)), 160.)
        self.assertEqual(self.gcode[0], 'SPOOL_SET GATE=0 SPOOLID=0')
        self.assertEqual(len(self.gcode), 2)        # the command and its message, nothing for the others

    def test_tray_name_survives_happy_hares_blanking(self):
        self.sync.pause = 0.
        spool = self.spools[5]
        spool['location'] = 'AMS 1 Tray 1'
        run = self.server_parts['klippy_apis'].run_gcode

        async def blank(script):
            await run(script)
            if script.startswith('SPOOL_SET'):
                self.spools[5] = dict(spool, location='')
        self.server_parts['klippy_apis'].run_gcode = blank
        self.run_(lambda: self.sync.tick(0.))
        self.assertEqual(self.sent[-1], ('PATCH', 'http://x/api/v1/spool/5', {'location': 'AMS 1 Tray 1'}))

    def test_not_during_a_print(self):
        self.state = 'printing'
        self.run_(lambda: self.sync.tick(0.))
        self.assertEqual(self.gcode, [])

    def test_unreachable(self):
        self.spools = None
        self.assertEqual(self.run_(lambda: self.sync.tick(0.)), 160.)
        self.server_parts['spoolman'].connected = lambda: False
        self.run_(lambda: self.sync.tick(0.))
        self.assertEqual(self.gcode, [])


class Presets(Component):
    """What the web page and OrcaSlicer get to see of a lane."""
    def preset(self, vendor, material, name, extra=None):
        filament = dict(vendor={'name': vendor}, material=material, name=name, extra=extra or {})
        return self.module.orca_id(filament, self.table)

    table = json.loads(read('moonraker_components', 'orca_filament_ids.json'))

    def named(self, *args, **kw):
        return self.table.get(self.preset(*args, **kw), [None, None, None])[2]

    def test_brand_product(self):
        self.assertEqual(self.named('Polymaker', 'ABS', 'PolyLite\u2122\xa0ABS Red'), 'PolyLite ABS')
        self.assertEqual(self.named('Polymaker', 'PLA', 'Yellow HT-PLA'), 'Polymaker HT-PLA')
        self.assertEqual(self.named('eSun', 'PLA', 'PLA-Basic Barbie Pink'), 'eSUN PLA-Basic')
        self.assertEqual(self.named('Sunlu', 'PLA+', 'Silver'), 'SUNLU PLA+')

    def test_generic_when_the_maker_has_no_preset(self):
        self.assertEqual(self.named('Sunlu', 'ABS', 'Black'), 'Generic ABS')
        self.assertEqual(self.named('Insignia', 'PLA', 'Matte PLA Blue'), 'Generic PLA Matte')
        self.assertEqual(self.named(None, 'PLA+', 'Silk Brass'), 'Generic PLA Silk')
        self.assertEqual(self.preset('Insignia', 'Unobtainium', 'x'), '')

    def test_choice_by_hand_wins(self):
        self.assertEqual(self.preset('Sunlu', 'ABS', 'Black', {'orca_filament_id': '"P123"'}), 'P123')

    def test_lanes_get_preset_and_colour_and_follow_edits(self):
        written = []

        async def insert_batch(namespace, records):
            written.append(records)

        def attributes(spool):
            return {'color': '', 'name': spool['filament']['name']}
        hh = types.SimpleNamespace(_get_filament_attr=attributes, spool_location={},
                                   database=types.SimpleNamespace(insert_batch=insert_batch))
        self.server_parts['mmu_server'] = hh
        self.sync.hook_happy_hare()
        filament = dict(vendor={'name': 'Polymaker'}, material='PLA', name='PolyLite PLA', multi_color_hexes='FF0000,0000FF')
        self.spools = {6: {'id': 6, 'filament': filament}}
        attr = hh._get_filament_attr(self.spools[6])
        self.assertEqual(attr['color'], 'ff0000')
        hh.spool_location[6] = ('voron', 1, attr)
        self.run_(lambda: hh.database.insert_batch('lane_data', {'lane1': {'spool_id': 6, 'filament_id': 3},
                                                                 'lane2': {'spool_id': None, 'filament_id': None}}))
        self.assertEqual(self.table[written[0]['lane1']['filament_id']][2], 'PolyLite PLA')
        self.assertIsNone(written[0]['lane2']['filament_id'])
        self.mmu = [6]
        for _ in range(2):
            self.run_(lambda: self.sync.check())
        self.assertEqual(self.gcode, ['MMU_SPOOLMAN REFRESH=1 QUIET=1'])
        filament['name'] = 'PolyLite PLA Pro'
        self.run_(lambda: self.sync.check())
        self.assertEqual(len(self.gcode), 2)


class Settings(unittest.TestCase):
    def test_happy_hare_and_moonraker_agree(self):
        """Happy Hare reports an error at every start if its Spoolman mode is on and Moonraker has no [spoolman]."""
        mode = re.search(r'^spoolman_support\s*:\s*(\w+)', read('mmu', 'base', 'mmu.cfg'), re.M).group(1)
        server = re.search(r'^\[spoolman\]\nserver: *\S+\n(?s:.*)^\[spool_sync\]', read('moonraker.conf'), re.M)
        self.assertEqual(mode != 'off', bool(server))
        self.assertIn('\n[include spoolman.cfg]', read('printer.cfg'))


if __name__ == '__main__':
    unittest.main()
