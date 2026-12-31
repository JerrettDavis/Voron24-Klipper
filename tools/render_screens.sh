#!/usr/bin/env bash
# Render the touchscreen pages on the printer's GTK, offscreen, from this working copy. Installs and restarts nothing.
#   usage: tools/render_screens.sh <ssh target> <folder for the PNGs> [theme]
# The pages are drawn with simulated printer data by tools/test_simple_gtk.py, which also checks sizes and behaviour.
set -eu
pi="$1"; out="$2"; theme="${3:-Digital Spell}"
cd "$(dirname "$0")/.."
opts="-o BatchMode=yes ${SSH_OPTS:-}"
tar c klipperscreen tools/test_simple_gtk.py KlipperScreen.conf |
  ssh $opts "$pi" 'set -e; rm -rf /tmp/ks-render; mkdir -p /tmp/ks-render ~/.local/share/fonts/voron-ui
    tar x -C /tmp/ks-render; cp /tmp/ks-render/klipperscreen/fonts/*.ttf ~/.local/share/fonts/voron-ui/; fc-cache ~/.local/share/fonts/voron-ui'
status=0
ssh $opts "$pi" "cd /tmp/ks-render && DISPLAY=:0 SIMPLE_UI_THEME='$theme' SIMPLE_UI_PREVIEWS=/tmp/ks-render/out ~/.KlipperScreen-env/bin/python -m unittest discover -s tools -p test_simple_gtk.py 2>&1" || status=$?
mkdir -p "$out"
ssh $opts "$pi" 'cd /tmp/ks-render/out 2>/dev/null && tar c .' | tar x -C "$out"
exit $status
