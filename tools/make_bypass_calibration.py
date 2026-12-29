#!/usr/bin/env python3
"""Generate a pressure-advance + flow calibration print for bypass (no-MMU) filament.

usage: tools/make_bypass_calibration.py OUT.gcode [--material ABS] [--nozzle 245] [--bed 100]
           [--pa-start 0.015] [--pa-step 0.0025] [--pa-count 21] [--fan 20]

One job, two parts:
  1. PA pattern (front): one 3-wall, 4-layer 90 degree chevron per PA value. Every 4th chevron has its PA printed
     behind it in thousandths (35 = 0.035). Pick the chevron with the sharpest, most even tip.
  2. Flow shell (behind it): 40 x 40 x 10 mm, two walls, flow 1.00. Measure the middle of all four sides above the brim;
     flow ratio = theoretical thickness (printed by this script) / mean measured thickness.

There is deliberately no T0 in the file: with the bypass selected it would make Happy Hare unload and change tool.
Select the bypass and mark the filament loaded first (MMU_SELECT_BYPASS, feed by hand, MMU_RECOVER LOADED=1).
"""
import argparse
import math

W, H = 0.45, 0.2                                   # line width, layer height
SPACING = W - H * (1 - math.pi / 4)                # centre distance of touching lines
E_MM = ((W - H) * H + math.pi * (H / 2) ** 2) / (math.pi * (1.75 / 2) ** 2)
FIRST, FAST, SHELL, TRAVEL = 40, 120, 50, 300      # mm/s
THEORY = W + SPACING                               # two-wall thickness at flow 1.00

SEGS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc",
        "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abfgcd"}


class Gcode:
    def __init__(self):
        self.out, self.x, self.y, self.z, self.time = [], 0.0, 0.0, None, 0.0
        self.box = [1e9, 1e9, -1e9, -1e9]

    def raw(self, s):
        self.out.append(s)

    def travel(self, x, y, z):
        self.raw("G10")
        self.raw("G1 Z%.3f F900" % (z + 0.4))
        self.raw("G1 X%.3f Y%.3f F%d" % (x, y, TRAVEL * 60))
        self.raw("G1 Z%.3f F900" % z)
        self.raw("G11")
        self.time += math.hypot(x - self.x, y - self.y) / TRAVEL + 0.25
        self.x, self.y, self.z = x, y, z

    def line(self, x, y, speed):
        d = math.hypot(x - self.x, y - self.y)
        self.raw("G1 X%.3f Y%.3f E%.5f F%d" % (x, y, d * E_MM, speed * 60))
        self.time += d / speed
        for px, py in ((self.x, self.y), (x, y)):
            self.box = [min(self.box[0], px), min(self.box[1], py), max(self.box[2], px), max(self.box[3], py)]
        self.x, self.y = x, y

    def loop(self, x0, y0, x1, y1, speed, z):
        # a new layer always needs the travel (it is what sets Z), however close the start point is
        if z != self.z or math.hypot(x0 - self.x, y0 - self.y) > 1.0:
            self.travel(x0, y0, z)
        else:
            self.raw("G1 X%.3f Y%.3f F%d" % (x0, y0, speed * 60))
            self.x, self.y = x0, y0
        for x, y in ((x1, y0), (x1, y1), (x0, y1), (x0, y0)):
            self.line(x, y, speed)


def digit(g, ch, x, y, z, w=2.0, h=4.0):
    p = {"a": (0, h, w, h), "b": (w, h, w, h / 2), "c": (w, h / 2, w, 0), "d": (w, 0, 0, 0),
         "e": (0, 0, 0, h / 2), "f": (0, h / 2, 0, h), "g": (0, h / 2, w, h / 2)}
    for s in SEGS[ch]:
        xa, ya, xb, yb = p[s]
        g.travel(x + xa, y + ya, z)
        g.line(x + xb, y + yb, FIRST / 2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--material", default="ABS")
    ap.add_argument("--nozzle", type=int, default=245)
    ap.add_argument("--bed", type=int, default=100)
    ap.add_argument("--pa-start", type=float, default=0.015)
    ap.add_argument("--pa-step", type=float, default=0.0025)
    ap.add_argument("--pa-count", type=int, default=21)
    ap.add_argument("--part", choices=("both", "pa", "shell"), default="both")
    ap.add_argument("--shell-pa", type=float, default=0.04, help="pressure advance for the flow shell")
    ap.add_argument("--fan", type=int, default=20, help="part fan percent after the first layer")
    a = ap.parse_args()

    g = Gcode()
    pa_layers = 0 if a.part == "shell" else 4
    layers = pa_layers + (0 if a.part == "pa" else 50)
    side = 30 / math.sqrt(2)                       # chevron leg 30 mm at 45 degrees
    step_x = SPACING * math.sqrt(2)
    pitch = 2 * step_x + 3.5
    width = (a.pa_count - 1) * pitch + 2 * step_x + side
    x0 = 175 - width / 2
    y0 = 115.0
    y1 = y0 + 2 * side

    def layer(n, z):
        g.raw(";LAYER_CHANGE\n;Z:%.2f\n;HEIGHT:%.2f" % (z, H))
        g.raw("SET_PRINT_STATS_INFO CURRENT_LAYER=%d" % n)

    # ---- part 1: PA pattern
    for n in range(1, pa_layers + 1):
        z = n * H
        layer(n, z)
        if n == 2:
            g.raw("M106 S%d" % round(a.fan * 2.55))
        if n == 1:
            g.raw("SET_PRESSURE_ADVANCE ADVANCE=%.4f" % (a.pa_start + a.pa_step * (a.pa_count // 2)))
            for i in range(4):                     # anchor frame, outside in
                o = (3 - i) * SPACING + W / 2
                g.loop(x0 - 2 - o, y0 - o, x0 + width + 2 + o, y1 + o, FIRST, z)
            for i in range(0, a.pa_count, 4):
                label = "%02d" % round((a.pa_start + i * a.pa_step) * 1000)
                for k, ch in enumerate(label):
                    digit(g, ch, x0 + i * pitch - 2 + k * 3.2, y1 + 4 * SPACING + 2, z)
        for i in range(a.pa_count):
            g.raw("SET_PRESSURE_ADVANCE ADVANCE=%.4f" % (a.pa_start + i * a.pa_step))
            for wall in range(3):
                x = x0 + i * pitch + wall * step_x
                g.travel(x, y0, z)
                speed = FIRST if n == 1 else FAST
                g.line(x + side, y0 + side, speed)
                g.line(x, y1, speed)

    # ---- part 2: flow shell, printed behind the 0.8 mm tall pattern
    g.raw("SET_PRESSURE_ADVANCE ADVANCE=%.4f" % a.shell_pa)
    g.raw("M106 S0")
    if pa_layers:
        g.raw("G10\nG1 Z3 F900\nG11")
    sx0, sy0, s = 155.0, 180.0, 40.0
    for n in range(1, layers - pa_layers + 1):
        z = n * H
        layer(pa_layers + n, z)
        if n == 2:
            g.raw("M106 S%d" % round(a.fan * 2.55))
        speed = FIRST if n == 1 else SHELL
        if n == 1:
            for i in range(12, 0, -1):             # 5 mm brim
                o = i * SPACING
                g.loop(sx0 - o, sy0 - o, sx0 + s + o, sy0 + s + o, speed, z)
        for wall in (1, 0):
            o = wall * SPACING
            g.loop(sx0 + o, sy0 + o, sx0 + s - o, sy0 + s - o, speed, z)
    g.raw("G10")
    g.raw("G1 Z20 F900")

    b = g.box
    head = [
        "; bypass calibration: PA %.4f..%.4f step %.4f, flow shell theory %.3f mm"
        % (a.pa_start, a.pa_start + (a.pa_count - 1) * a.pa_step, a.pa_step, THEORY),
        "; estimated printing time (normal mode) = %dm %ds" % divmod(round(g.time * 1.15), 60),
        "START_PRINT BED_TEMP=%d EXTRUDER_TEMP=%d CHAMBER=0 SOAK=0 SYNC_MMU_EXTRUDER=0 MATERIAL=%s "
        "SIZE=%.1f_%.1f_%.1f_%.1f INITIAL_TOOL=0 TOOLS_USED=0 TOTAL_LAYER=%d"
        % (a.bed, a.nozzle, a.material, b[0], b[1], b[2], b[3], layers),
        "G90", "G21", "M83", "M106 S0", "SET_VELOCITY_LIMIT ACCEL=3000",
    ]
    with open(a.out, "w", newline="\n") as fh:
        fh.write("\n".join(head + g.out + ["M106 S0", "END_PRINT"]) + "\n")
    print("wrote %s\nsize %s\nextrusion time ~%.1f min\nshell theory %.3f mm at flow 1.00"
          % (a.out, ["%.1f" % v for v in b], g.time * 1.15 / 60, THEORY))


if __name__ == "__main__":
    main()
