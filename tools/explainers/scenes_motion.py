# Printer: homing, levelling, vibration, heat.
import math, random
from scenes import clip
from stage import *

PARK = Vector((177., 115., 27.))        # nozzle of the gantry as drawn in the CAD, bed surface is z = 0
FREE = ('voron_clear', 'voron_electronics', 'voron_latch', 'voron_exhaust')


class Printer:
    """The whole machine. move() places the nozzle in bed coordinates and takes beam, belts and gantry along."""
    def __init__(self, skip=FREE, light=True):
        self.k = k = Kit('voron_*', 'head_*', skip=skip)
        self.z = link(bpy.data.objects.new('gz', None))
        self.z.location = (177, 217, 80)
        self.y = link(bpy.data.objects.new('gy', None))
        self.x = link(bpy.data.objects.new('gx', None))
        self.y.parent, self.x.parent = self.z, self.y
        off = self.z.location.copy()
        for n in ('gantry', 'amotor', 'bmotor', 'apulley', 'bpulley', 'atension', 'btension', 'abelt', 'bbelt'):
            self.into('voron_' + n, self.z, off)
        for n in ('beam', 'abeltx', 'bbeltx'):
            self.into('voron_' + n, self.y, off)
        for n in k.names('head_*'):
            o = k[n]
            o.parent = self.x
            o.location = o.location + PARK - off
        self.off = off

    def into(self, n, parent, off):
        o = self.k[n]
        o.parent = parent
        o.location = o.location - off

    def move(self, x, y, z=27., roll=0., tilt=0.):
        self.x.location.x = x - PARK.x
        self.y.location.y = y - PARK.y
        self.z.location.z = self.off.z + z - PARK.z
        self.z.rotation_euler = (math.radians(tilt), math.radians(roll), 0)


def bed(size=(400, 400), at=(0, 0), thick=2.):
    cube((*size, thick), (*at, -thick / 2.), mat('pei', (.36, .22, .10), .6, .2), .5)
    cube((*size, 6), (*at, -thick - 3.2), mat('plate', (.5, .5, .52), .4, .8))


def nozzle(at=(0, 0, 0), block=True, cut=360., heat=0.):
    """Brass nozzle with heater block, tip at `at`. Returns an empty."""
    e = link(bpy.data.objects.new('nozzle', None))
    parts = [lathe([(.2, 0), (.55, 0), (1.9, 1.7), (1.9, 2.2), (3.4, 2.4), (3.4, 5.4), (.9, 5.4), (.9, 1.8), (.2, .9)], brass(), cut=cut)]
    if block:
        c = mat('block', (.55, .36, .20), .35, .9)
        parts.append(cube((23, 16, 10), (4, 0, 10.5), c, .8))
        parts.append(lathe([(.95, 15.5), (2.2, 15.5), (2.2, 19), (11, 19), (11, 21)] + [(r, 21 + 2 * i + d) for i in range(6) for r, d in ((7, 0), (7, 1), (11, 1), (11, 2))] + [(.95, 33)],
                           mat('sink', (.06, .06, .065), .35, .8)))
    for p in parts:
        p.parent = e
    e.location = at
    return e


# ---- whole printer ---------------------------------------------------------------------------------------------------
@clip('overview', 6, "Your printer: Voron 2.4 with Stealthburner and Tap.")
def overview():
    p = Printer(skip=('voron_electronics', 'voron_clear'))
    shot = Shot((177, 215, 165), 1330, -33, 15, 7, floor=-145)

    def update(t):
        a = 2 * math.pi * t
        p.move(177 + 70 * math.cos(a), 170 + 70 * math.sin(a), 30)
        shot.place(t)
    return update


@clip('sensors', 6, "The wizard reads every sensor and motor driver. Nothing moves.",
      [(.04, .24, "Motor drivers", .5, .08, 'info'), (.28, .48, "Toolhead: probe, accelerometer", .5, .08, 'info'),
       (.52, .72, "Bed temperature", .5, .08, 'info'), (.76, .97, "Z motors", .5, .08, 'info')])
def sensors():
    p = Printer()
    p.move(177, 150, 60)
    glow = [([p.k.tint('voron_amotor', amber()), p.k.tint('voron_bmotor', amber())], .02),
            ([p.k.tint(n, amber()) for n in ('head_board', 'head_tapfix', 'head_tapmove', 'head_motor', 'head_shroud')], .26),
            ([p.k.tint('voron_bed', amber())], .50), ([p.k.tint('voron_zmotor%d' % i, amber()) for i in range(4)], .74)]
    p.k.hide('voron_skirt', 'voron_opaque')
    shot = Shot((177, 210, 140), 900, 30, 24, 5, floor=-145)

    def update(t):
        for puts, at in glow:
            for f in puts:
                f(at <= t < at + .23)
        shot.place(t)
    return update


@clip('motors', 8, "One motor at a time moves 1 mm. The glowing one is the one that should respond.",
      [(.02, .22, "Motor A, rear right", .5, .08, 'info'), (.24, .44, "Motor B, rear left", .5, .08, 'info'),
       (.46, .74, "The four Z motors", .5, .08, 'info'), (.76, .98, "Extruder", .5, .08, 'info')])
def motors():
    p = Printer(skip=FREE + ('voron_opaque', 'voron_skirt'))
    k = p.k
    order = [('voron_amotor', .02, .22), ('voron_bmotor', .24, .44)] + [('voron_zmotor%d' % i, .46 + .07 * i, .53 + .07 * i) for i in range(4)] + [('head_motor', .76, .98)]
    tints = [(k.tint(n, amber()), a, b) for n, a, b in order]
    arrows = []
    for n, a, b in order:
        q = turn_arrow(34)
        if n.startswith('head'):
            q.scale = (.7,) * 3
        arrows.append((q, n, a, b))
    shot = Shot((177, 215, 100), 860, 0, 34, 0, floor=-145)

    def update(t):
        jig = math.sin(t * 2 * math.pi * 24)
        p.move(177 + (3 * jig if t < .45 else 0), 170 + (3 * jig if t < .45 else 0), 60 + (2 * jig if .46 < t < .74 else 0))
        bpy.context.view_layer.update()
        for f, a, b in tints:
            f(a <= t < b)
        for q, n, a, b in arrows:
            fade(q, float(a <= t < b))
            c = k[n].matrix_world.translation
            if n.startswith('voron_z'):
                front = k[n].location.y < 200
                q.location = c + Vector((0, -46 if front else 46, 0))
                q.rotation_euler = (math.pi / 2, t * 12, 0)
                q.rotation_euler = Euler((math.pi / 2, 0, 0)).to_matrix().to_euler()
                q.rotation_euler.rotate_axis('Z', jig * .5)
            elif n.startswith('head'):
                q.location = c + Vector((0, 26, 0))
                q.rotation_euler = (math.pi / 2, 0, 0)
                q.rotation_euler.rotate_axis('Z', jig * .5)
            else:
                q.location = c + Vector((0, 0, 52))
                q.rotation_euler = (0, 0, jig * .5)
        yaw = path([(0, 152), (.22, 152), (.26, 208), (.42, 208), (.50, 335), (.59, 382), (.62, 385), (.67, 510), (.73, 560), (.79, 510), (.96, 510), (1, 512)], t)
        shot.place(0, target=(177, 250, path([(0, 60), (.42, 60), (.50, -20), (.73, -20), (.78, 100), (.95, 100), (1, 60)], t)), yaw=yaw,
                   pitch=path([(0, 34), (.44, 34), (.52, 6), (.73, 6), (.78, 30), (1, 34)], t),
                   scale=path([(0, 830), (.42, 830), (.50, 1000), (.74, 1000), (.80, 480), (.95, 480), (1, 830)], t))
    return update


@clip('homing', 7, "The head runs to the back right corner until the motors feel the frame. Five times for X, five for Y.",
      [(.05, .45, "X", .5, .08, 'info'), (.52, .95, "Y", .5, .08, 'info')])
def homing():
    p = Printer()
    ax, ay = aim(arrow(120), (1, 0, 0)), aim(arrow(120), (0, 1, 0))
    stop = p.k.tint('voron_beam', amber())
    shot = Shot((190, 200, 110), 820, -28, 38, 3, floor=-145)

    def update(t):
        x = path([(0, 230), (.10, 230), (.18, 338), (.22, 250), (.30, 338), (.34, 250), (.42, 338), (.48, 250), (.96, 250), (1, 230)], t)
        y = path([(0, 180), (.52, 180), (.60, 330), (.65, 235), (.73, 330), (.78, 235), (.86, 330), (.92, 330), (1, 180)], t)
        p.move(x, y, 45)
        ax.location, ay.location = (x - 60, y - 90, 80), (x + 75, y - 110, 80)
        fade(ax, pulse(t, .06, .47, .001))
        fade(ay, pulse(t, .53, .93, .001))
        shot.place(t)
    return update


@clip('level', 8, "The probe measures near all four corners. The Z motors then level the gantry.",
      [(.03, .55, "Measuring the four corners", .5, .08, 'info'), (.60, .97, "Level", .5, .08, 'good')])
def level():
    p = Printer(skip=FREE + ('voron_opaque',))
    pts = [(55, 60), (55, 290), (300, 290), (300, 60)]
    marks = [rod(11, 2.5, (x, y, 1.5), amber()) for x, y in pts]
    ups = [aim(arrow(95), (0, 0, 1 if i in (0, 1) else -1), (0, -1, 0)) for i in range(4)]
    for a, (x, y) in zip(ups, ((-115, -30), (-115, 465), (470, 465), (470, -30))):
        a.location = (x, y, 60 if x < 0 else 175)
        a.scale = (1.15,) * 3
    shot = Shot((177, 215, 95), 880, -24, 17, 2, floor=-145)

    def update(t):
        k = min(3, int(t / .135))
        f = (t - k * .135) / .135 if t < .54 else 1.
        a, b = pts[max(0, k - 1)], pts[k]
        go = ramp(f, 0, .5)
        x, y = (mix(a[0], b[0], go), mix(a[1], b[1], go)) if t < .54 else (mix(300, 177, ramp(t, .56, .72)), mix(60, 170, ramp(t, .56, .72)))
        if t > .95:
            x, y = mix(177, 55, ramp(t, .95, 1.)), mix(170, 60, ramp(t, .95, 1.))
        dip = pulse(f, .55, .98, .18) if t < .54 else 0
        off = 1. - ramp(t, .57, .74) + ramp(t, .95, 1.)
        p.move(x, y, 32 - 14 * dip, roll=3.2 * off, tilt=0)
        for i, m in enumerate(marks):
            fade(m, float(t > (i + .7) * .135 and t < .97))
        for a in ups:
            fade(a, float(.55 < t < .74))
        shot.place(t)
    return update


@clip('bed_clear', 5, "Nothing may lie on the bed: no print, no clips, no blob of plastic.",
      [(.02, .42, "Not empty", .5, .08, 'bad'), (.60, .98, "Empty and clean", .5, .08, 'good')])
def bed_clear():
    p = Printer(skip=FREE + ('voron_opaque',))
    p.move(177, 300, 130)
    c = mat('print', (.8, .12, .05), .5)
    things = [cube((50, 50, 34), (0, 0, 17), c, 2), lathe([(30, 0), (34, 0), (34, 46), (30, 46)], c, (70, -46, 0))]
    e = link(bpy.data.objects.new('things', None))
    for o in things:
        o.parent = e
    up = aim(arrow(90), (0, 0, 1), (0, -1, 0))
    shot = Shot((177, 160, 60), 620, -28, 32, 3, floor=-145)

    def update(t):
        k = ramp(t, .28, .55)
        e.location = (150, 140, 260 * k)
        e.scale = (1 - .999 * ramp(t, .46, .58),) * 3
        up.location = (185, 110, 70 + 60 * k)
        fade(up, float(.12 < t < .48))
        shot.place(t)
    return update


@clip('tap', 6, "The whole head slides up a little when the nozzle touches: that is the probe. It must drop back by itself.",
      [(.10, .42, "Push up", .5, .08, 'info'), (.52, .95, "It falls back freely", .5, .08, 'good')])
def tap():
    k = Kit('head_*')
    move = link(bpy.data.objects.new('m', None))
    for n in k.names('head_*'):
        if n != 'head_tapfix':
            k[n].parent = move
    cube((230, 20, 20), (0, 66, 51), mat('beam', (.017, .017, .019), .4, .5), .6)
    cube((230, 7, 11), (0, 54, 51), steel(), .4)
    cube((44, 11, 27), (0, 50, 51), steel(), .6)
    nozzle((0, 0, 0), block=False).parent = move
    up = aim(arrow(40), (0, 0, 1), (-1, -1, 0))
    shot = Shot((0, 15, 45), 290, -58, 8, 4)

    def update(t):
        z = 7 * (ramp(t, .10, .32) - ramp(t, .45, .53))
        move.location.z = z
        up.location = (0, 0, -43 + z)
        fade(up, float(.06 < t < .45))
        shot.place(t)
    return update


# ---- nozzle height ----------------------------------------------------------------------------------------------------------
def paper_sheet(w=120, l=170):
    n = 24
    v = [(-w / 2 + w * i, -l + l * j / n, 0) for j in range(n + 1) for i in (0, 1)]
    o = mesh('sheet', v, [(2 * j, 2 * j + 1, 2 * j + 3, 2 * j + 2) for j in range(n)], paper(), True)
    s = o.modifiers.new('s', 'SOLIDIFY')
    s.thickness = .35
    return o, n


@clip('z_offset', 8, "Slide the paper back and forth under the nozzle and feel the drag.",
      [(.02, .30, "Slides freely: too high", .5, .08, 'bad'), (.35, .64, "Light drag: good", .5, .08, 'good'),
       (.69, .97, "Stuck: too low", .5, .08, 'bad')])
def z_offset():
    bed((400, 400), (0, 60))
    move = link(bpy.data.objects.new('m', None))
    nozzle((0, 0, 0)).parent = move
    sheet, n = paper_sheet()
    a = arrow(18)
    shot = Shot((0, -6, 7), 72, -30, 15, 2)

    def update(t):
        s = min(2, int(t * 3))
        f = t * 3 - s
        move.location.z = [3.2, .45, .1][s] if .06 < f or s == 0 else mix([0, 3.2, .45][s], [3.2, .45, .1][s], f / .06)
        amp = [26, 9, 1.2][s]
        y = amp * math.sin(2 * math.pi * f * 2)
        sheet.location = (0, 34 + y, .4)
        for j in range(n + 1):       # stuck paper buckles in front of the nozzle
            d = -170 + 170 * j / n
            h = 4.5 * max(0, math.sin(2 * math.pi * f * 2)) * math.exp(-((d + 48) / 8.) ** 2) if s == 2 else 0
            for i in (0, 1):
                sheet.data.vertices[2 * j + i].co.z = h
        sheet.data.update()
        d = math.cos(2 * math.pi * f * 2)
        aim(a, (0, 1 if d > 0 else -1, 0))
        a.location = (-15, -16 + (-9 if d > 0 else 9) + y * .3, 5.)
        shot.place(t)
    return update


def bead(w, h, l, m, at=(0, 0, 0), wave=0., seed=0):
    """One printed line along X, flattened to width w and height h."""
    rnd, n, r = random.Random(seed), 60 if wave else 1, 16
    v, f = [], []
    for i in range(n + 1):
        ww = w * (1 + wave * rnd.uniform(-1, 1))
        for j in range(r):
            a = 2 * math.pi * j / r
            c, s = math.cos(a), math.sin(a)
            sq = .55        # squarish oval
            v.append((-l / 2 + l * i / n, ww / 2 * abs(c) ** sq * (1 if c > 0 else -1), h / 2 + h / 2 * abs(s) ** .8 * (1 if s > 0 else -1)))
    for i in range(n):
        for j in range(r):
            q = (j + 1) % r
            f.append((i * r + j, (i + 1) * r + j, (i + 1) * r + q, i * r + q))
    f += [tuple(range(r)), tuple(reversed(range(n * r, n * r + r)))]
    o = mesh('bead', v, f, m, True)
    e = o.modifiers.new('e', 'EDGE_SPLIT')
    e.split_angle = math.radians(60)
    o.location = at
    return o


@clip('first_layer', 7, "Three heights side by side. The lines of a good first layer are flat and touch each other.",
      [(.0, 1., "Too high: gaps", .18, .10, 'bad'), (.0, 1., "Good: joined", .5, .10, 'good'), (.0, 1., "Too low: ridges", .82, .10, 'bad')])
def first_layer():
    bed((60, 60))
    c = skin((.92, .30, .03))
    heads = []
    for i, x in enumerate((-8.2, 0, 8.2)):
        for j in range(8):
            y = -3.6 + 1.02 * j
            w, h, wave = [(.62, .62, .06), (1.05, .36, 0.), (1.12, .16, .10)][i]
            o = bead(w, h, 5.8, c, (x, y, 0), wave, j)
            o['x'], o['j'] = x, j
            heads.append((o, i, j, x, y))
            if i == 2:      # plastic pushed up between the lines
                for s in (-1, 1):
                    b = bead(.17, .52, 5.8, c, (x, y + s * .52, 0), .35, 50 + j + 9 * s)
                    heads.append((b, i, j, x, y))
    noz = [nozzle((x, 0, 0), block=False) for x in (-8.2, 0, 8.2)]
    for q in noz:
        rod(2.6, 14, (0, 0, 12.2), mat('thread', (.10, .10, .11), .4, .8)).parent = q
    hz = (.78, .37, .14)
    shot = Shot((0, .2, 1.0), 29, 0, 33, 5)

    def update(t):
        run = min(8., t * 9.5)
        for o, i, j, x, y in heads:
            f = min(1., max(0., run - j))
            o.scale.x = max(f, .001)
            o.location.x = x - 2.9 * (1 - f) if j % 2 == 0 else x + 2.9 * (1 - f)
            fade(o, f + .49)
        j = min(7, int(run))
        f = min(1., run - j)
        for n, z, x in zip(noz, hz, (-8.2, 0, 8.2)):
            up = 22 * ramp(t, .84, .93)
            n.location = (x + (-2.9 + 5.8 * f) * (1 if j % 2 == 0 else -1), -3.6 + 1.02 * j, z + up)
        shot.place(t)
    return update


@clip('bed_mesh', 8, "The probe touches a grid of points. The colours show the shape, many times enlarged.",
      [(.0, .62, "Probing", .5, .08, 'info'), (.68, .98, "High", .28, .20, 'info'), (.68, .98, "Low", .76, .62, 'info')])
def bed_mesh():
    p = Printer(skip=FREE + ('voron_opaque',))
    n, m = 6, 5
    shape = lambda u, v: 13 * (u - .5) * -1.6 + 15 * (v - .4) * (v - .2) + 5 * math.sin(3 * u)
    pts = [(j if i % 2 == 0 else n - 1 - j, i) for i in range(m) for j in range(n)]
    dots = [link(bpy.data.objects.new('dot', rod(6, 2, (0, 0, 0), amber()).data)) for _ in pts]
    for o in [o for o in bpy.data.objects if o.name.startswith('rod')]:
        bpy.data.objects.remove(o)
    xy = [(40 + 274 * a / (n - 1), 45 + 265 * b / (m - 1)) for a, b in pts]
    for d, (x, y) in zip(dots, xy):
        d.location = (x, y, 1)
    N = 40
    v = [(20 + 314 * i / N, 25 + 305 * j / N, 0) for j in range(N + 1) for i in range(N + 1)]
    f = [(j * (N + 1) + i, j * (N + 1) + i + 1, (j + 1) * (N + 1) + i + 1, (j + 1) * (N + 1) + i) for j in range(N) for i in range(N)]
    ma = bpy.data.materials.new('heat')
    ma.use_nodes = True
    nt = ma.node_tree
    b = nt.nodes['Principled BSDF']
    at = nt.nodes.new('ShaderNodeAttribute')
    at.attribute_name = 'h'
    ra = nt.nodes.new('ShaderNodeValToRGB')
    ra.color_ramp.elements[0].color, ra.color_ramp.elements[1].color = (.02, .12, .75, 1), (.85, .05, .02, 1)
    for pos, col in ((.35, (.02, .55, .65, 1)), (.55, (.15, .65, .12, 1)), (.75, (.95, .6, .03, 1))):
        ra.color_ramp.elements.new(pos).color = col
    nt.links.new(at.outputs['Fac'], ra.inputs[0])
    nt.links.new(ra.outputs[0], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = .4
    s = mesh('surface', v, f, ma, True)
    hs = [shape(i / N, j / N) for j in range(N + 1) for i in range(N + 1)]
    lo, hi = min(hs), max(hs)
    s.data.attributes.new('h', 'FLOAT', 'POINT').data.foreach_set('value', [(h - lo) / (hi - lo) for h in hs])
    shot = Shot((177, 175, 30), 600, -30, 34, 5, floor=-145)

    def update(t):
        q = min(len(pts) - 1e-3, t / .62 * len(pts))
        i, fr = int(q), q - int(q)
        a, b = xy[max(0, i - 1)], xy[i]
        g = ramp(fr, 0, .5)
        end = ramp(t, .62, .70) * (1 - ramp(t, .94, 1.))
        x, y = mix(a[0], b[0], g), mix(a[1], b[1], g)
        p.move(mix(x, 177, end), mix(y, 310, end), 16 - 14 * pulse(fr, .5, 1., .2) * (t < .62) + 110 * end)
        for j, d in enumerate(dots):
            fade(d, float(j < q - .6 and t < .7))
        k = ramp(t, .64, .76) * (1 - ramp(t, .95, 1.))
        fade(s, float(k > .01))
        for j, h in enumerate(hs):
            s.data.vertices[j].co.z = 2.5 + (h - lo) * 2.6 * k
        s.data.update()
        shot.place(t)
    return update


# ---- vibration -----------------------------------------------------------------------------------------------------------------
def shake(t, a, b, turns=26):
    return math.sin(2 * math.pi * turns * t) * pulse(t, a, b, .03)


@clip('belts', 8, "The head shakes along one diagonal, then the other. Each diagonal is driven by one belt only.",
      [(.03, .46, "Belt A", .5, .08, 'info'), (.53, .96, "Belt B", .5, .08, 'info')])
def belts():
    p = Printer(skip=FREE + ('voron_opaque', 'voron_static', 'voron_skirt', 'voron_zbelts'))
    p.k.hide('voron_zmotor*', 'voron_zwheel*')
    A = [p.k.tint(n, amber()) for n in ('voron_abelt', 'voron_abeltx', 'voron_amotor')]
    B = [p.k.tint(n, amber()) for n in ('voron_bbelt', 'voron_bbeltx', 'voron_bmotor')]
    ar = [arrow(85), arrow(85)]
    shot = Shot((177, 210, 40), 700, -18, 50, 2, floor=-40)

    def update(t):
        first = t < .5
        s = 7 * (shake(t, .05, .46) if first else shake(t, .54, .95))
        d = (1, -1) if first else (1, 1)
        x, y = 177 + s * d[0], 170 + s * d[1]
        p.move(x, y, 30)
        for f in A:
            f(first)
        for f in B:
            f(not first)
        for i, a in enumerate(ar):
            q = 1 if i else -1
            aim(a, (q * d[0], q * d[1], 0))
            a.location = (177 + q * d[0] * 62, 150 + q * d[1] * 62, 60)
        shot.place(t)
    return update


@clip('belt_tighten', 7, "The tensioner screws are at the front corners. Belt A is on the right, belt B on the left. A quarter turn at a time.",
      [(.03, .46, "Belt A: front right", .5, .08, 'info'), (.53, .96, "Belt B: front left", .5, .08, 'info')])
def belt_tighten():
    p = Printer(skip=FREE + ('voron_opaque', 'voron_static', 'voron_skirt', 'voron_zbelts'))
    p.k.hide('voron_zmotor*', 'voron_zwheel*')
    p.move(177, 260, 30)
    A = [p.k.tint(n, amber()) for n in ('voron_abelt', 'voron_abeltx')]
    B = [p.k.tint(n, amber()) for n in ('voron_bbelt', 'voron_bbeltx')]
    key = link(bpy.data.objects.new('key', None))
    for o in (lathe([(0, 0), (1.5, 0), (1.5, 62), (0, 62)], steel(), seg=6), lathe([(0, 0), (1.5, 0), (1.5, 24), (0, 24)], steel(), axis='X', seg=6)):
        o.parent = key
    key.rotation_euler = (math.pi / 2, 0, 0)
    turn = turn_arrow(22, 250)
    turn.rotation_euler = (math.pi / 2, 0, math.pi)
    shot = Shot((300, 0, 85), 260, 24, 26, 0, floor=None)

    def update(t):
        right = t < .5
        x = 398 if right else -45
        bpy.context.view_layer.update()
        c = p.k['voron_atension' if right else 'voron_btension'].matrix_world.translation
        f = (t * 2) % 1.
        q = math.pi / 2 * ramp(f, .25, .6)
        key.location = (x, -20, c.z)
        key.rotation_euler = (math.pi / 2, q, 0)
        turn.location = (x, -44, c.z)
        turn.rotation_euler = (math.pi / 2, q * .5, 0)
        turn.scale = (-1, 1, 1)
        for g in A:
            g(right)
        for g in B:
            g(not right)
        shot.place(0, target=(x - 20 if right else x + 20, 20, c.z - 4), yaw=26 if right else -26)
    return update


@clip('shaper', 8, "The head shakes along X and then Y. The accelerometer finds the ringing, the filter removes it.",
      [(.03, .28, "Measuring X", .5, .08, 'info'), (.30, .55, "Measuring Y", .5, .08, 'info'),
       (.62, .97, "Without filter", .28, .10, 'bad'), (.62, .97, "With filter", .74, .10, 'good')])
def shaper():
    p = Printer(skip=FREE + ('voron_opaque',))
    ar = [arrow(85), arrow(85)]
    # two printed walls: ripples after a sharp letter, and none
    c = skin((.05, .32, .62))
    walls = link(bpy.data.objects.new('walls', None))
    for s, amp in ((-1, 2.1), (1, 0.)):
        N, M = 150, 2
        v, f = [], []
        for i in range(N + 1):
            u = 70. * i / N
            y = -amp * math.exp(-max(0, u - 14) / 17.) * math.cos((u - 14) * 1.25) if u > 14 else 0
            if u < 13:
                y = -3.2
            for z in (0, 60):
                v += [(u, y, z), (u, 9, z)]
        for i in range(N):
            a, b = 4 * i, 4 * i + 4
            f += [(a, b, b + 2, a + 2), (a + 2, b + 2, b + 3, a + 3), (a + 3, b + 3, b + 1, a + 1)]
        f += [(0, 2, 3, 1), (4 * N, 4 * N + 1, 4 * N + 3, 4 * N + 2)]
        o = mesh('wall', v, f, c)
        o.parent = walls
        o.location = (-82 if s < 0 else 12, 0, 0)
    walls.location = (177, -1500, 0)
    fl = cube((400, 300, 4), (177, -1450, -2), mat('pei', (.36, .22, .10), .6, .2))
    shot = Shot((177, 180, 60), 560, -24, 30, 3, floor=None)
    lamp = bpy.data.lights.new('w', 'AREA')
    lamp.size, lamp.energy = 60, 160000
    lo = link(bpy.data.objects.new('w', lamp))
    lo.location = (-10, -1580, 60)
    lo.rotation_euler = (Vector((177, -1500, 30)) - lo.location).to_track_quat('-Z', 'Y').to_euler()

    def update(t):
        if t < .58:
            s1, s2 = 6 * shake(t, .04, .28), 6 * shake(t, .31, .55)
            p.move(177 + s1, 170 + s2, 30)
            for i, a in enumerate(ar):
                q = 1 if i else -1
                aim(a, (q, 0, 0) if t < .295 else (0, q, 0))
                a.location = (177 + q * 62, 100, 60) if t < .295 else (262, 170 + q * 30, 60)
            shot.place(t)
        for o in p.k.ob.values():
            fade(o, float(t < .58))
        for a in ar:
            fade(a, float(t < .57))
        if t >= .58:
            shot.place(0, target=(180, -1500, 28), scale=205, yaw=-14 + 10 * (t - .8), pitch=16)
    return update


@clip('vibration_baseline', 6, "A gentle shake of about 20 seconds per axis. The result is compared with the healthy printer.",
      [(.03, .48, "Quick shake: X", .5, .08, 'info'), (.52, .97, "Quick shake: Y", .5, .08, 'info')])
def vibration_baseline():
    k = Kit('head_*')
    e = link(bpy.data.objects.new('m', None))
    for o in k.ob.values():
        o.parent = e
    nozzle(block=False).parent = e
    beam = link(bpy.data.objects.new('b', None))
    for o in (cube((420, 20, 20), (0, 66, 51), mat('beam', (.017, .017, .019), .4, .5), .6), cube((420, 7, 11), (0, 54, 51), steel(), .4)):
        o.parent = beam
    waves = [turn_arrow(1, 1) for _ in range(0)]
    ar = [arrow(38), arrow(38)]
    chip = k.tint('head_board', amber())
    shot = Shot((0, 15, 62), 300, -36, 14, 3)

    def update(t):
        a, b = 2.6 * shake(t, .04, .48, 30), 2.6 * shake(t, .53, .96, 30)
        e.location = (a, b, 0)
        beam.location.y = b
        chip(True)
        for i, q in enumerate(ar):
            s = 1 if i else -1
            aim(q, (s, 0, 0) if t < .5 else (0, s, 0))
            q.location = (s * 48, -10, 40) if t < .5 else (-62, 10 + s * 12, 118)
        shot.place(t)
    return update


@clip('vibration', 7, "Diagonal moves, faster and faster. The wizard notes the speeds at which the motors make the frame hum.",
      [(.02, .98, "20 to 300 mm/s", .5, .08, 'info')])
def vibration():
    p = Printer(skip=FREE + ('voron_opaque',))
    a = arrow(95)
    shot = Shot((177, 190, 70), 640, -24, 40, 3, floor=-145)

    def update(t):
        ph = 1.5 * t + 6 * t * t * (1 if t < 1 else 1)       # sweeps get quicker
        s = 1 - abs((ph % 1) * 2 - 1)
        d = int(ph) % 2
        x, y = 90 + 170 * s, (90 + 170 * s) if d == 0 else (260 - 170 * s)
        p.move(x, y, 25)
        sg = 1 if (ph % 1) < .5 else -1
        aim(a, (sg, sg if d == 0 else -sg, 0))
        a.location = (x + sg * 45, y + (sg if d == 0 else -sg) * 45, 70)
        shot.place(t)
    return update


@clip('limits', 7, "Fast loops at rising limits. After each round the head homes, to see whether a motor lost steps.",
      [(.02, .72, "Faster every round", .5, .08, 'info'), (.76, .97, "Check: home again", .5, .92, 'good')])
def limits():
    p = Printer(skip=FREE + ('voron_opaque',))
    trail = tube([(177 + 95 * math.sin(a), 180 + 80 * math.sin(2 * a), 4) for a in [2 * math.pi * i / 60 for i in range(61)]], 2.2, amber(), smooth=False)
    shot = Shot((177, 190, 70), 640, -24, 40, 3, floor=-145)

    def update(t):
        ph = 2 * math.pi * (1.2 * t + 4.2 * t * t)
        k = ramp(t, .72, .82) * (1 - ramp(t, .95, 1.))
        p.move(mix(177 + 95 * math.sin(ph), 338, k), mix(180 + 80 * math.sin(2 * ph), 330, k), 25)
        fade(trail, float(t < .75))
        shot.place(t)
    return update


# ---- heat ----------------------------------------------------------------------------------------------------------------------------
def hot(name, cold, peak=6.):
    """Material whose glow follows a number; returns (material, set(0..1))."""
    m = mat(name, cold, .5, .2)
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Emission Color'].default_value = (1., .06, .0, 1)

    def put(k):
        k = min(1., max(0., k))      # beyond that a colour would turn negative, which renders black
        b.inputs['Emission Strength'].default_value = peak * k
        b.inputs['Base Color'].default_value = (*[mix(a, c, k) for a, c in zip(cold, (.85, .07, .01))], 1)
    return m, put


def pid_curve(t):
    """Heating up, overshoot, cycling, then steady."""
    return ramp(t, 0, .3) if t < .3 else 1. + .22 * math.sin((t - .3) * 2 * math.pi / .13) * (1 - ramp(t, .62, .78)) - ramp(t, .94, 1.)


@clip('pid_bed', 7, "The bed heats, cools a little and heats again six times. From that the wizard works out how to hold it steady.",
      [(.02, .60, "Heating in cycles", .5, .08, 'info'), (.70, .93, "Steady", .5, .08, 'good')])
def pid_bed():
    p = Printer(skip=FREE + ('voron_opaque',))
    p.move(177, 290, 120)
    m, put = hot('hotbed', (.36, .22, .10), .28)
    p.k.paint('voron_bed', m)
    shot = Shot((177, 160, 40), 580, -28, 30, 4, floor=-145)

    def update(t):
        put(max(0, pid_curve(t)) * .8)
        shot.place(t)
    return update


@clip('pid_hotend', 7, "The nozzle heats in cycles with the fan on. From that the wizard works out how to hold it steady.",
      [(.02, .60, "Heating in cycles", .5, .08, 'info'), (.70, .93, "Steady", .5, .08, 'good')])
def pid_hotend():
    n = nozzle()
    m, put = hot('hotblock', (.50, .33, .18), .8)
    for c in n.children:
        if c.data.materials[0].name in ('block', 'brass'):
            c.data.materials[0] = m
    tube([(4, -8, 11), (10, -16, 13), (22, -20, 24), (34, -16, 44)], 1.1, mat('wire', (.6, .05, .03), .5))
    tube([(8, -8, 11), (14, -18, 11), (27, -22, 20), (40, -16, 40)], 1.1, mat('wire2', (.05, .05, .06), .5))
    shot = Shot((3, 0, 15), 74, -30, 12, 6)

    def update(t):
        put(pid_curve(t) * .8)
        shot.place(t)
    return update


@clip('clean_nozzle', 6, "Plastic on the tip spoils every measurement. Brush it off while the nozzle is warm.",
      [(.02, .40, "Plastic on the tip", .5, .08, 'bad'), (.66, .98, "Clean", .5, .08, 'good')])
def clean_nozzle():
    n = nozzle()
    c = skin((.92, .30, .03))
    blob = lathe([(0, -2.2), (1.4, -1.8), (2.3, -.6), (2.5, .9), (1.9, 2.1), (1.2, 2.2), (0, 1.5)], c, seg=40)
    drip = tube([(1.4, 0, -1), (2.1, .3, -3), (1.7, .2, -5.5), (2.6, 0, -8)], .32, c)
    blob.parent = drip.parent = n
    brush = link(bpy.data.objects.new('brush', None))
    base = cube((34, 12, 5), (0, 0, -13.5), mat('kb', (.013, .014, .016), .5), 1)
    base.parent = brush
    rnd = random.Random(3)
    w = mat('wirebrass', (.75, .5, .16), .3, 1.)
    for i in range(15):
        for j in range(5):
            b = rod(.28, 11, (-14 + 2 * i, -4 + 2 * j, -6 + rnd.uniform(-.4, .4)), w, seg=8)
            b.rotation_euler = (rnd.uniform(-.1, .1), rnd.uniform(-.1, .1), 0)
            b.parent = brush
    shot = Shot((0, 0, 3), 66, -26, 10, 4)

    def update(t):
        k = ramp(t, .30, .40) * (1 - ramp(t, .66, .78))
        brush.location = (0, 0, mix(-40, 1.2, k))
        s = math.sin(2 * math.pi * 5 * (t - .4)) * pulse(t, .40, .66, .03)
        n.location = (9 * s, 0, 0)
        left = 1 - ramp(t, .44, .60)
        for o in (blob, drip):
            o.scale = (max(.01, left),) * 3
            fade(o, left + .45)
        shot.place(t)
    return update
