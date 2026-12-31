#!/usr/bin/env bash
# Photograph the real touchscreen pages with live printer data, from this working copy, without installing it.
#   usage: tools/snapshot_screens.sh <ssh target> <folder for the PNGs> [theme]
# A second KlipperScreen runs from a copy in /tmp and covers the screen for about a minute, then quits. The installed
# one keeps running underneath. The printer must be idle. Pages are only opened; no command is sent to the printer.
set -eu
pi="$1"; out="$2"; theme="${3:-Digital Spell}"
cd "$(dirname "$0")/.."
opts="-o BatchMode=yes ${SSH_OPTS:-}"
ssh $opts "$pi" 'curl -s "localhost:7125/printer/objects/query?print_stats"' | grep -Eq '"state": ?"(standby|complete|cancelled)"' ||
  { echo "the printer is not idle" >&2; exit 1; }
tar c klipperscreen klipper_extras moonraker_components tools/install-extras.sh tools/snapshot_screens.py KlipperScreen.conf |
  ssh $opts "$pi" 'set -e; rm -rf /tmp/ks-snap; mkdir -p /tmp/ks-snap/cfg /tmp/ks-snap/none/klippy/extras; tar x -C /tmp/ks-snap/cfg'
ssh $opts "$pi" "set -e; cd /tmp/ks-snap
  cp -a ~/KlipperScreen app; rm -rf app/styles/{Digital\ Spell,Orange\ Twist,Green\ Fusion,Creative\ Mix,KlipperScreen}
  CFG=/tmp/ks-snap/cfg KLIPPERSCREEN=/tmp/ks-snap/app KLIPPER=/tmp/ks-snap/none MOONRAKER=/tmp/ks-snap/none \
    GUIDES=/tmp/ks-snap/none/guides CNENV=/nonexistent XDG_DATA_HOME=/tmp/ks-snap/share bash cfg/tools/install-extras.sh >install.log
  mkdir -p ~/.local/share/fonts/voron-ui; cp cfg/klipperscreen/fonts/*.ttf ~/.local/share/fonts/voron-ui/; fc-cache ~/.local/share/fonts/voron-ui
  cp cfg/tools/snapshot_screens.py app/addons/zz_snapshot.py
  # Its own application id: with the installed one's, GTK would only raise the running screen and exit.
  sed -i 's/org.klipperscreen.KlipperScreen"/org.klipperscreen.Snapshot"/' app/screen.py
  sed 's/^theme: .*/theme: $theme/' cfg/KlipperScreen.conf > KlipperScreen.conf
  SNAPSHOT_PROFILE=${SNAPSHOT_PROFILE:-} DISPLAY=:0 timeout 200 ~/.KlipperScreen-env/bin/python app/screen.py -c /tmp/ks-snap/KlipperScreen.conf -l /tmp/ks-snap/ks.log >run.log 2>&1 || true
  grep -E '^[0-9-]+ .*(snapshot|Traceback|ERROR)' ks.log | cut -c24- | head -80 || true"
mkdir -p "$out"
ssh $opts "$pi" 'test -d /tmp/ks-snap/out && cd /tmp/ks-snap/out && tar c .' | tar x -C "$out"
