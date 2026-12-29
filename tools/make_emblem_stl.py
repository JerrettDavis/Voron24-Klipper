#!/usr/bin/env python3
"""JDH Productions toolbox emblem: plate (colour 1) with the raised mark, name and border (colour 2), as ONE closed STL.

usage: uv run --no-project --with numpy,shapely,trimesh,manifold3d,mapbox-earcut,matplotlib python tools/make_emblem_stl.py OUT.stl
           --svg JDH-logo.svg [--width 80] [--base 1.6] [--relief 0.8]
One colour swap at Z = base. Flat back, for double-sided tape.
"""
import argparse, os, re, sys

import shapely
import trimesh
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from shapely.affinity import scale, translate
from shapely.ops import unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_logo_stl import evenodd, tokens, bezier      # noqa: E402
import numpy as np                                      # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('out')
ap.add_argument('--svg', required=True)
ap.add_argument('--text', default='PRODUCTIONS')
ap.add_argument('--font', default=r'C:\Windows\Fonts\arialbd.ttf')
ap.add_argument('--width', type=float, default=80.)
ap.add_argument('--base', type=float, default=1.6)
ap.add_argument('--relief', type=float, default=0.8)
a = ap.parse_args()


def rings(d):
    """Absolute M L H V C Q Z, which is all this logo uses."""
    t, i, cur, out, ring, cmd = list(tokens(d.replace('Q', ' S '))), 0, np.zeros(2), [], [], None
    def take(n):
        nonlocal i
        v = t[i:i + n]; i += n
        return v
    while i < len(t):
        if isinstance(t[i], str):
            cmd = t[i]; i += 1
            if cmd == 'Z':
                out.append(ring); ring = []
                continue
        if cmd == 'M':
            cur = np.array(take(2)); ring = [cur.tolist()]; cmd = 'L'
        elif cmd == 'L':
            cur = np.array(take(2)); ring.append(cur.tolist())
        elif cmd == 'H':
            cur = np.array([take(1)[0], cur[1]]); ring.append(cur.tolist())
        elif cmd == 'V':
            cur = np.array([cur[0], take(1)[0]]); ring.append(cur.tolist())
        elif cmd == 'C':
            v = take(6); p = [np.array(v[k:k + 2]) for k in (0, 2, 4)]
            ring += bezier(cur, *p); cur = p[2]
        elif cmd == 'S':        # was Q: raise to a cubic
            v = take(4); q, e = np.array(v[:2]), np.array(v[2:])
            ring += bezier(cur, cur + 2 / 3 * (q - cur), e + 2 / 3 * (q - e), e); cur = e
        else:
            raise ValueError(cmd)
    return out


def fit(g, width, cx, bottom):
    x0, y0, x1, y1 = g.bounds
    s = width / (x1 - x0)
    g = scale(g, s, s, origin=(0, 0))
    x0, y0, x1, y1 = g.bounds
    return translate(g, cx - (x0 + x1) / 2, bottom - y0)


W, border, gap = a.width, 1.6, 5.
inner = W - 2 * (border + 1.6 + gap)
mark = scale(unary_union([evenodd(rings(d)) for d in re.findall(r'<path[^>]*\sd="([^"]+)"', open(a.svg, encoding='utf8').read())]), 1, -1, origin=(0, 0))
text = evenodd([p.tolist() for p in TextPath((0, 0), a.text, size=20, prop=FontProperties(fname=a.font)).to_polygons()])
pad = border + 1.6 + gap
text = fit(text, inner, W / 2, pad).buffer(.1)
mark = fit(mark, inner, W / 2, text.bounds[3] + 4.)
H = mark.bounds[3] + pad
plate = shapely.box(0, 0, W, H).buffer(-6).buffer(6, quad_segs=24)
frame = plate.buffer(-1.6).difference(plate.buffer(-1.6 - border))
art = unary_union([mark, text, frame])
thin = art.difference(art.buffer(-.42).buffer(.44))
print("plate %.1f x %.1f mm, black area %.0f of %.0f mm2, parts thinner than 0.84 mm: %.2f mm2" % (W, H, art.area, plate.area, thin.area))


def extrude(g, h, z):
    out = []
    for p in getattr(g, 'geoms', [g]):
        m = trimesh.creation.extrude_polygon(p, h); m.apply_translation([0, 0, z]); out.append(m)
    return out


mesh = trimesh.boolean.union(extrude(plate, a.base, 0) + extrude(art, a.relief + .01, a.base - .01), engine='manifold')
mesh.apply_translation([175 - W / 2, 175 - H / 2, 0])
assert mesh.is_watertight
mesh.export(a.out)
print("wrote", a.out, mesh.extents.round(2), "%.1f cm3" % (mesh.volume / 1000), "swap at Z", a.base)
