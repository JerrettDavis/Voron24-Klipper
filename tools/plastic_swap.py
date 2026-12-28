#!/usr/bin/env python3
"""Convert a known-good single-tool PLA file from this repo to another plastic for a bypass (no-MMU) print.

usage: tools/plastic_swap.py IN.gcode OUT.gcode [--material ABS] [--nozzle 245] [--bed 100] [--fan 20]

Rewrites START_PRINT, every nozzle/bed temperature and the part-fan ceiling, and removes tool changes (a bare T0 in bypass
makes Happy Hare unload) and slicer pressure advance (START_PRINT sets it from the material table). Refuses multi-tool files.
"""
import argparse
import re

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("dst")
ap.add_argument("--material", default="ABS")
ap.add_argument("--nozzle", type=int, default=245)
ap.add_argument("--bed", type=int, default=100)
ap.add_argument("--fan", type=int, default=20, help="maximum part fan percent")
a = ap.parse_args()

out, tools, changed = [], set(), {}
for line in open(a.src, encoding="utf-8"):
    new = line
    code = line.split(";", 1)[0].strip()
    cmd = code.split(None, 1)[0] if code else ""
    if re.fullmatch(r"T\d+", cmd):
        tools.add(cmd)
        new = "; removed for bypass: %s\n" % cmd
    elif cmd == "SET_PRESSURE_ADVANCE":
        new = "; removed: %s\n" % code
    elif cmd == "START_PRINT":
        for key, val in (("BED_TEMP", a.bed), ("EXTRUDER_TEMP", a.nozzle), ("MATERIAL", a.material),
                         ("SYNC_MMU_EXTRUDER", 0), ("TOOLS_USED", 0)):
            code = re.sub(r"\s%s=\S+" % key, "", code) + " %s=%s" % (key, val)
        new = code + "\n"
    elif cmd in ("M104", "M109", "M140", "M190"):
        temp = float(re.search(r"S([\d.]+)", code).group(1))
        if temp > 0:
            new = "%s S%d\n" % (cmd, a.nozzle if cmd in ("M104", "M109") else a.bed)
    elif cmd == "M106":
        m = re.search(r"S([\d.]+)", code)
        if m and float(m.group(1)) > a.fan * 2.55:
            new = "M106 S%d\n" % round(a.fan * 2.55)
    if new != line:
        changed[cmd] = changed.get(cmd, 0) + 1
    out.append(new)
if len(tools) > 1:
    raise SystemExit("multi-tool file (%s): not convertible to bypass" % sorted(tools))
open(a.dst, "w", encoding="utf-8", newline="\n").writelines(out)
print("changed:", changed)
