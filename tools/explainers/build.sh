#!/usr/bin/env bash
# Render and encode the 3D guides.   usage: build.sh [clip...]     (JOBS=2 Blender processes at once; more run out of graphics memory)
# Needs .cache/kit.blend, see README.md.
cd "$(dirname "$0")/../.." || exit 1
BLENDER="${BLENDER:-/c/Program Files/Blender Foundation/Blender 5.2/blender.exe}"
JOBS="${JOBS:-2}"
run() { "$BLENDER" -b --factory-startup -P tools/explainers/render.py -- "$@"; }
run --list > /dev/null || exit 1          # writes .cache/clips.json
[ $# -gt 0 ] || set -- $(uv run --no-project python -c "import json; print(*json.load(open('.cache/clips.json', encoding='utf8')))" | tr -d '\r')
all=("$@"); fail=0; pids=()
for ((j = 0; j < JOBS; j++)); do
  part=(); for ((i = j; i < ${#all[@]}; i += JOBS)); do part+=("${all[i]}"); done
  [ ${#part[@]} -gt 0 ] || continue
  for c in "${part[@]}"; do rm -f ".cache/frames/$c/"*.png; done
  run "${part[@]}" > ".cache/render$j.log" 2>&1 & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" || fail=1; done
[ $fail = 0 ] || { echo "a render failed, see .cache/render*.log"; exit 1; }
uv run --no-project --with pillow python tools/explainers/encode.py "${all[@]}"
