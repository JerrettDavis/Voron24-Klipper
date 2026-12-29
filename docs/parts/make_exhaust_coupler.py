"""xTool AP2 exhaust hose (screw-on, LEFT-hand) to VIVOSUN AeroZesh G4 inlet coupler, as watertight STLs.

  make_exhaust_coupler.py OUTDIR     writes thread_test_ring.stl and exhaust_coupler.stl

The fan sleeve has a boss with a 4.5 mm hole: an M5 screw cuts its own thread and bears on the collar.
Needs trimesh + manifold3d. Built as a surface grid r(theta, z): outer skin + inner skin + two end rings. Prints fan side down, no supports.
Measured 2026-12-27: hose 84 over ribs / 80 in grooves, ribs 1-6.5 mm apart (stretchy); fan collar 100 +/-0.5 OD.
"""
import sys, numpy as np, trimesh

SHRINK = 1.005            # ABS
PITCH, HAND = 5.0, -1     # -1 = left-hand
ROOT_R, TIP_R = 42.6, 40.7  # hose ribs run in the 85.2 mm root, the ridge (81.4 mm) sits in the 80 mm groove
COLLAR_R = 50.6           # 101.2 mm bore: slips over a 100.5 mm collar, seal with foil tape
WALL = 2.4
N = 360
DZ = 0.2


def ridge(phase):
    """0..1 ridge height over one pitch, phase in mm from the ridge start; underside 45 deg so it prints unsupported."""
    h = ROOT_R - TIP_R
    up, flat, down = h, 0.5, 0.7
    p = phase % PITCH
    return np.where(p < up, p / up, np.where(p < up + flat, 1.0, np.where(p < up + flat + down, 1 - (p - up - flat) / down, 0.0)))


def thread_r(th, z, z0, z1):
    ph = z - z0 - HAND * PITCH * th / (2 * np.pi)
    fade = np.clip((z - z0) / 2.0, 0, 1) * np.clip((z1 - z) / 2.0, 0, 1)  # run-in and run-out
    return ROOT_R - (ROOT_R - TIP_R) * ridge(ph) * fade


def solid(inner, outer, height):
    z = np.linspace(0, height, int(round(height / DZ)) + 1)
    th = np.linspace(0, 2 * np.pi, N, endpoint=False)
    T, Z = np.meshgrid(th, z)
    V = []
    for f in (outer, inner):
        R = f(T, Z) * SHRINK
        V.append(np.stack([R * np.cos(T), R * np.sin(T), Z * SHRINK], -1).reshape(-1, 3))
    m, k = len(z), len(z) * N
    i, j = np.meshgrid(np.arange(m - 1), np.arange(N), indexing="ij")
    a = (i * N + j).ravel(); b = (i * N + (j + 1) % N).ravel(); c, d = a + N, b + N
    F = [np.c_[a, b, d], np.c_[a, d, c], np.c_[a + k, d + k, b + k], np.c_[a + k, c + k, d + k]]
    j = np.arange(N); j1 = (j + 1) % N; t = (m - 1) * N
    F += [np.c_[j, j + k, j1 + k], np.c_[j, j1 + k, j1], np.c_[t + j, t + j1 + k, t + j + k], np.c_[t + j, t + j1, t + j1 + k]]
    s = trimesh.Trimesh(np.vstack(V), np.vstack(F), process=False)
    assert s.is_watertight and s.is_winding_consistent and s.volume > 0, (s.is_watertight, s.volume)
    return s


def ring():
    H = 14.0
    return solid(lambda t, z: thread_r(t, z, 0, H), lambda t, z: np.full_like(z, ROOT_R + WALL), H)


def coupler():
    SLEEVE, NECK_R, NECK, THREAD = 32.0, 39.5, 3.0, 28.0
    cone = COLLAR_R - NECK_R
    z1, z2, z3 = SLEEVE, SLEEVE + cone, SLEEVE + cone + NECK
    H = z3 + THREAD

    def inner(t, z):
        r = np.interp(z, [0, 1.5, z1, z2, z3 - 0.01, z3], [COLLAR_R + 0.8, COLLAR_R, COLLAR_R, NECK_R, NECK_R, ROOT_R])
        return np.where(z >= z3, thread_r(t, z, z3, H), r)

    def outer(t, z):
        return np.interp(z, [0, z1, z1 + (COLLAR_R - ROOT_R), H], [COLLAR_R + WALL, COLLAR_R + WALL, ROOT_R + WALL, ROOT_R + WALL])
    return set_screw(solid(inner, outer, H))


def set_screw(body, z=12.0, hole=4.5, width=14.0, top=20.0, out=6.0):
    """Boss on +X standing on the bed (no supports), with a radial hole through it and the sleeve wall."""
    r0, r1 = COLLAR_R + 1.2, COLLAR_R + WALL + out  # starts inside the wall, never in the bore
    # the inner face is flat, so start where its corners are still outside the bore chamfer
    boss = trimesh.creation.box([r1 - r0, width, top])
    boss.apply_translation([(r0 + r1) / 2, 0, top / 2])
    drill = trimesh.creation.cylinder(radius=hole / 2, height=r1 - COLLAR_R + 6, sections=48)
    drill.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [0, 1, 0]))
    drill.apply_translation([(r1 + COLLAR_R) / 2, 0, z])
    for m in (boss, drill):
        m.apply_scale(SHRINK)
    s = trimesh.boolean.difference([trimesh.boolean.union([body, boss], engine="manifold"), drill], engine="manifold")
    assert s.is_watertight and s.volume > 0
    return s


if __name__ == "__main__":
    for name, s in (("thread_test_ring", ring()), ("exhaust_coupler", coupler())):
        s.export("%s/%s.stl" % (sys.argv[1], name))
        print(name, "size", s.extents.round(1), "volume cm3 %.1f" % (s.volume / 1000), "ABS g %.0f" % (s.volume / 1000 * 1.04))
