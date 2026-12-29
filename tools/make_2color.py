"""Derive a two-colour test from an OrcaSlicer single-colour G-code: insert T1 at the start of a given layer.

usage: make_2color.py IN.gcode OUT.gcode [--layer 9] [--tools 0,1]

Edits to the slicer output: START_PRINT gains SYNC_MMU_EXTRUDER=1 if missing, the first tool is selected right after it, and the second
tool goes in where the nozzle, still lifted and retracted, has reached the first point of the chosen layer. So whatever oozes after
the change lands under the second colour, not on the finished first one.
"""
import argparse
import re

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("dst")
ap.add_argument("--layer", type=int, default=9)
ap.add_argument("--tools", default="0,1", help="first and second tool")
a = ap.parse_args()
first, second = map(int, a.tools.split(","))

out, state = [], 0      # 0 before START_PRINT, 1 before the layer, 2 layer started and waiting for the travel, 3 done
for l in open(a.src, encoding="utf-8").read().split("\n"):
    if l.startswith("START_PRINT ") and state == 0:
        if "SYNC_MMU_EXTRUDER" not in l:
            l = l.replace(" MATERIAL=", " SYNC_MMU_EXTRUDER=1 MATERIAL=", 1)
        out += [re.sub(r"INITIAL_TOOL=\d+", "INITIAL_TOOL=%d" % first, l), "T%d" % first]
        state = 1
        continue
    out.append(l)
    if state == 1 and l.strip() == "SET_PRINT_STATS_INFO CURRENT_LAYER=%d" % a.layer:
        state = 2
    elif state == 2:
        assert "G11" not in l and not re.search(r"\sE", l.split(";")[0]), "extrusion before the first travel of the layer"
        if re.match(r"G1 X\S+ Y\S+ Z\S+", l):
            out += ["; CHANGE_FILAMENT (post-processed: colour change at layer %d)" % a.layer, "T%d" % second]
            state = 3
assert state == 3, "start line or layer marker not found"
open(a.dst, "w", encoding="utf-8", newline="\n").write("\n".join(out))
print("wrote", a.dst, "T%d at layer %d" % (second, a.layer))
