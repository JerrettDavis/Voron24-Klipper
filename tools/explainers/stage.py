# The studio every explainer is filmed in: light, camera, arrows, filament, and access to the model library.
# Scenes work in millimetres. A scene is a function that builds things and returns update(t), t going 0..1 over the clip.
import bpy, math, os
from mathutils import Matrix, Vector, Euler, Quaternion

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
KIT = os.path.join(ROOT, '.cache', 'kit.blend')
V = lambda *a: Vector(a)


# ---- time ------------------------------------------------------------------------------------------------
def ramp(t, a, b):
    """0 before a, 1 after b, smooth in between."""
    if b <= a:
        return float(t >= a)
    x = min(1., max(0., (t - a) / (b - a)))
    return x * x * (3. - 2. * x)


def lin(t, a, b):
    return min(1., max(0., (t - a) / (b - a)))


def pulse(t, a, b, edge=.04):
    return ramp(t, a, a + edge) * (1. - ramp(t, b - edge, b))


def mix(a, b, k):
    return a + (b - a) * k


def path(points, t):
    """points [(time, value)], smooth between them."""
    for (t0, a), (t1, b) in zip(points, points[1:]):
        if t <= t1:
            return mix(a, b, ramp(t, t0, t1))
    return points[-1][1]


# ---- materials -------------------------------------------------------------------------------------------
def mat(name, color, rough=.45, metal=0., glow=0., alpha=1., trans=0.):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value, b.inputs['Metallic'].default_value = rough, metal
    b.inputs['Alpha'].default_value = alpha
    b.inputs['Transmission Weight'].default_value = trans
    if glow:
        b.inputs['Emission Color'].default_value = (*color, 1)
        b.inputs['Emission Strength'].default_value = glow
    return m


AMBER = (1., .21, .0)
TEAL = (.012, .40, .47)
amber = lambda: mat('amber', AMBER, .5, 0., .32)
green = lambda: mat('green', (.02, .42, .07), .5, 0., .25)
red = lambda: mat('red', (.75, .02, .01), .5, 0., .3)
steel = lambda: mat('steel', (.62, .63, .65), .28, 1.)
brass = lambda: mat('brass', (.75, .47, .16), .28, 1.)
paper = lambda: mat('paper', (.86, .86, .84), .8)
ptfe = lambda: mat('ptfe', (.85, .87, .88), .25, 0., 0., .32)
skin = lambda c=(.9, .25, .02): mat('fil_%.2f_%.2f_%.2f' % c, c, .35)


def fade(ob, k):
    """Show an object only while k > .5 (materials are shared, so nothing is really faded)."""
    ob.hide_render = k <= .5


# ---- objects ----------------------------------------------------------------------------------------------
def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


def mesh(name, verts, faces, material, smooth=False):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], faces)
    me.materials.append(material)
    if smooth:
        me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.update()
    return link(bpy.data.objects.new(name, me))


def cube(size, at, material, bevel=0., name='box'):
    x, y, z = [s / 2. for s in size]
    v = [(i * x, j * y, k * z) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
    o = mesh(name, v, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], material)
    o.location = at
    if bevel:
        b = o.modifiers.new('b', 'BEVEL')
        b.width, b.segments = bevel, 3
    return o


def lathe(profile, material, at=(0, 0, 0), cut=360., axis='Z', seg=96, name='lathe', close=True):
    """Turned part from [(radius, height)]. cut < 360 leaves it open so one can look inside."""
    n = max(8, int(seg * cut / 360.))
    full = cut >= 360.
    rings = n if full else n + 1
    v, f, m = [], [], len(profile)
    for i in range(rings):
        a = math.radians(cut) * i / n
        v += [(r * math.cos(a), r * math.sin(a), z) for r, z in profile]
    for i in range(n):
        j = (i + 1) % rings
        for k in range(m if close else m - 1):
            q = (k + 1) % m
            f.append((i * m + k, j * m + k, j * m + q, i * m + q))
    if not full and close:
        f += [tuple(range(m)), tuple(reversed(range(n * m, n * m + m)))]
    o = mesh(name, v, f, material)
    o.location = at
    if axis == 'X':
        o.rotation_euler = (0, math.pi / 2, 0)
    if axis == 'Y':
        o.rotation_euler = (-math.pi / 2, 0, 0)
    o.data.polygons.foreach_set('use_smooth', [True] * len(o.data.polygons))
    mod = o.modifiers.new('e', 'EDGE_SPLIT')
    mod.split_angle = math.radians(35)
    return o


def rod(r, length, at, material, axis='Z', seg=48, name='rod'):
    return lathe([(0., -length / 2.), (r, -length / 2.), (r, length / 2.), (0., length / 2.)], material, at, 360., axis, seg, name, False)


def tube(points, r, material, name='tube', smooth=True, res=10):
    """Round wire through points. o.data.bevel_factor_start / _end show a part of it (0..1 of its length)."""
    c = bpy.data.curves.new(name, 'CURVE')
    c.dimensions, c.bevel_depth, c.bevel_resolution, c.use_fill_caps = '3D', r, 6, True
    c.resolution_u = res
    c.bevel_factor_mapping_start = c.bevel_factor_mapping_end = 'SPLINE'
    if smooth and len(points) > 2:
        s = c.splines.new('NURBS')
        s.points.add(len(points) - 1)
        for p, q in zip(s.points, points):
            p.co = (*q, 1)
        s.use_endpoint_u, s.order_u = True, 4
    else:
        s = c.splines.new('POLY')
        s.points.add(len(points) - 1)
        for p, q in zip(s.points, points):
            p.co = (*q, 1)
    c.materials.append(material)
    return link(bpy.data.objects.new(name, c))


def arrow(length, material=None, r=None, name='arrow'):
    """Flat 3D arrow along +X from the origin, thick enough to read on a 5 inch screen."""
    w = r or length * .09
    h, l = w * 2.3, length - w * 3.2
    p = [(0, -w), (l, -w), (l, -h), (length, 0), (l, h), (l, w), (0, w)]
    d = w * .55
    v = [(x, y, -d) for x, y in p] + [(x, y, d) for x, y in p]
    n = len(p)
    f = [tuple(reversed(range(n))), tuple(range(n, 2 * n))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    o = mesh(name, v, f, material or amber())
    b = o.modifiers.new('b', 'BEVEL')
    b.width, b.segments = d * .5, 3
    return o


def turn_arrow(radius, sweep=270., material=None, w=None, name='turn'):
    """Round arrow in the XY plane, anticlockwise."""
    w = w or radius * .13
    n, d = 48, w * .55
    a1 = math.radians(sweep)
    v, f = [], []
    for i in range(n + 1):
        a = a1 * i / n
        for rr in (radius - w, radius + w):
            for z in (-d, d):
                v.append((rr * math.cos(a), rr * math.sin(a), z))
    for i in range(n):
        k, q = i * 4, i * 4 + 4
        f += [(k, k + 2, q + 2, q), (k + 1, q + 1, q + 3, k + 3), (k, q, q + 1, k + 1), (k + 2, k + 3, q + 3, q + 2)]
    f.append((0, 1, 3, 2))
    s = len(v)
    tip = a1 + w * 3.6 / radius
    for z in (-d, d):
        v += [((radius - 2.4 * w) * math.cos(a1), (radius - 2.4 * w) * math.sin(a1), z),
              ((radius + 2.4 * w) * math.cos(a1), (radius + 2.4 * w) * math.sin(a1), z),
              (radius * math.cos(tip), radius * math.sin(tip), z)]
    f += [(s, s + 2, s + 1), (s + 3, s + 4, s + 5), (s, s + 1, s + 4, s + 3), (s + 1, s + 2, s + 5, s + 4), (s + 2, s, s + 3, s + 5)]
    return mesh(name, v, f, material or amber())


def aim(ob, direction, up=(0, 0, 1)):
    """Point an arrow (+X) along a direction, its flat face toward up."""
    x = Vector(direction).normalized()
    z = (Vector(up) - x * Vector(up).dot(x))
    z = z.normalized() if z.length > 1e-6 else x.orthogonal().normalized()
    ob.rotation_euler = Matrix((x, z.cross(x), z)).transposed().to_euler()
    return ob


def spool(at, material, radius=100., width=60., fill=.85, axis='X', side=None):
    """Filament spool with visible windings, centre at `at`. Returns an empty to turn."""
    e = link(bpy.data.objects.new('spool', None))
    e.location = at
    card = side or mat('card', (.42, .27, .14), .85)
    parts = []
    rim = [(27., 0.), (radius, 0.), (radius, 2.2), (27., 2.2)]
    for z in (-width / 2., width / 2. - 2.2):
        parts.append(lathe([(r, h + z) for r, h in rim], card))
    parts.append(lathe([(27., -width / 2.), (30., -width / 2.), (30., width / 2.), (27., width / 2.)], card))
    top, prof, n = mix(40., radius - 6., fill), [], 24
    for i in range(n):       # wavy surface: the windings
        z0 = mix(-width / 2. + 2.5, width / 2. - 2.5, i / n)
        dz = (width - 5.) / n
        prof += [(top - .9, z0), (top, z0 + dz * .3), (top, z0 + dz * .7)]
    parts.append(lathe([(30., -width / 2. + 2.5)] + prof + [(30., width / 2. - 2.5)], material))
    for k in range(6):       # holes make turning visible
        a = math.radians(60 * k)
        for z in (-width / 2. - .15, width / 2. + .15):
            h = rod(radius * .055, .3, (radius * .88 * math.cos(a), radius * .88 * math.sin(a), z), mat('hole', (.02, .02, .02), .9))
            parts.append(h)
    for p in parts:
        p.parent = e
    if axis == 'X':
        e.rotation_euler = (0, math.pi / 2, 0)
    if axis == 'Y':
        e.rotation_euler = (math.pi / 2, 0, 0)
    return e


# ---- the model library --------------------------------------------------------------------------------------
class Kit:
    """Parts of the library, moved as groups. kit['name'] is one object; group() parents several to an empty."""
    def __init__(self, *want, skip=()):
        import fnmatch
        with bpy.data.libraries.load(KIT, link=False) as (src, dst):
            dst.objects = [n for n in src.objects if any(fnmatch.fnmatch(n, w) for w in want)
                           and not any(fnmatch.fnmatch(n, s) for s in skip)]
        self.ob = {}
        for o in dst.objects:
            link(o)
            self.ob[o.name.split('.')[0]] = o
        self.home = {n: (o.location.copy(), o.rotation_euler.copy()) for n, o in self.ob.items()}

    def __getitem__(self, name):
        return self.ob[name]

    def names(self, pattern):
        import fnmatch
        return [n for n in self.ob if fnmatch.fnmatch(n, pattern)]

    def group(self, *patterns, at=(0, 0, 0), pivot=(0, 0, 0)):
        """Parent the matching parts to an empty at `pivot` (model coordinates), then put that empty at `at`."""
        e = link(bpy.data.objects.new('group', None))
        for p in patterns:
            for n in self.names(p):
                o = self.ob[n]
                if o.parent is None:
                    o.parent = e
                    o.location = o.location - Vector(pivot)
        e.location = at
        return e

    def paint(self, name, material):
        o = self.ob[name]
        for i in range(len(o.material_slots)):
            o.material_slots[i].link = 'OBJECT'
            o.material_slots[i].material = material

    def tint(self, name, material, only=None):
        """Remember the normal look and return set(on)."""
        o = self.ob[name]
        old = [s.material for s in o.material_slots]
        for s, m in zip(o.material_slots, old):
            s.link = 'OBJECT'
            s.material = m

        def put(on):
            for s, m in zip(o.material_slots, old):
                s.material = material if on and (only is None or m.name.split('.')[0] in only) else m
        return put

    def hide(self, *patterns):
        for p in patterns:
            for n in self.names(p):
                self.ob[n].hide_render = True


# ---- light and camera ------------------------------------------------------------------------------------------
class Shot:
    """Camera on a slow arc round a point. scale: about how many mm the picture is wide."""
    def __init__(self, target, scale, yaw=-35., pitch=22., sway=6., lens=60., floor=None, dof=0.):
        sc = bpy.context.scene
        self.cam = link(bpy.data.objects.new('cam', bpy.data.cameras.new('cam')))
        sc.camera = self.cam
        self.cam.data.lens, self.cam.data.sensor_width = lens, 36.
        self.target, self.scale, self.yaw, self.pitch, self.sway = Vector(target), scale, yaw, pitch, sway
        self.cam.data.clip_start, self.cam.data.clip_end = scale * .02, scale * 60.
        if dof:
            self.cam.data.dof.use_dof, self.cam.data.dof.aperture_fstop = True, dof
        self.lights(floor)
        self.place(0.)

    def place(self, t, target=None, scale=None, yaw=None, pitch=None):
        T = Vector(target) if target is not None else self.target
        s = scale or self.scale
        y = math.radians((self.yaw if yaw is None else yaw) + self.sway * math.sin(2 * math.pi * t))
        p = math.radians(self.pitch if pitch is None else pitch)
        d = s * self.cam.data.lens / 36.
        off = Vector((math.sin(y) * math.cos(p), -math.cos(y) * math.cos(p), math.sin(p))) * d
        self.cam.location = T + off
        self.cam.rotation_euler = (-off).to_track_quat('-Z', 'Y').to_euler()
        self.cam.data.dof.focus_distance = d

    def lights(self, floor):
        sc, s, T = bpy.context.scene, self.scale, self.target
        w = bpy.data.worlds.new('studio')
        sc.world = w
        w.use_nodes = True
        nt = w.node_tree
        # soft vertical gradient for light and reflections; the camera sees a flat backdrop
        geo, sep = nt.nodes.new('ShaderNodeTexCoord'), nt.nodes.new('ShaderNodeSeparateXYZ')
        r = nt.nodes.new('ShaderNodeValToRGB')
        r.color_ramp.elements[0].position, r.color_ramp.elements[0].color = .35, (.30, .32, .35, 1)
        r.color_ramp.elements[1].position, r.color_ramp.elements[1].color = .85, (1., 1., 1., 1)
        m = nt.nodes.new('ShaderNodeMapRange')
        m.inputs['From Min'].default_value = -1.
        nt.links.new(geo.outputs['Generated'], sep.inputs[0])
        nt.links.new(sep.outputs['Z'], m.inputs['Value'])
        nt.links.new(m.outputs[0], r.inputs[0])
        bg = nt.nodes['Background']
        nt.links.new(r.outputs[0], bg.inputs[0])
        bg.inputs[1].default_value = .75
        back = nt.nodes.new('ShaderNodeBackground')
        back.inputs[0].default_value, back.inputs[1].default_value = (*BACKDROP, 1), 1.
        lp, mx = nt.nodes.new('ShaderNodeLightPath'), nt.nodes.new('ShaderNodeMixShader')
        nt.links.new(lp.outputs['Is Camera Ray'], mx.inputs[0])
        nt.links.new(bg.outputs[0], mx.inputs[1])
        nt.links.new(back.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], nt.nodes['World Output'].inputs[0])

        yaw = math.radians(self.yaw)
        for dyaw, up, size, watt in ((-55., .9, .9, 5.), (65., .55, .6, 2.6), (170., 1.0, .8, 5.)):
            a = yaw + math.radians(dyaw)
            at = T + Vector((math.sin(a), -math.cos(a), up)) * s * 1.5
            d = bpy.data.lights.new('key', 'AREA')
            d.shape, d.size = 'DISK', s * size
            d.energy = watt * s * s * 1.
            o = link(bpy.data.objects.new('key', d))
            o.location = at
            o.rotation_euler = (T - at).to_track_quat('-Z', 'Y').to_euler()
        if floor is not None:
            f = mesh('floor', [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1, 2, 3)], mat('floor', BACKDROP, .9))
            f.scale = (s * 40,) * 3
            f.location = (T.x, T.y, floor)
            f.is_shadow_catcher = True


BACKDROP = (.60, .64, .67)


# ---- filament and tools -----------------------------------------------------------------------------------------
class Track:
    """A path filament follows. at(s) is the point s mm along it."""
    def __init__(self, points, n=24):
        P = [Vector(p) for p in points]
        P = [P[0] * 2 - P[1]] + P + [P[-1] * 2 - P[-2]]
        self.pts = []
        for a, b, c, d in zip(P, P[1:], P[2:], P[3:]):       # Catmull-Rom
            for i in range(n):
                t = i / n
                self.pts.append(.5 * ((2 * b) + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
        self.pts.append(P[-2])
        self.s = [0.]
        for a, b in zip(self.pts, self.pts[1:]):
            self.s.append(self.s[-1] + (b - a).length)
        self.length = self.s[-1]

    def at(self, s):
        import bisect
        s = min(self.length, max(0., s))
        i = min(len(self.pts) - 2, max(0, bisect.bisect_right(self.s, s) - 1))
        d = self.s[i + 1] - self.s[i]
        return self.pts[i].lerp(self.pts[i + 1], (s - self.s[i]) / d if d else 0.)

    def tube(self, r, material, name='track'):
        return tube(self.pts, r, material, name, smooth=False)


class Strand:
    """Filament along a Track from mm a to mm b, with rings painted on it so that one sees it move."""
    def __init__(self, track, r, material, rings=14., ring=None):
        self.t, self.o = track, track.tube(r, material, 'strand')
        self.gap = rings
        ring = ring or mat('ringmark', (1., .75, .45), .5)
        self.rings = [rod(r * 1.06, r * 2.2, (0, 0, 0), ring, seg=24) for _ in range(int(track.length / rings) + 2)] if rings else []

    def show(self, a, b, moved=0.):
        L = self.t.length
        self.o.data.bevel_factor_start, self.o.data.bevel_factor_end = max(0., a / L), min(1., b / L)
        fade(self.o, float(b - a > .3))
        for i, q in enumerate(self.rings):
            s = (moved % self.gap) + i * self.gap
            ok = a + 1.5 < s < b - 1.5
            fade(q, float(ok))
            if ok:
                q.location = self.t.at(s)
                q.rotation_euler = (self.t.at(s + .5) - self.t.at(s - .5)).to_track_quat('Z', 'Y').to_euler()


def words(text, size, at, material, rot=(math.pi / 2, 0, 0)):
    c = bpy.data.curves.new('text', 'FONT')
    c.body, c.size, c.align_x, c.align_y, c.extrude = text, size, 'CENTER', 'CENTER', .1
    c.materials.append(material)
    o = link(bpy.data.objects.new('text', c))
    o.location, o.rotation_euler = at, rot
    return o


def ruler(length, width=22., every=50):
    """Steel ruler from 0 along +X, scale on its front edge, face toward -Y. Returns an empty."""
    e = link(bpy.data.objects.new('ruler', None))
    ink = mat('ink', (.01, .01, .012), .6)
    parts = [cube((length + 6, .9, width), (length / 2., 0, 0), mat('rulersteel', (.78, .79, .80), .45, .35), .3)]
    for mm in range(0, int(length) + 1, 5):
        h = width * (.42 if mm % every == 0 else .28 if mm % 10 == 0 else .16)
        parts.append(cube((.9 if mm % 10 == 0 else .5, .2, h), (mm, -.5, width / 2. - h / 2.), ink))
        if mm % every == 0:
            parts.append(words(str(mm), width * .42, (mm, -.6, -width * .24), ink))
    for p in parts:
        p.parent = e
    return e


def glass(name='glass', tint=(.55, .68, .72), alpha=.13):
    return mat(name, tint, .25, 0., 0., alpha)


def snips():
    """Flush cutters, blades closing at the origin, handles toward -Z. Returns (empty, open(0..1))."""
    e = link(bpy.data.objects.new('snips', None))
    halves = []
    for s in (-1, 1):
        h = link(bpy.data.objects.new('half', None))
        h.parent = e
        h.location.z = -22
        blade = mesh('blade', [(0, -2, 22), (0, 2, 22), (s * 1.2, -2, 24), (s * 1.2, 2, 24), (s * 9, -3, 6), (s * 9, 3, 6), (0, -3, 0), (0, 3, 0)],
                     [(0, 1, 3, 2), (2, 3, 5, 4), (4, 5, 7, 6), (6, 7, 1, 0), (0, 2, 4, 6), (1, 7, 5, 3)], steel())
        grip = tube([(s * 4, 0, 2), (s * 11, 0, -14), (s * 17, 0, -40), (s * 13, 0, -72)], 5, mat('grip', (.65, .03, .02), .45))
        blade.parent = grip.parent = h
        halves.append((h, s))
    rod(6, 8, (0, 0, -22), steel(), 'Y').parent = e

    def put(k):
        for h, s in halves:
            h.rotation_euler = (0, s * math.radians(16) * k, 0)
    return e, put
