# 3D guides

Short silent films, rendered with Blender from the open CAD of the machines, in this printer's colours and size
(350 mm bed, 12 gates). The wizards, the printer guard and the web page show them. Results: `media/guides/`.

| File | Does |
|---|---|
| `fetch-cad.sh` | downloads the CAD at fixed commits to `.cache/cad` (130 MB) |
| `convert.sh`, `step2glb.py` | STEP to meshes in `.cache/glb` (about 4 min) |
| `prep.py` | builds `.cache/kit.blend`: one object per moving part, recoloured, stretched to size |
| `stage.py` | light, camera, arrows, filament, ruler, spool, and the `Kit` of machine parts |
| `scenes*.py` | one function per guide, its caption and labels. `SHELF` in `scenes.py` sets group, title and order |
| `render.py`, `encode.py` | frames in `.cache/frames`; labels, H.264 film and still picture in `media/guides` |
| `build.sh [guide...]` | renders and encodes. All of them take about half an hour on an RTX 4090 |

From nothing: `fetch-cad.sh`, `convert.sh`, `blender -b --factory-startup -P tools/explainers/prep.py`, `build.sh`.
Quick look at one moment: `blender -b --factory-startup -P tools/explainers/render.py -- --at 0.5 --samples 16 <guide>`.

To add a guide: write a scene, add it to `SHELF`, `build.sh <name>`, then use `clip='<name>'` in a wizard step or add it to `CLIPS` in
`klipper_extras/printer_guard/rules.py`. A wizard shows the guide with its own name if a step names none.
`tools/test_guides.py` finds missing ones.

What is not the real thing: hotend cut-aways, spools, ruler, snips, pen, caliper and prints are drawn here, not CAD. The mount of the
Filametrix cutter arm is left out, because its exact position is not in the published files. BoxTurtle skirts have the
standard pattern.

## Sources and licence

All CAD is licensed under the GPL v3, and so are the films made from it.

| Machine | Repository | Commit |
|---|---|---|
| Voron 2.4 | [VoronDesign/Voron-2](https://github.com/VoronDesign/Voron-2) | `7b32e40` |
| Stealthburner, Clockwork 2, Dragon printhead | [VoronDesign/Voron-Stealthburner](https://github.com/VoronDesign/Voron-Stealthburner) | `1572a42` |
| Tap | [VoronDesign/Voron-Tap](https://github.com/VoronDesign/Voron-Tap) | `29e9000` |
| ERCF v2, cutter printhead | [Enraged-Rabbit-Community/ERCF_v2](https://github.com/Enraged-Rabbit-Community/ERCF_v2) | `aa1e1c9` |
| BoxTurtle | [ArmoredTurtle/BoxTurtle](https://github.com/ArmoredTurtle/BoxTurtle) | `1fc4b19` |
