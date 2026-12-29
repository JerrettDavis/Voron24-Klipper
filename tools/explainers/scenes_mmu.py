# ERCF and BoxTurtle.
import math
from scenes import clip
from stage import *

ORANGE = (.85, .17, .01)
COLOURS = (ORANGE, (.03, .22, .55), (.75, .75, .72), (.05, .40, .10), (.55, .02, .02), (.02, .02, .02))
FZ = 51.                        # height of the filament in the ERCF
TUBE = ('ptfe2', (.85, .87, .88), .25)


def gate_y(g):
    return 328. - 23.1 * g


class Ercf:
    """at(g) puts the selector at gate g (fractions allowed), grip(k) lowers the servo arm and the top hat."""
    def __init__(self, stubs=True):
        self.k = k = Kit('ercf_*', skip=('ercf_ptfe',))
        self.cart = k.group('ercf_cart', 'ercf_door', 'ercf_encoder', 'ercf_encgear', 'ercf_servo', 'ercf_servoarm')
        self.hat = {i: k['ercf_hat%d' % i].location.z for i in range(12)}
        self.g = 6.
        if stubs:               # filament waiting in every gate, tube toward the BoxTurtles
            for i in range(12):
                rod(2., 60, (125, gate_y(i), FZ), mat(*TUBE), 'X')
        self.at(6)

    def at(self, g):
        self.g = g
        self.cart.location.y = gate_y(g) - gate_y(6)

    def grip(self, k):
        self.k['ercf_servoarm'].rotation_euler.y = math.radians(-42) * (1 - k)
        for i, z in self.hat.items():
            self.k['ercf_hat%d' % i].location.z = z - (1.6 * k if i == round(self.g) else 0)

    def turn(self, mm):
        self.k['ercf_shaft'].rotation_euler.y = -mm / 11.
        self.k['ercf_encgear'].rotation_euler.y = mm / 5.


def through(y, out=0., inn=170.):
    """Path of the filament through gate and encoder: s = 0 is `out` mm outside the outlet."""
    return Track([(-out, y, FZ), (0, y, FZ), (90, y, FZ), (inn, y, FZ)] if out else [(0, y, FZ), (90, y, FZ), (inn, y, FZ)])


@clip('selector', 8, "Slide the selector by hand until it is centred on the gate. A short piece of filament that passes freely proves it.",
      [(.03, .38, "Slide it by hand", .5, .08, 'info'), (.44, .74, "Filament passes: centred", .5, .08, 'good'), (.78, .97, "Take the piece out again", .5, .08, 'info')])
def selector():
    e = Ercf(False)
    piece = rod(1.6, 120, (0, 0, 0), skin(ORANGE), 'X')
    a, b = aim(arrow(46), (0, 1, 0)), aim(arrow(46), (-1, 0, 0))
    shot = Shot((60, 185, 62), 330, 52, 34, 3, floor=0)

    def update(t):
        g = path([(0, 8.6), (.12, 6.5), (.22, 4.55), (.30, 5.3), (.38, 5.), (.95, 5.), (1, 8.6)], t)
        e.at(g)
        y = gate_y(5)
        k = ramp(t, .44, .66) - ramp(t, .78, .94)
        piece.location = (mix(210, 75, k), y, FZ)
        fade(piece, float(.42 < t < .95))
        a.location = (54, gate_y(g) - 20, 128)
        fade(a, float(.02 < t < .34))
        aim(b, (-1 if t < .70 else 1, 0, 0))
        b.location = (mix(190, 130, k) + (40 if t < .70 else 0), y - 14, 72)
        fade(b, float(.44 < t < .64 or .78 < t < .92))
        shot.place(t)
    return update


@clip('selector_speed', 6, "The selector runs back and forth, faster each time, until it loses steps.",
      [(.03, .97, "Faster every round", .5, .08, 'info')])
def selector_speed():
    e = Ercf()
    a = arrow(60)
    shot = Shot((55, 200, 60), 430, 40, 34, 4, floor=0)

    def update(t):
        ph = 1.2 * t + 4.8 * t * t
        f = ph % 1.
        s = 1 - abs(f * 2 - 1)
        e.at(mix(10.5, .5, ramp(s, 0, 1)))
        d = 1 if f < .5 else -1
        aim(a, (0, d, 0))
        a.location = (54, gate_y(e.g) - 30 * d, 130)
        shot.place(t)
    return update


@clip('servo', 7, "The servo presses the filament onto the gear. Too little and it slips, too much and it strains.",
      [(.03, .30, "Up: filament is free", .5, .08, 'info'), (.42, .97, "Down: the gear pulls it", .5, .08, 'good')])
def servo():
    e = Ercf(False)
    k = e.k
    k.paint('ercf_cart', glass())
    k.paint('ercf_door', glass())
    y = gate_y(6)
    st = Strand(through(y, 60, 150), 1.6, skin(ORANGE), 14)
    down = aim(arrow(24), (0, 0, -1), (1, 0, 0))
    lit = k.tint('ercf_servoarm', amber())
    shot = Shot((62, y, 62), 150, 48, 20, 4)
    k.hide('ercf_axis')

    def update(t):
        g = ramp(t, .30, .40) * (1 - ramp(t, .93, .99))
        e.grip(g)
        lit(True)
        m = 90 * lin(t, .42, .92)
        e.turn(m)
        st.show(0, st.t.length, -m)
        down.location = (92, y - 4, 108 - 8 * g)
        fade(down, float(.26 < t < .46))
        shot.place(t)
    return update


def outlet(scale=250, target=None):
    e = Ercf()
    e.at(0)
    y = gate_y(0) - 1.4
    e.k.hide('ercf_knob')
    return e, y, Shot(target or (-20, y, 55), scale, 222, 20, 2, floor=0)


def outlet_move(way):
    e, y, shot = outlet()
    p = link(bpy.data.objects.new('p', None))
    tube([(2, y, FZ), (-60, y, FZ), (-120, y + 4, FZ - 6), (-220, y + 20, FZ - 30)], 2.0, mat(*TUBE)).parent = p
    a = aim(arrow(50), (-way, 0, 0))

    def update(t):
        k = ramp(t, .25, .75) * (1 - ramp(t, .97, 1.) * 0)
        k = k if way > 0 else 1 - k
        p.location.x = -70 * k
        a.location = (-50 - 50 * k + (25 if way > 0 else -25), y, FZ + 24)
        fade(a, float(.12 < t < .85))
        shot.place(t)
    return update


@clip('outlet_tube', 5, "Hold the ring down and pull the bowden tube out of the ERCF outlet, after the encoder.",
      [(.03, .97, "Pull the tube out", .5, .08, 'info')])
def outlet_tube():
    return outlet_move(1)


@clip('outlet_tube_back', 5, "Push the bowden tube back into the outlet until it stops.",
      [(.03, .97, "Push the tube back in", .5, .08, 'info')])
def outlet_tube_back():
    return outlet_move(-1)


@clip('outlet_cut', 5, "Cut the filament flush with the outlet.",
      [(.03, .50, "Flush with the outlet", .5, .08, 'info'), (.62, .97, "Zero point", .5, .08, 'good')])
def outlet_cut():
    e, y, shot = outlet(170, (-14, gate_y(0), 48))
    st = Strand(through(y, 40), 1.6, skin(ORANGE), 0)
    off = rod(1.6, 38, (0, 0, 0), skin(ORANGE), 'X')
    s, put = snips()
    s.rotation_euler = (math.radians(-28), 0, 0)

    def update(t):
        cut = t > .52
        st.show(38 if cut else 0, st.t.length)
        fall = max(0., t - .52)
        off.location = (-21, y, FZ - 900 * fall * fall)
        off.rotation_euler.y = math.pi / 2 + 3 * fall
        fade(off, float(cut and t < .75))
        k = ramp(t, .10, .36) - ramp(t, .62, .84)
        s.location = (-3, y, FZ - 90 * (1 - k))
        put(1 - ramp(t, .42, .52) + ramp(t, .56, .64))
        shot.place(t)
    return update


@clip('gear', 8, "The gear feeds 200 mm. Hold the filament straight and measure from the outlet to its tip.",
      [(.03, .50, "Feeds 200 mm", .5, .08, 'info'), (.60, .97, "Measure to the tip", .5, .08, 'good')])
def gear():
    e, y, shot = outlet(340, (-85, gate_y(0), 50))
    st = Strand(through(y, 200), 1.6, skin(ORANGE), 0)
    r = ruler(220)
    r.rotation_euler = (0, 0, math.pi)
    a = aim(arrow(50), (-1, 0, 0))
    ends = [cube((1.6, 1.2, 14), (0, 0, 0), amber()) for _ in range(2)]

    def update(t):
        m = 197 * lin(t, .06, .50) * (1 - ramp(t, .97, 1.))
        e.grip(1)
        e.turn(m)
        st.show(200 - m, st.t.length, -m)
        a.location = (-30 - m * .5, y, FZ + 26)
        fade(a, float(.04 < t < .52))
        k = ramp(t, .52, .64) * (1 - ramp(t, .95, 1.))
        r.location = (0, y, FZ - 14 - 90 * (1 - k))
        fade(r, float(k > .02))
        for q, x in zip(ends, (0, -197)):
            q.location = (x, y + 2, FZ + 2)
            fade(q, float(.68 < t < .95))
        shot.place(t)
    return update


@clip('encoder', 6, "The filament turns a small wheel in the encoder. Its count is compared with what the gear pushed.",
      [(.03, .97, "Counting", .5, .08, 'info')])
def encoder():
    e = Ercf(False)
    k = e.k
    k.paint('ercf_encoder', glass())
    y = gate_y(6) - 1.4
    st = Strand(through(y, 70, 150), 1.6, skin(ORANGE), 14)
    lit = k.tint('ercf_encgear', amber())
    q = turn_arrow(13, 220)
    shot = Shot((18, y, 60), 130, 215, 18, 4)

    def update(t):
        s = 1 - abs(2 * t - 1)
        m = 126 * ramp(s, 0, 1)
        e.grip(1)
        e.turn(m)
        lit(True)
        st.show(0, st.t.length, -m)
        q.location = (33, y + 16, 60)
        q.rotation_euler = (math.pi / 2, 0, 0)
        q.scale = (1 if t < .5 else -1, 1, 1)
        shot.place(t)
    return update


@clip('gates', 8, "Every loaded gate feeds a little filament past the encoder. That gives each gate its own value.",
      [(.03, .97, "One gate after the other", .5, .08, 'info')])
def gates():
    e = Ercf()
    st = [Strand(through(gate_y(i) - 1.4, 60, 100), 1.7, skin(COLOURS[n % 6]), 0) for n, i in enumerate((1, 3, 5, 7))]
    shot = Shot((30, 215, 58), 400, 226, 28, 4, floor=0)

    def update(t):
        n = min(3, int(t * 4))
        f = t * 4 - n
        seq = (1, 3, 5, 7)
        e.at(mix(seq[n - 1], seq[n], ramp(f, 0, .28)) if n else mix(7, 1, ramp(f, 0, .28)))
        out = ramp(f, .35, .60) - ramp(f, .70, .94)
        e.grip(float(.30 < f < .96))
        e.turn(58 * out)
        for j, s in enumerate(st):
            s.show(72 - (70 * out if j == n else 0), s.t.length)
        shot.place(t)
    return update


@clip('bowden', 8, "Filament runs from the ERCF through the tube until it touches the extruder gears. That way is measured.",
      [(.05, .70, "Feeding", .5, .08, 'info'), (.76, .97, "Touches the gears", .5, .08, 'good')])
def bowden():
    e = Ercf()
    e.at(6)
    e.grip(1)
    h = Kit('head_*')
    HX, HY, HZ = -330., 100., -190.
    h.group('head_*', at=(HX, HY, HZ))
    y = gate_y(6) - 1.4
    tr = Track([(0, y, FZ), (-70, y, FZ + 14), (-190, y - 25, FZ + 45), (-300, HY + 20, FZ + 5), (HX, HY, HZ + 175), (HX, HY, HZ + 120)])
    tr.tube(3.2, glass('ptfeglass', (.9, .93, .95), .14))
    st = Strand(tr, 2.6, skin(ORANGE), 0)
    inside = Strand(through(y), 1.7, skin(ORANGE), 0)
    lit = [h.tint(n, amber()) for n in ('head_extruder', 'head_guidler')]
    shot = Shot((-150, 150, -10), 640, 212, 14, 4)

    def update(t):
        k = lin(t, .05, .72) * (1 - ramp(t, .97, 1.))
        st.show(0, max(1., tr.length * k))
        inside.show(0, inside.t.length)
        e.turn(400 * k)
        for f in lit:
            f(.74 < t < .97)
        shot.place(t)
    return update


@clip('mmu_speed', 7, "The gear pulls faster and faster until the encoder sees the filament lag behind.",
      [(.03, .62, "Faster every round", .5, .08, 'info'), (.68, .97, "Slips: too fast", .5, .08, 'bad')])
def mmu_speed():
    e = Ercf(False)
    k = e.k
    k.paint('ercf_cart', glass())
    k.paint('ercf_door', glass())
    k.hide('ercf_axis')
    y = gate_y(6) - 1.4
    st = Strand(through(y, 70, 150), 1.6, skin(ORANGE), 18)
    a = aim(arrow(34), (-1, 0, 0))
    shot = Shot((45, y, 60), 190, 232, 18, 4)

    def update(t):
        m = 60 * t + 420 * t * t
        s = m if t < .66 else 60 * .66 + 420 * .4356 + 30 * (t - .66)
        e.grip(1)
        e.turn(m)
        k['ercf_encgear'].rotation_euler.y = s / 5.
        st.show(0, st.t.length, -s)
        a.location = (-22, y, FZ + 22)
        fade(a, float(t < .66))
        shot.place(t)
    return update


@clip('selector_blocked', 6, "A piece of filament sticks out between gate and selector. Pull it out, then home the MMU.",
      [(.03, .42, "Blocked", .5, .08, 'bad'), (.50, .74, "Pull it out", .5, .08, 'info'), (.80, .98, "Free", .5, .08, 'good')])
def selector_blocked():
    e = Ercf(False)
    piece = rod(1.9, 130, (0, 0, 0), red(), 'X')
    a = aim(arrow(46), (1, 0, 0))
    shot = Shot((60, 175, 60), 320, 52, 34, 3, floor=0)

    def update(t):
        bump = abs(math.sin(t * 2 * math.pi * 5)) * .5 if t < .42 else 0
        e.at(path([(0, 6.6), (.78, 6.6), (.97, 1.5), (1, 6.6)], t) + bump)
        k = ramp(t, .50, .74)
        piece.location = (100 + 150 * k, gate_y(5), FZ)
        fade(piece, float(t < .76))
        a.location = (150 + 60 * k, gate_y(5) - 16, 74)
        fade(a, float(.48 < t < .74))
        shot.place(t)
    return update


# ---- BoxTurtle ------------------------------------------------------------------------------------------------------------
SPOOL = Vector((15., 140., 169.))
INLET = [(15, 31, 165), (15, 31, 135), (15, 30, 100), (15, 28, 64), (15, 42, 40), (15, 70, 31), (15, 94, 30), (15, 116, 30), (15, 150, 30), (15, 230, 30)]
HANG = {'tight': [(15, 74, 232), (15, 50, 196)], 'good': [(15, 92, 243), (15, 52, 232), (15, 32, 200)], 'loose': [(15, 96, 246), (15, 20, 292), (15, -34, 250), (15, 14, 205)]}


class Lane:
    """One lane taken out of the box."""
    def __init__(self, colour=ORANGE, with_spool=True, fill=.8, see=True):
        self.k = k = Kit('bt_*1', skip=('bt_tray1',))
        if see:
            for n in ('bt_fbody1', 'bt_fcover1', 'bt_spooler1'):
                k.paint(n, glass())
        self.c = skin(colour)
        self.spool = spool(SPOOL, self.c, fill=fill) if with_spool else None

    def feed(self, mm, spool=None):
        s = mm if spool is None else spool
        self.k['bt_fgear1'].rotation_euler.x = mm / 7.
        if self.spool:
            self.spool.rotation_euler = (Matrix.Rotation(-s / 90., 3, 'X') @ Matrix.Rotation(math.pi / 2, 3, 'Y')).to_euler()
            self.k['bt_wheel1'].rotation_euler.x = s / 24.


def switches(k):
    return k.tint('bt_entry1', green()), k.tint('bt_exit1', green())


@clip('lane_empty', 6, "Lift the end of the filament out of the lane. It must come freely, and both switches must let go.",
      [(.03, .55, "Lift it out", .5, .08, 'info'), (.62, .97, "Both switches released", .5, .08, 'good')])
def lane_empty():
    l = Lane(with_spool=False)
    st = Strand(Track([(15, 31, 400)] + INLET[:7]), 1.8, l.c, 0)
    en, ex = switches(l.k)
    a = aim(arrow(56), (0, 0, 1), (-1, 0, 0))
    shot = Shot((15, 70, 118), 370, -68, 12, 4)

    def update(t):
        k = ramp(t, .12, .60)
        end = st.t.length * (1 - k)
        st.show(0, max(.1, end))
        en(end > 338)
        ex(False)
        a.location = (-6, 8, 165 + 30 * k)
        fade(a, float(.08 < t < .62))
        shot.place(t)
    return update


@clip('lane_switches', 7, "Two switches watch each lane: one at the entry, one behind the feeder. They turn green when they see filament.",
      [(.10, .40, "Entry switch", .5, .08, 'info'), (.46, .97, "Switch behind the feeder", .5, .08, 'good')])
def lane_switches():
    l = Lane()
    tr = Track(HANG['good'] + INLET)
    st = Strand(tr, 1.8, l.c, 0)
    en, ex = switches(l.k)
    shot = Shot((15, 82, 66), 230, -68, 12, 4)
    s_in = min(range(int(tr.length)), key=lambda s: (tr.at(s) - Vector((15, 28, 64))).length)
    s_out = min(range(int(tr.length)), key=lambda s: (tr.at(s) - Vector((15, 116, 30))).length)

    def update(t):
        end = path([(0, s_in - 70), (.12, s_in + 2), (.40, s_in + 30), (.50, s_out + 2), (.75, tr.length), (1, tr.length)], t)
        st.show(0, end)
        l.feed(end - s_in)
        en(end >= s_in)
        ex(end >= s_out)
        shot.place(t)
    return update


@clip('lane_insert', 7, "Cut the tip straight, then push the filament in until the feeder takes it. The lane loads by itself.",
      [(.03, .34, "Straight cut", .5, .08, 'info'), (.40, .64, "Push it in", .5, .08, 'info'), (.70, .97, "The feeder pulls", .5, .08, 'good')])
def lane_insert():
    l = Lane()
    tr = Track([(15, 92, 243), (15, 52, 246), (15, 32, 214)] + INLET)
    st = Strand(tr, 1.8, l.c, 0)
    s, put = snips()
    s.rotation_euler = (0, math.pi / 2, math.radians(180))
    a = aim(arrow(44), (0, 0, -1), (-1, 0, 0))
    top = min(range(int(tr.length)), key=lambda q: (tr.at(q) - Vector((15, 31, 178))).length)
    shot = Shot((15, 90, 140), 360, -62, 14, 4)

    def update(t):
        cut = t > .24
        end = path([(0, top + 12), (.2399, top + 12), (.24, top), (.38, top), (.66, top + 185), (.97, tr.length), (1, tr.length)], t)
        st.show(0, end)
        l.feed(max(0, end - top))
        k = ramp(t, .03, .16) - ramp(t, .28, .38)
        s.location = (15 - 120 * (1 - k), 31, tr.at(top).z)
        put(1 - ramp(t, .18, .24) + ramp(t, .25, .30))
        for o in s.children_recursive:
            fade(o, float(k > .02))
        a.location = (-8, 31, 226 - 30 * ramp(t, .40, .64))
        fade(a, float(.39 < t < .66))
        shot.place(t)
    return update


@clip('new_spool', 7, "Put a full spool of the same material in this lane and push its end into the inlet.",
      [(.03, .55, "New spool in", .5, .08, 'info'), (.62, .97, "Push the end into the inlet", .5, .08, 'good')])
def new_spool():
    k = Kit('bt_*')
    for n, i in ((1, 1), (2, 2), (3, 3)):
        spool(SPOOL + Vector((90 * i, 0, 0)), skin(COLOURS[n]), fill=.6 + .1 * i)
    c = skin(ORANGE)
    s = spool(SPOOL, c, fill=1.)
    st = Strand(Track(HANG['good'] + INLET[:4]), 2., c, 0)
    a = aim(arrow(90), (0, 0, -1), (-.5, -1, 0))
    shot = Shot((130, 100, 120), 660, -32, 26, 4, floor=-12)

    def update(t):
        q = ramp(t, .08, .52)
        s.location = SPOOL + Vector((0, 0, 230 * (1 - q)))
        a.location = (-60, 60, 330 - 140 * q)
        fade(a, float(.05 < t < .52))
        st.show(0, max(.1, st.t.length * ramp(t, .60, .85)))
        shot.place(t)
    return update


@clip('feeder', 7, "The lane feeder and the ERCF push together. The encoder shows how far the feeder really moves.",
      [(.03, .97, "Feeding 200 mm", .5, .08, 'info')])
def feeder():
    l = Lane()
    st = Strand(Track(HANG['good'] + INLET), 1.8, l.c, 20)
    lit = l.k.tint('bt_fgear1', amber())
    a = aim(arrow(50), (0, 1, 0))
    a.location = (-14, 170, 52)
    shot = Shot((15, 100, 110), 340, -64, 14, 4)

    def update(t):
        m = 240 * t
        l.feed(m)
        lit(True)
        st.show(0, st.t.length, m)
        shot.place(t)
    return update


@clip('feeder_current', 7, "The feeder pulls a heavy spool with less and less power, until it stops. Then a margin is added.",
      [(.03, .56, "Less power every round", .5, .08, 'info'), (.62, .97, "Too weak: it stops", .5, .08, 'bad')])
def feeder_current():
    l = Lane(fill=1.)
    st = Strand(Track(HANG['tight'] + INLET), 1.8, l.c, 20)
    on, off = l.k.tint('bt_fgear1', amber()), l.k.tint('bt_fgear1', red())
    shot = Shot((15, 100, 110), 340, -64, 14, 4)

    def update(t):
        m = 240 * min(t, .58) + (1.5 * abs(math.sin(t * 2 * math.pi * 12)) if t > .58 else 0)
        l.feed(m)
        (on if t < .58 else off)(True)
        st.show(0, st.t.length, m)
        shot.place(t)
    return update


def wheels(way, order):
    l = Lane(see=False)
    st = {n: Strand(Track(HANG[n] + INLET[:3]), 1.8, l.c, 18) for n in HANG}
    a = aim(arrow(46), (0, 0, -way), (-1, 0, 0))
    a.location = (-14, 22, 178 + 20 * way)
    q = turn_arrow(52, 200)
    q.location = (-22, SPOOL.y, SPOOL.z)
    q.rotation_euler = (math.pi / 2, 0, math.pi / 2)
    q.scale = (way, 1, 1)
    shot = Shot((15, 95, 170), 370, -72, 8, 3)

    def update(t):
        n = min(2, int(t * 3))
        f = t * 3 - n
        name = order[n]
        for i, s in st.items():
            s.show(0, s.t.length if i == name else 0, way * 110 * f)
        speed = {'tight': .45, 'good': 1., 'loose': 1.6}[name] if way > 0 else {'tight': 1.6, 'good': 1., 'loose': .45}[name]
        l.feed(way * 110 * f, way * 110 * f * speed)
        shot.place(t)
    return update


@clip('wheels_out', 8, "Feeding out: the spool should turn exactly as fast as the filament leaves.",
      [(.01, .32, "Too slow: pulled tight", .5, .08, 'bad'), (.345, .655, "Good: easy curve", .5, .08, 'good'), (.68, .99, "Too fast: loose loop", .5, .08, 'bad')])
def wheels_out():
    return wheels(1, ('tight', 'good', 'loose'))


@clip('wheels_in', 8, "Winding in: the spool should take up exactly what the feeder pushes back.",
      [(.01, .32, "Too slow: loose loop", .5, .08, 'bad'), (.345, .655, "Good: easy curve", .5, .08, 'good'), (.68, .99, "Too fast: pulled tight", .5, .08, 'bad')])
def wheels_in():
    return wheels(-1, ('loose', 'good', 'tight'))


@clip('spool_tangle', 7, "A crossed winding holds the filament back. Lift the loop over the end and wind it up again.",
      [(.03, .48, "Crossed winding", .5, .08, 'bad'), (.58, .97, "Runs freely", .5, .08, 'good')])
def spool_tangle():
    l = Lane(see=False)
    st = {n: Strand(Track(HANG[n] + INLET[:3]), 1.8, l.c, 18) for n in ('tight', 'good')}
    R = 90.
    loop = tube([(15 + 22 * math.sin(a * 2.2), SPOOL.y - R * math.sin(a), SPOOL.z + R * math.cos(a)) for a in [math.radians(10 + 8 * i) for i in range(12)]], 2.4, red(), smooth=False)
    shot = Shot((15, 90, 180), 320, -48, 14, 3)

    def update(t):
        bad = t < .54
        m = 1.5 * abs(math.sin(t * 2 * math.pi * 8)) if bad else 240 * (t - .54)
        l.feed(m)
        st['tight'].show(0, st['tight'].t.length if bad else 0, m)
        st['good'].show(0, 0 if bad else st['good'].t.length, m)
        loop.location.z = 40 * ramp(t, .42, .54)
        fade(loop, float(bad))
        shot.place(t)
    return update


@clip('cables', 6, "Switch the power off first. Then press every plug firmly into its socket and look for damaged wires.",
      [(.03, .45, "Power off first", .5, .08, 'info'), (.52, .97, "Plug fully in", .5, .08, 'good')])
def cables():
    k = Kit('head_*')
    p = link(bpy.data.objects.new('plug', None))
    cube((9, 14, 7), (0, 0, 0), mat('plug', (.85, .84, .78), .5), .6).parent = p
    for i, c in enumerate(((.6, .02, .02), (.02, .02, .025), (.7, .5, .02), (.02, .15, .5))):
        y = -4.5 + 3 * i
        tube([(4, y, 0), (16, y, 1), (36, y * 1.5, 16), (60, y * 1.6, 46)], 1.0, mat('w%d' % i, c, .5)).parent = p
    a = aim(arrow(26), (-1, 0, 0))
    lit = k.tint('head_board', amber())
    shot = Shot((24, 12, 100), 170, 58, 16, 4)

    def update(t):
        q = ramp(t, .48, .66) * (1 - ramp(t, .96, 1.))
        p.location = (mix(52, 28, q), 8, 98)
        a.location = (mix(74, 54, q), -10, 98)
        fade(a, float(.44 < t < .92))
        lit(.66 < t < .95)
        shot.place(t)
    return update
