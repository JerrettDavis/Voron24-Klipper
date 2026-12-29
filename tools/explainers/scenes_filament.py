# Extruder, nozzle flow and test prints.
import math, random
from scenes import clip
from stage import *
from scenes_motion import bed, nozzle, bead

ORANGE = (.85, .17, .01)
INLET = 133.        # top of the toolhead, where the bowden tube goes in


def extruder(ruler_on=True, scale=330, target=(8, 0, 178), yaw=-22):
    k = Kit('head_*')
    tr = Track([(0, 0, 60), (0, 0, 130), (0, 0, 200), (0, 0, 420)])
    fil = Strand(tr, 1.6, skin(ORANGE), 0)
    mark = rod(2.0, 4.0, (0, 0, 0), mat('pen', (.005, .005, .006), .5))
    r = None
    if ruler_on:
        r = ruler(130)
        r.rotation_euler = (0, -math.pi / 2, 0)
        r.location = (18, 4, INLET)
    return k, fil, mark, r, Shot(target, scale, yaw, 8, 3)


@clip('extruder_tube', 5, "Press the blue ring down and pull the bowden tube straight up.",
      [(.05, .40, "Hold the ring down", .5, .08, 'info'), (.48, .97, "Pull the tube out", .5, .08, 'info')])
def extruder_tube():
    k = Kit('head_*')
    e = link(bpy.data.objects.new('e', None))
    tube([(0, 0, 118), (0, 0, 175), (12, 6, 215), (50, 14, 262), (110, 20, 290)], 2.0, mat('ptfe2', (.85, .87, .88), .25)).parent = e
    down = [aim(arrow(24), (0, 0, -1), (0, -1, 0)) for _ in range(2)]
    up = aim(arrow(46), (0, 0, 1), (0, -1, 0))
    shot = Shot((4, 0, 150), 250, -26, 14, 3)

    def update(t):
        z = 62 * ramp(t, .46, .76)
        e.location.z = z
        for a, x in zip(down, (-13, 13)):
            a.location = (x, -4, 166 - 6 * ramp(t, .06, .22))
            fade(a, float(.03 < t < .80))
        up.location = (-26, -4, 150 + z * .5)
        fade(up, float(.44 < t < .94))
        shot.place(t)
    return update


@clip('extruder_insert', 5, "Push the filament straight down until it stops, and keep a little pressure on it.",
      [(.05, .97, "Push until the gears take it", .5, .08, 'info')])
def extruder_insert():
    k, fil, mark, r, shot = extruder(False, 300, (4, 0, 165))
    a = aim(arrow(46), (0, 0, -1), (0, -1, 0))
    fade(mark, 0)

    def update(t):
        low = 260 - 165 * ramp(t, .05, .55) - 14 * lin(t, .60, .95)
        fil.show(max(0, low - 60), 360)
        a.location = (-20, -4, 250 - 34 * ramp(t, .1, .55))
        shot.place(t)
    return update


@clip('extruder_mark', 6, "Hold a ruler on the extruder inlet and mark the filament at exactly 120 mm.",
      [(.03, .45, "Ruler on the inlet", .5, .08, 'info'), (.52, .98, "Mark at 120 mm", .5, .08, 'good')])
def extruder_mark():
    k, fil, mark, r, shot = extruder()
    pen = link(bpy.data.objects.new('pen', None))
    for o in (rod(4.5, 70, (-52, 0, 0), mat('penbody', (.02, .02, .025), .4), 'X'), lathe([(0, -17), (4.5, -17), (1.2, -2), (0, 0)], mat('pentip', (.6, .6, .58), .5), axis='X')):
        o.parent = pen

    def update(t):
        fil.show(0, 360)
        k2 = ramp(t, .06, .30)
        r.location = (mix(120, 18, k2), 4, INLET)
        q = ramp(t, .42, .56) - ramp(t, .74, .88)
        pen.location = (mix(-90, -1.4, q), 0, INLET + 120 + 1.2 * math.sin(t * 90) * pulse(t, .56, .74))
        mark.location.z = INLET + 120
        fade(mark, float(t > .62))
        shot.place(t)
    return update


@clip('extruder_measure', 7, "The extruder feeds 100 mm. Then measure from the inlet to your mark. 20 mm would be perfect.",
      [(.03, .56, "Feeds 100 mm", .5, .08, 'info'), (.64, .98, "Measure what is left", .5, .08, 'good')])
def extruder_measure():
    k, fil, mark, r, shot = extruder()
    a = aim(arrow(50), (0, 0, -1), (0, -1, 0))
    br = [cube((12, 1.2, 1.6), (0, -1, 0), amber()) for _ in range(2)]
    bar = aim(arrow(1), (0, 0, 1))
    fade(bar, 0)

    def update(t):
        d = 100 * lin(t, .08, .56)
        fil.show(0, 360 - d)
        mark.location.z = INLET + 120 - d
        a.location = (-20, -4, 262 - d * .4)
        fade(a, float(.04 < t < .58))
        r.location.x = mix(150, 18, ramp(t, .56, .70))
        for b, z in zip(br, (INLET, INLET + 20)):
            b.location = (10, -2, z)
            fade(b, float(t > .72))
        z = path([(0, 0), (.62, 0), (.76, 1), (.95, 1), (1, 0)], t)
        shot.place(t, target=(8, 0, mix(178, 158, z)), scale=mix(330, 200, z))
    return update


@clip('load_filament', 6, "The nozzle is hot. New filament goes through the gears and melts out of the nozzle.",
      [(.05, .97, "Loading", .5, .08, 'info')])
def load_filament():
    k = Kit('head_*')
    tr = Track([(0, 0, -34), (0, 0, 0), (0, 0, 100), (0, 0, 420)])
    fil = Strand(tr, 1.7, skin(ORANGE), 22)
    k.hide('head_shroud', 'head_hot', 'head_extruder', 'head_guidler', 'head_cover', 'head_tapfix', 'head_board')
    nozzle((0, 0, 0), cut=360)
    shot = Shot((0, 4, 62), 250, -30, 8, 4)

    def update(t):
        m = 300 * lin(t, .02, .97)
        fil.show(max(0, 300 - m * 1.35), 450, -m)
        k['head_gear'].rotation_euler = (0, m / 6., 0)
        k['head_idler'].rotation_euler = (0, -m / 6., 0)
        shot.place(t)
    return update


# ---- lines on the bed -------------------------------------------------------------------------------------------------------------
def varied(widths, l, h, m, at):
    """Line along X whose width follows widths(u), u 0..1; 0 leaves a gap."""
    n, r, v, f = 160, 14, [], []
    for i in range(n + 1):
        w = widths(i / n)
        for j in range(r):
            a = 2 * math.pi * j / r
            c, s = math.cos(a), math.sin(a)
            v.append((l * i / n, max(w, .02) / 2 * abs(c) ** .6 * (1 if c > 0 else -1), h * (.5 + .5 * abs(s) ** .8 * (1 if s > 0 else -1)) * (1 if w > .08 else .02) * (.8 + .2 * min(1.6, w))))
    for i in range(n):
        for j in range(r):
            q = (j + 1) % r
            f.append((i * r + j, (i + 1) * r + j, (i + 1) * r + q, i * r + q))
    f += [tuple(range(r)), tuple(reversed(range(n * r, n * r + r)))]
    o = mesh('line', v, f, m, True)
    o.location = at
    return o


def bump(u, at, w):
    return math.exp(-((u - at) / w) ** 2)


@clip('pressure_advance', 8, "The head goes slow, fast, slow along each line. Look at the two places where the speed changes.",
      [(0, 1., "Too low: bulge", .20, .77, 'bad'), (0, 1., "Even: pick this one", .20, .48, 'good'), (0, 1., "Too high: gap", .20, .20, 'bad')])
def pressure_advance():
    bed((400, 400))
    c = skin(ORANGE)
    shapes = [lambda u: 1.15 - .45 * bump(u, .29, .035) + 1.25 * bump(u, .765, .035), lambda u: 1.15,
              lambda u: 1.15 + .75 * bump(u, .235, .025) - 1.5 * bump(u, .73, .04) - .1 * bump(u, .25, .03)]
    L, ys = 40., (-9.2, 0, 9.2)      # as draw_pa prints them: lowest value in front
    lines = [varied(f, L, .75, c, (-9, y, 0)) for f, y in zip(shapes, ys)]
    n = nozzle(block=False)
    rod(2.6, 14, (0, 0, 12.2), mat('thread', (.10, .10, .11), .4, .8)).parent = n
    zone = [cube((.5, 26, .06), (x, 0, .03), mat('zone', (.95, .95, .92), .8)) for x in (-9 + L * .25, -9 + L * .75)]
    shot = Shot((1, 0, 0), 62, 0, 58, 3)

    def update(t):
        s = min(2, int(t / .28))
        f = min(1., (t - s * .28) / .27)
        # slow, fast, slow
        u = f / .4 * .25 if f < .4 else .25 + (f - .4) / .2 * .5 if f < .6 else .75 + (f - .6) / .4 * .25
        for i, o in enumerate(lines):
            d = 1. if i < s else u if i == s else 0.
            fade(o, float(d > 0))
            o.data.vertices[0].co = o.data.vertices[0].co
            o.scale.x = 1
            clipx(o, L * d)
        up = 30 * ramp(t, .85, .92)
        n.location = (-9 + L * u, ys[s], .75 + up)
        shot.place(t)
    return update


def clipx(o, x):
    """Show an object only up to x in its own coordinates."""
    me = o.data
    if 'full' not in me:
        me['full'] = [c for v in me.vertices for c in v.co]
    full = me['full']
    for i, v in enumerate(me.vertices):
        v.co.x = min(full[3 * i], x)
    me.update()


@clip('flow', 7, "Print a thin box, let it cool, and measure one wall in the middle, near the top. Do not squeeze.",
      [(.02, .40, "A box with one-line walls", .5, .08, 'info'), (.50, .98, "Measure the wall", .5, .08, 'good')])
def flow():
    bed((400, 400))
    c = skin(ORANGE)
    layers = []
    for i in range(28):
        z = .3 + .62 * i
        layers += [(cube((40, .9, .56), (0, y, z), c, .25), i) for y in (-20, 20)] + [(cube((.9, 40, .56), (x, 0, z), c, .25), i) for x in (-20, 20)]
    cal = link(bpy.data.objects.new('cal', None))
    slide = link(bpy.data.objects.new('slide', None))
    slide.parent = cal
    st, body = steel(), mat('calbody', (.03, .03, .035), .4)
    jaw = [(0, 0, 0), (0, 0, 24), (0, 0, 24)]

    def jaws(side, parent):
        v = [(0, -1.5, 0), (side * 2.0, -1.5, 0), (side * 9, -1.5, 26), (0, -1.5, 26), (0, 1.5, 0), (side * 2.0, 1.5, 0), (side * 9, 1.5, 26), (0, 1.5, 26)]
        o = mesh('jaw', v, [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], st)
        o.parent = parent
    jaws(-1, cal)
    jaws(1, slide)
    cube((110, 3, 12), (42, 0, 31), st, .4).parent = cal
    cube((14, 3, 12), (-6, 0, 31), st, .4).parent = cal
    cube((38, 8, 18), (20, 0, 32), body, 2).parent = slide
    cube((24, .5, 9), (20, -4.2, 33), mat('lcd', (.42, .50, .44), .3), .2).parent = slide
    words('mm', 6, (20, -4.6, 33), mat('ink', (.01, .01, .012), .6)).parent = slide
    shot = Shot((0, 0, 18), 112, -32, 24, 5)

    def update(t):
        for o, i in layers:
            fade(o, float(t * 28 / .36 > i))
        k = ramp(t, .44, .62)
        cal.location = (0, -20, mix(80, 7.0, k))
        cal.rotation_euler = (0, 0, math.pi / 2)
        g = mix(9, .9, ramp(t, .62, .74))
        cal.location.y = -20 - .45 - 0
        slide.location.x = g
        shot.place(t)
    return update


# ---- strands ----------------------------------------------------------------------------------------------------------------------------
class Thread:
    """Molten plastic hanging down, its thickness given per mm; it runs downward."""
    def __init__(self, x, length, material, r=16, n=90):
        self.x, self.l, self.r, self.n = x, length, r, n
        f = [(i * r + j, i * r + (j + 1) % r, (i + 1) * r + (j + 1) % r, (i + 1) * r + j) for i in range(n) for j in range(r)]
        self.o = mesh('thread', [(0, 0, 0)] * ((n + 1) * r), f, material, True)

    def show(self, width, sway=0., length=None, wob=0.):
        l, co = length or self.l, []
        for i in range(self.n + 1):
            u = i / self.n
            z, w = -l * u, max(.03, width(l * u))
            cx, cy = self.x + sway * u * u * 6 + wob * math.sin(u * 14), wob * math.cos(u * 11)
            for j in range(self.r):
                a = 2 * math.pi * j / self.r
                co += [cx + w * math.cos(a), cy + w * math.sin(a), z]
        self.o.data.vertices.foreach_set('co', co)
        self.o.data.update()


@clip('max_flow', 7, "The extruder pushes faster and faster. Listen for clicking and watch the strand.",
      [(0, 1., "Smooth and even", .27, .92, 'good'), (0, 1., "Thin, uneven, clicking", .73, .92, 'bad')])
def max_flow():
    c = skin(ORANGE)
    a, b = Thread(-15, 40, c), Thread(15, 40, c)
    n1, n2 = nozzle((-15, 0, 0)), nozzle((15, 0, 0))
    for n in (n1, n2):
        n.rotation_euler = (0, 0, math.pi / 2)
    rnd = random.Random(5)
    ph = [rnd.uniform(0, 6.28) for _ in range(6)]
    # whole number of waves per clip, so the loop closes
    rough = lambda s, t: .42 + .20 * math.sin(s * .52 - 2 * math.pi * 9 * t + ph[0]) + .16 * math.sin(s * 1.13 - 2 * math.pi * 16 * t + ph[1]) + .10 * math.sin(s * 2.1 - 2 * math.pi * 27 * t + ph[2])
    shot = Shot((0, 0, -4), 86, -8, 6, 4)

    def update(t):
        a.show(lambda s: 1.0 - .002 * s)
        b.show(lambda s: rough(s, t), wob=.5)
        click = max(0, math.sin(2 * math.pi * 14 * t)) ** 6
        n2.location.z = -.35 * click
        shot.place(t)
    return update


# ---- towers ------------------------------------------------------------------------------------------------------------------------------------
def towers(bands, colour, strings, rough):
    """Two posts 60 mm apart in bands. strings[i]: how many threads, rough[i]: blobbiness."""
    rnd, out = random.Random(8), []
    H = 5.4
    for b in range(bands):
        for x in (-22, 22):
            for i in range(9):
                z = H * b + .3 + i * .6
                w = 12 + (.9 if i == 0 else 0) + rough[b] * rnd.uniform(-.5, .9)
                o = cube((w, w, .56), (x + rough[b] * rnd.uniform(-.35, .35), rough[b] * rnd.uniform(-.3, .3), z), colour(b), .25)
                out.append((o, b * 9 + i))
        for i in range(strings[b]):
            z = H * b + rnd.uniform(.8, H - .4)
            y = rnd.uniform(-4, 4)
            sag = rnd.uniform(.3, 1.8)
            o = tube([(-16, y, z), (-6, y, z - sag), (6, y, z - sag), (16, y + rnd.uniform(-1, 1), z)], rnd.uniform(.07, .16), colour(b))
            out.append((o, b * 9 + 8))
    return out, H


@clip('retraction', 8, "Ridges separate the bands, band 1 is at the bottom. Pick the lowest band without strings.",
      [(.05, .55, "Retraction grows with height", .5, .08, 'info'), (.62, .98, "Strings", .5, .84, 'bad'), (.62, .98, "First clean band", .5, .36, 'good')])
def retraction():
    bed((300, 300))
    c = skin(ORANGE)
    parts, H = towers(6, lambda b: c, [16, 9, 4, 0, 0, 0], [.55, .3, .1, 0, 0, 0])
    n = nozzle()
    fr = [cube((15.5, .7, .7), (x, -7.6, z), green()) for x in (-22, 22) for z in (H * 3 + .2, H * 4 - .2)] + \
         [cube((.7, .7, H), (x + s * 7.5, -7.6, H * 3.5), green()) for x in (-22, 22) for s in (-1, 1)]
    shot = Shot((0, 0, 15), 88, -20, 14, 6)

    def update(t):
        l = t / .55 * 54
        for o, i in parts:
            fade(o, float(l >= i))
        side = math.sin(t * 2 * math.pi * 20)
        n.location = (22 * max(-1, min(1, side * 3)), 0, min(54, l) * .6 + .6 + 60 * ramp(t, .55, .63))
        for f in fr:
            fade(f, float(t > .64))
        shot.place(t)
    return update


@clip('temperature', 8, "The tower gets cooler toward the top. Snap the bands and look at strings and corners, then pick the best.",
      [(.03, .55, "Hottest at the bottom", .5, .08, 'info'), (.62, .98, "Too hot: strings, soft corners", .5, .86, 'bad'),
       (.62, .98, "Too cold: weak, dull", .5, .10, 'info')])
def temperature():
    bed((300, 300))
    cols = [skin((.95 - .10 * b, .10 + .012 * b, .01 + .012 * b)) for b in range(6)]
    for b, m in enumerate(cols):
        m.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = .18 + .13 * b
    parts, H = towers(6, lambda b: cols[b], [15, 8, 2, 0, 0, 0], [.7, .35, .05, 0, 0, .1])
    n = nozzle()
    shot = Shot((0, 0, 15), 88, 20, 14, 6)

    def update(t):
        l = t / .55 * 54
        for o, i in parts:
            fade(o, float(l >= i))
        side = math.sin(t * 2 * math.pi * 20)
        n.location = (22 * max(-1, min(1, side * 3)), 0, min(54, l) * .6 + .6 + 60 * ramp(t, .55, .63))
        shot.place(t)
    return update


# ---- inside the hotend --------------------------------------------------------------------------------------------------------------------------
@clip('residual', 7, "What comes out right after loading shows how far the new filament was pushed in.",
      [(0, 1., "Too far", .19, .08, 'bad'), (0, 1., "Good", .5, .08, 'good'), (0, 1., "Too little", .81, .08, 'bad')])
def residual():
    new, old = skin(ORANGE), skin((.03, .22, .55))
    xs = (-27, 0, 27)
    cutm = mat('cutface', (.55, .36, .20), .4, .7)
    fils = []
    for x in xs:
        e = link(bpy.data.objects.new('h', None))
        sink = [(1.5, 21), (10, 21)] + [(r, 21 + 2.4 * i + d) for i in range(8) for r, d in ((6, 0), (6, 1.2), (10, 1.2), (10, 2.4))] + [(1.5, 41)]
        for prof, m in (([(.5, 0), (1.0, 0), (3, 2.6), (3, 3.2), (5, 3.4), (5, 7), (1.5, 7), (1.5, 3), (.5, 1.2)], brass()),
                        ([(1.5, 7.2), (9.5, 7.2), (9.5, 17), (1.5, 17)], cutm), ([(1.5, 17), (2.6, 17), (2.6, 21), (1.5, 21)], steel()),
                        (sink, mat('sink', (.06, .06, .065), .35, .8))):
            lathe(prof, m, cut=230).parent = e
        e.location, e.rotation_euler = (x, 0, 0), (0, 0, math.radians(-25))
        fils.append((rod(1.42, 1, (x, 0, 0), new, seg=32), rod(1.42, 1, (x, 0, 0), old, seg=32), rod(.45, 2.2, (x, 0, 1.0), old, seg=20)))
    blob, bit = Thread(-27, 20, new), Thread(0, 3.5, new)
    pushes = (30, 18.6, 9)
    arrows = [aim(arrow(13), (0, 0, -1), (0, -1, 0)) for _ in xs]
    shot = Shot((0, 0, 11), 96, 0, 5, 5)

    def update(t):
        k = ramp(t, .18, .62)
        for i, (f, o, tip) in enumerate(fils):
            d = 24 - min(24 - 1.5, pushes[i] * k) if i != 0 else 24 - min(22.5, 30 * k)
            f.scale.z = 58 - d
            f.location.z = d + (58 - d) / 2
            h = max(.01, min(d - 1.5, 15.) - (0 if i == 2 else 15 * ramp(t, .18, .5)))      # rest of the old colour goes out first
            o.scale.z, o.location.z = h, 1.6 + h / 2
            fade(o, float(h > .05))
            tip.data.materials[0] = new if i != 2 and t > .5 else old
            arrows[i].location = (xs[i] + 6.5, -8, 62 - 5 * k)
            fade(arrows[i], float(.14 < t < .64))
        blob.show(lambda s: .95 if s < 16 else .95 + .25 * math.sin((s - 16) * .8), length=max(.1, 19 * ramp(t, .42, .66)), wob=.7 * ramp(t, .5, .7))
        bit.show(lambda s: .75 - .1 * s, length=max(.05, 3.2 * ramp(t, .52, .62)))
        fade(blob.o, float(t > .42)); fade(bit.o, float(t > .52))
        shot.place(t)
    return update


@clip('stuck_extruder', 6, "A swollen tip cannot pass the gears. Heat the nozzle, then pull the filament out upward.",
      [(.03, .40, "Swollen tip", .5, .08, 'bad'), (.46, .97, "Hot nozzle, then out", .5, .08, 'good')])
def stuck_extruder():
    e = link(bpy.data.objects.new('h', None))
    m, put = None, None
    from scenes_motion import hot
    m, put = hot('hotblock', (.50, .33, .18), .8)
    sink = [(1.5, 21), (10, 21)] + [(r, 21 + 2.4 * i + d) for i in range(8) for r, d in ((6, 0), (6, 1.2), (10, 1.2), (10, 2.4))] + [(1.5, 41)]
    for prof, ma in (([(.5, 0), (1.0, 0), (3, 2.6), (3, 3.2), (5, 3.4), (5, 7), (1.5, 7), (1.5, 3), (.5, 1.2)], m), ([(1.5, 7.2), (9.5, 7.2), (9.5, 17), (1.5, 17)], m),
                     ([(1.5, 17), (2.6, 17), (2.6, 21), (1.5, 21)], steel()), (sink, mat('sink', (.06, .06, .065), .35, .8))):
        lathe(prof, ma, cut=230).parent = e
    e.rotation_euler = (0, 0, math.radians(-25))
    f = link(bpy.data.objects.new('f', None))
    c = skin(ORANGE)
    rod(1.0, 90, (0, 0, 73), c).parent = f
    tip = lathe([(0, 0), (1.0, .6), (1.75, 2.5), (1.75, 5.5), (1.0, 7.5), (0, 7.5)], c, (0, 0, 21.5))
    tip.parent = f
    gears = []
    for s in (-1, 1):
        g = link(bpy.data.objects.new('g', None))
        o = [rod(7, 5, (0, 0, 0), steel(), 'Y')] + [cube((1.1, 5.2, 1.1), (7.1 * math.cos(a), 0, 7.1 * math.sin(a)), steel()) for a in [2 * math.pi * i / 24 for i in range(24)]]
        for q in o:
            q.parent = g
        g.location = (s * 8.6, 0, 56)
        gears.append((g, s))
    up = aim(arrow(20), (0, 0, 1), (0, -1, 0))
    shot = Shot((0, 0, 34), 118, 0, 6, 5)

    def update(t):
        put(ramp(t, .38, .55) * (1 - ramp(t, .94, 1.)))
        z = 1.2 * math.sin(2 * math.pi * 10 * t) * pulse(t, .04, .38) + 62 * ramp(t, .58, .92)
        f.location.z = z
        w = mix(1., .60, ramp(t, .44, .56))
        tip.scale = (w, w, mix(1, 1.5, ramp(t, .44, .56)))
        for g, s in gears:
            g.rotation_euler = (0, s * z / 7., 0)
        up.location = (-26, -6, 40)
        fade(up, float(.56 < t < .95))
        shot.place(t)
    return update
