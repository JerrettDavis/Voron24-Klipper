#!/usr/bin/env bash
# All downloaded STEP files -> .cache/glb/*.glb
cd "$(dirname "$0")/../.."; C=.cache/cad; mkdir -p .cache/glb
conv(){ uv run --no-project --python 3.12 --with cadquery-ocp==7.9.3.1.1 tools/explainers/step2glb.py "$1" .cache/glb/$2.glb $3 > .cache/glb/$2.log 2>&1; }
conv $C/cutter/knife.step knife .05
conv $C/cutter/arm.step arm .05 & conv $C/cutter/front.step front .08 & conv $C/cutter/back.step back .08 &
conv $C/sb/dragon.step dragon .08 & conv $C/tap/tap.step tap .1 & conv $C/sb/assembly.step sb .1 &
conv "$C/ercf/ERCF V2 b14.step" ercf .15 & conv $C/bt/BT_V1.1_release.step bt .2 & conv $C/voron/Voron_2.4r2_Assembly.step voron .3 &
wait; tail -qn2 .cache/glb/*.log
