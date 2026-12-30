#!/usr/bin/env bash
# Copy this repo's own Klipper modules, Moonraker component and KlipperScreen page to where those programs look for them.
#   usage: tools/install-extras.sh [--check]     --check only compares, exit status 1 if something differs
# The 3D guides (media/guides) go to ~/printer_data/guides, read by the KlipperScreen page and by the web page /server/guides/.
# Restarts nothing. Afterwards restart the klipper *service* (RESTART does not reload Python code), moonraker and KlipperScreen.
set -eu
CFG="${CFG:-$(cd "$(dirname "$0")/.." && pwd)}"
EXTRAS="${KLIPPER:-$HOME/klipper}/klippy/extras"
PANELS="${KLIPPERSCREEN:-$HOME/KlipperScreen}/panels"
GUIDES="${GUIDES:-$HOME/printer_data/guides}"
COMPONENTS="${MOONRAKER:-$HOME/moonraker}/moonraker/components"
check=0; [ "${1:-}" = "--check" ] && check=1
differs=0

put() { # source, destination folder
  dst="$2/$(basename "$1")"
  if cmp -s "$1" "$dst"; then return 0; fi
  differs=1
  if [ "$check" = 1 ]; then echo "         differs: $dst"; return 0; fi
  mkdir -p "$2"
  # written beside the target and renamed, so a running program never sees half a file
  cp "$1" "$dst.new" && mv "$dst.new" "$dst"
  echo "installed $dst"
}

[ -d "$EXTRAS" ] || { echo "Klipper not found at $EXTRAS"; exit 1; }
for f in "$CFG"/klipper_extras/*.py; do put "$f" "$EXTRAS"; done
for f in "$CFG"/klipper_extras/cal_wizard/*.py; do put "$f" "$EXTRAS/cal_wizard"; done
for f in "$CFG"/klipper_extras/printer_guard/*.py; do put "$f" "$EXTRAS/printer_guard"; done
if [ -d "$COMPONENTS" ]; then
  for f in "$CFG"/moonraker_components/*.py "$CFG"/moonraker_components/*.json; do put "$f" "$COMPONENTS"; done
else
  echo "Moonraker not found at $COMPONENTS, skipped its component"
fi
if [ -d "$PANELS" ]; then
  for f in "$CFG"/klipperscreen/panels/*.py; do put "$f" "$PANELS"; done
else
  echo "KlipperScreen not found at $PANELS, skipped its page"
fi
for f in "$CFG"/media/guides/*; do [ -f "$f" ] && put "$f" "$GUIDES"; done
[ "$check" = 0 ] || [ "$differs" = 0 ]
