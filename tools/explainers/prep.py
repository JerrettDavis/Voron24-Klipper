# Turns the converted CAD into one library, .cache/kit.blend: this printer's variant, its colours, and a named object for every
# part that moves. 1 Blender unit = 1 mm.   blender -b --factory-startup -P tools/explainers/prep.py
import bpy, os, re, sys
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
GLB = os.path.join(ROOT, '.cache', 'glb')
bpy.ops.wm.read_factory_settings(use_empty=True)
MM = Matrix.Scale(1000., 4)

# ---- materials: a handful, chosen from the CAD colour and the part name ---------------------------------------
LOOK = {  # colour (linear), metallic, roughness
    'black': ((.013, .014, .016), 0., .42), 'accent': ((.012, .40, .47), 0., .4), 'metal': ((.62, .63, .65), 1., .28),
    'dark': ((.03, .03, .033), .7, .4), 'brass': ((.72, .42, .13), 1., .3), 'white': ((.8, .8, .78), 0., .35),
    'rubber': ((.012, .012, .012), 0., .8), 'pcb': ((.01, .09, .05), 0., .4), 'blue': ((.02, .06, .4), 0., .35),
    'pei': ((.33, .20, .09), .25, .62), 'anod': ((.017, .017, .019), .55, .38), 'gold': ((.75, .5, .08), .6, .4),
    'red': ((.5, .02, .01), 0., .5)}


def look(name):
    m = bpy.data.materials.get('k_' + name)
    if m is None:
        c, metal, rough = LOOK[name]
        m = bpy.data.materials.new('k_' + name)
        m.use_nodes = True
        b = m.node_tree.nodes['Principled BSDF']
        b.inputs['Base Color'].default_value = (*c, 1)
        b.inputs['Metallic'].default_value, b.inputs['Roughness'].default_value = metal, rough
    return m


def classify(kit, path, mat):
    if mat is None or not mat.node_tree:
        return 'black'
    r, g, b = mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value[:3]
    leaf = path.rsplit('/', 1)[-1]
    if re.search(r'belt', leaf, re.I) and not re.search('tension|clamp|cover|drive|retain', leaf, re.I):
        return 'rubber'
    if re.search(r'2020|HFSB|=>\[0:1:1:(373|387|416|444)\]', path) and r < .3:
        return 'anod'
    if re.search(r'Flex Sheet', leaf):
        return 'pei'
    if re.search(r'tire|foot', leaf, re.I):
        return 'rubber'
    if kit == 'bt':
        if re.search(r'2020', path):
            return 'anod'
        if re.search(r'fascia|skirt|button|badge|frame_|tray|e_body|motor_mount|Corner_Cover', path):
            return 'black'
        if (round(r, 2), round(g, 2)) == (.48, .37):
            return 'accent'
    if r > .3 and g < .12 and b < .12:
        return 'dark' if re.search(r'MGN|PRODUCT_NAME|NEMA|Stepper|D2F|Heatsink|V7_', path) else 'accent'
    if g > 1.8 * r and g > 1.5 * b and g > .1:
        return 'pcb'
    if b > 1.8 * r and b > .2:
        return 'blue'
    if r > .4 and r > 2. * b:
        return 'brass'
    if max(r, g, b) < .15:
        return 'black'
    if min(r, g, b) > .7:
        return 'white' if re.search(r'PTFE|Bowden|LED|led|diffuser|Panel|gear', leaf) else 'metal'
    return 'metal'


# ---- loading ------------------------------------------------------------------------------------------------
def load(name):
    """[(path, mesh in mm)] of one converted assembly."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(GLB, name + '.glb'))
    bpy.context.view_layer.update()
    new = [o for o in bpy.data.objects if o not in before]
    out = []
    for o in new:
        if o.type != 'MESH':
            continue
        parts, p = [], o
        while p:
            parts.append(p.name)
            p = p.parent
        me = o.data.copy()
        me.transform(MM @ o.matrix_world)
        out.append(('/'.join(reversed(parts)), me))
    for o in new:
        bpy.data.objects.remove(o)
    return out


def box(me):
    co = [v.co for v in me.vertices]
    return Vector([min(c[i] for c in co) for i in range(3)]), Vector([max(c[i] for c in co) for i in range(3)])


def stretch(me, axis, cut, add, long=120., middle=0.):
    """Make the machine longer along one axis: long parts grow, parts beyond the cut move, small parts on the cut move by middle."""
    lo, hi = box(me)
    if hi[axis] <= cut:
        return
    if lo[axis] >= cut:
        d = add
    elif hi[axis] - lo[axis] >= long:
        for v in me.vertices:
            if v.co[axis] > cut:
                v.co[axis] += add
        return
    else:
        d = middle if middle else (add if (lo[axis] + hi[axis]) / 2. > cut else 0.)
    if d:
        off = Vector((0, 0, 0))
        off[axis] = d
        me.transform(Matrix.Translation(off))


def build(kit, parts, drop, groups, origin=None):
    """groups: [(object name, path pattern)], first match wins; the rest becomes <kit>_static."""
    drop = re.compile('|'.join(drop)) if drop else None
    rules = [(n, re.compile(p)) for n, p in groups]
    bins = {}
    for path, me in parts:
        if (drop and drop.search(path)) or not me.vertices:
            continue
        name = next((n for n, r in rules if r.search(path)), 'static')
        if name:
            bins.setdefault(name, []).append((path, me))
    col = bpy.data.collections.new(kit)
    bpy.context.scene.collection.children.link(col)
    for name, items in sorted(bins.items()):
        obs = []
        for path, me in items:
            kinds = [classify(kit, path, m) for m in me.materials] or ['black']
            me.materials.clear() if False else None
            for i, k in enumerate(kinds):
                if me.materials:
                    me.materials[i] = look(k)
                else:
                    me.materials.append(look(k))
            o = bpy.data.objects.new('tmp', me)
            col.objects.link(o)
            obs.append(o)
        bpy.ops.object.select_all(action='DESELECT')
        for o in obs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = obs[0]
        if len(obs) > 1:
            bpy.ops.object.join()
        o = bpy.context.view_layer.objects.active
        o.name = kit + '_' + name
        o.data.name = o.name
        # one slot per material
        seen, remap = [], {}
        for i, m in enumerate(o.data.materials):
            if m not in seen:
                seen.append(m)
            remap[i] = seen.index(m)
        idx = [remap[p.material_index] for p in o.data.polygons]
        o.data.materials.clear()
        for m in seen:
            o.data.materials.append(m)
        o.data.polygons.foreach_set('material_index', idx)
        lo, hi = box(o.data)
        c = (lo + hi) / 2. if name != 'static' else Vector((0, 0, 0))
        o.data.transform(Matrix.Translation(-c))
        o.location = c
        print('KIT %-22s %4d parts %8d faces c=(%.0f,%.0f,%.0f) s=(%.0f,%.0f,%.0f)' % (
            o.name, len(items), len(o.data.polygons), *((lo + hi) / 2.), *(hi - lo)), flush=True)


# ---- the printer: 250 mm CAD grown to 350 -------------------------------------------------------------------------
v = load('voron')
for path, me in v:
    if re.search(r'X Carriage|Panasonic|Omron', path) or not me.vertices:
        continue
    stretch(me, 0, 127., 100., 120., 50.)
    stretch(me, 1, 230., 100., 120.)
    stretch(me, 2, 200., 100., 120.)
# the belt runs that cross the bed have to travel with the X beam
import bmesh
more = []
for path, me in v:
    if re.search(r'/(A|B) Belt', path):
        far = me.copy()
        for m, keep in ((me, False), (far, True)):
            bm = bmesh.new(); bm.from_mesh(m)
            bad = [f for f in bm.faces if (lambda c: (-44 < c.x < 398 and 100 < c.y < 215))(f.calc_center_median()) != keep]
            bmesh.ops.delete(bm, geom=bad, context='FACES')
            bm.to_mesh(m); bm.free()
        more.append((path.replace(' Belt', ' Beltcross'), far))
v += more
build('voron', v, [
    r'Duet3|GTR:|/S6:|SKR|Spider:', r'X Carriage:1/', r'Cable[_ ]Chain', r'IGUS', r'Z_Chain_Guide', r'Z Chain Lower', r'Spool Holder',
    r'Mech Z Endstop', r'Endstop Pod|Microswitch Pod|XY-Endstop|D2F_XY', r'XY Cable Chain Bridge', r'4x3mm PTFE Guide Tube'], [
    ('abelt', r'A Belt:'), ('bbelt', r'B Belt:'), ('abeltx', r'A Beltcross'), ('bbeltx', r'B Beltcross'),
    ('amotor', r'A Drive:1/NEMA17'), ('bmotor', r'B Drive:1/NEMA17'), ('apulley', r'A Drive:1/GT2'), ('bpulley', r'B Drive:1/GT2'),
    ('atension', r'Tensioner A'), ('btension', r'Tensioner B'),
    ('beam', r'/X Axis:1/'), ('gantry', r'/Gantry:1/'),
    ('zbelts', r'/Z Belts:1/'),
    ('zwheel0', r'Z Belt Drive A \(1\):1/.*(80T|20T 9mm|5x60)'), ('zwheel1', r'Z Belt Drive B \(1\):1/.*(80T|20T 9mm|5x60)'),
    ('zwheel2', r'Z Belt Drive A:3/.*(80T|20T 9mm|5x60)'), ('zwheel3', r'Z Belt Drive B:2/.*(80T|20T 9mm|5x60)'),
    ('zmotor0', r'Z Belt Drive A \(1\):1/.*NEMA17'), ('zmotor1', r'Z Belt Drive B \(1\):1/.*NEMA17'),
    ('zmotor2', r'Z Belt Drive A:3/.*NEMA17'), ('zmotor3', r'Z Belt Drive B:2/.*NEMA17'),
    ('bed', r'Bed Components'), ('clear', r'Transparent Panels'), ('opaque', r'Opaque Panels'), ('latch', r'Panels:1/.*Latch'),
    ('exhaust', r'Exhaust Filter'), ('electronics', r'/Electronics:1/|Z Motor|Pi Assembly'), ('skirt', r'/Skirt:1/')])

# ---- the toolhead: Stealthburner + CW2 on Tap, cutting printhead. Origin: nozzle tip ----------------------------------
h = [(p, m) for p, m in load('sb') if not re.search(r'RevoVoron|X-Carriage|ADXL|C_0|R_0|cable_anchor|SOT|DFN|kicad', p)]
h += [('tap/' + p, m) for p, m in load('tap') if not re.search(r'cutting tool|KW10|Photosensor_PCB_v4|Upper_PCB|D2HW', p)]
h += [('printhead/' + n + p, m) for n in ('front', 'back') for p, m in load(n)]
build('head', h, [], [
    ('gear', r'Direct_Drivegear \(1\)|Driveshaft.*Shaft-assembly'), ('idler', r'Part36|Needlebearing \(1\)|stift 3'),
    ('guidler', r'guidler|latch|shuttle|Spring Assembly|BMG Spring'),
    ('tapmove', r'tap/.*(X Carriage Front|MGN9H)'), ('tapfix', r'tap/'), ('hot', r'printhead/'),
    ('motor', r'NEMA14'), ('shroud', r'SB_r2_Shroud'), ('cover', r'Cable_Cover'), ('board', r'NH-SB'), ('extruder', r'CW2.5')])

# ---- the ERCF: 8 gates grown to 12 ---------------------------------------------------------------------------------
P, GROW = 23.1, 4 * 23.1
e = [(p, m) for p, m in load('ercf') if not re.search(
    r'BTT MMB|1\.6b|4\.3b|4\.5b|/6a |/6b|Built in|Drag Chain|LOGO|Voron Logo|NEMA14 \(', p) and m.vertices]
blocks = {}
for path, me in e:
    k = re.search(r'2\.(\d) Filament Block', path)
    if k and int(k[1]) >= 5 and 'Tag Plate' not in path:     # copies of gates 4-7 become 8-11
        blocks.setdefault(int(k[1]) - 1 + 4, []).append((path, me.copy()))
    k = re.search(r"Apron LED (\d)", path)
    if k and int(k[1]) >= 4:
        blocks.setdefault(int(k[1]) + 4, []).append((path, me.copy()))
for path, me in e:
    lo, hi = box(me)
    if re.search(r'Filament Block|Apron', path) or lo.y > 62:
        me.transform(Matrix.Translation((0, GROW, 0)))
    else:
        stretch(me, 1, 62., GROW, 120.)
for gate, items in blocks.items():
    e += [(re.sub(r'2\.\d Filament Block \d', 'G%d Filament Block' % gate, p), m) for p, m in items]
gate_of = [(g, r'2\.%d Filament Block' % (g + 1) if g < 8 else r'G%d Filament Block' % g) for g in range(12)]
build('ercf', e, [], [
    ('servoarm', r'servo_arm'), ('door', r'4\.4 Selector Door'),
    ('encgear', r'4\.5a.*Direct_Drivegear'), ('ptfe', r'4\.5a.*PTFE Tube'), ('encoder', r'4\.5a'), ('servo', r'4\.3a'), ('cart', r'4\.1 '),
    ('knob', r'Knob|80T_Wheel'), ('shaft', r'5mm D Rod|D Rod|BondTech Direct')] +
    [('hat%d' % g, r + r'.*Tophat') for g, r in gate_of] + [('block%d' % g, r) for g, r in gate_of] +
    [('gearmotor', r'1\.6a'), ('gearbox', r'/1\. Gear Box:1/1\.[2378]'), ('endblock', r'3\. End Block'), ('axis', r'5\. Linear')])

# ---- one BoxTurtle ----------------------------------------------------------------------------------------------------
b = [(p, m) for p, m in load('bt') if not re.search(
    r'Option_Parts|cut_tools|RFID|hub_buffer|diffuser_multi-part|spooler_cover \(1\)|frame_left_x4 \(1\):|lid blank|multi-body|'
    r'Panel_Spacer|D2F_Pin|Desiccant', p) and m.vertices]
extra = []
for path, me in b:          # only two lanes have their feeder in the CAD
    if 'Apex_A (1)' in path:
        c = me.copy(); c.transform(Matrix.Translation((-90, 0, 0))); extra.append((path.replace('Lane2:1', 'Lane1:1'), c))
    if 'Apex_B (1)' in path:
        c = me.copy(); c.transform(Matrix.Translation((90, 0, 0))); extra.append((path.replace('Lane3:1', 'Lane4:1'), c))
b += extra
lanes = []
for n in range(1, 5):
    L = r'/Lane%d:1/.*' % n
    lanes += [('trigger%d' % n, L + r'(trigger_depressor|Hardware.*6x3 Magnet)'),
              ('wheel%d' % n, L + r'E-Spooler.*(new_wheel|Tire|wheel_hub|spindle_set|5x60 Shaft|MR148)'), ('pinion%d' % n, L + r'Spur Gear \(12'),
              ('roller%d' % n, L + r'(Roller|Idler:)'), ('cover%d' % n, L + r'(spooler_cover|Lightbox|LED_Ret|led_diff)'),
              ('entry%d' % n, L + r'D2F-L'), ('exit%d' % n, L + r'(Omron D2HW)'), ('inlet%d' % n, L + r'Bowden_Inlet'),
              ('fgear%d' % n, L + r'Orbiter_Gears'), ('fcover%d' % n, L + r'(Smol Spacer|Motor_Plate|LDO-36|Guidler|Tensioner)'),
              ('fbody%d' % n, L + r'Apex'), ('tray%d' % n, L + r'unified_tray'), ('spooler%d' % n, L + r'E-Spooler')]
build('bt', b, [], lanes + [('skirt', r'/Skirts:1/'), ('corner', r'/Corners:1/')])

for m in list(bpy.data.materials):
    if not m.name.startswith('k_') and not m.users:
        bpy.data.materials.remove(m)
bpy.ops.outliner.orphans_purge(do_recursive=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(ROOT, '.cache', 'kit.blend'), compress=False)
print('saved')
