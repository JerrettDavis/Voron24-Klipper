#!/usr/bin/env bash
# Copy this repo's own modules, KlipperScreen pages and themes to where those programs look for them.
#   usage: tools/install-extras.sh [--check]     --check only compares, exit status 1 if something differs
# The 3D guides (media/guides) go to ~/printer_data/guides, read by the KlipperScreen page and by the web page /server/guides/.
# Restarts nothing. Afterwards restart the klipper *service* (RESTART does not reload Python code), moonraker and KlipperScreen.
set -eu
CFG="${CFG:-$(cd "$(dirname "$0")/.." && pwd)}"
EXTRAS="${KLIPPER:-$HOME/klipper}/klippy/extras"
PANELS="${KLIPPERSCREEN:-$HOME/KlipperScreen}/panels"
STYLES="${KLIPPERSCREEN:-$HOME/KlipperScreen}/styles"
GUIDES="${GUIDES:-$HOME/printer_data/guides}"
COMPONENTS="${MOONRAKER:-$HOME/moonraker}/moonraker/components"
check=0; [ "${1:-}" = "--check" ] && check=1
differs=0

put() { # source, destination folder
  local dst="$2/$(basename "$1")"
  if cmp -s "$1" "$dst"; then return 0; fi
  differs=1
  if [ "$check" = 1 ]; then echo "         differs: $dst"; return 0; fi
  mkdir -p "$2"
  # written beside the target and renamed, so a running program never sees half a file
  cp "$1" "$dst.new" && mv "$dst.new" "$dst"
  echo "installed $dst"
}

link() { # target relative to the link's folder, destination
  if [ -L "$2" ] && [ "$(readlink "$2")" = "$1" ] && [ -e "$2" ]; then return 0; fi
  differs=1
  if [ "$check" = 1 ]; then echo "         differs: $2"; return 0; fi
  [ ! -e "$2" ] && [ ! -L "$2" ] || { echo "refusing to replace $2 with a theme link" >&2; exit 1; }
  mkdir -p "$(dirname "$2")"
  ln -s "$1" "$2"
  echo "installed $2"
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
  if [ -d "$CFG/klipperscreen/addons" ]; then
    grep -q 'def _load_addons(' "$(dirname "$PANELS")/screen.py" ||
      { echo "KlipperScreen lacks its native add-on hook; preserve it and upgrade before enabling simple UI" >&2; exit 1; }
    for f in "$CFG"/klipperscreen/addons/*.py; do put "$f" "$(dirname "$PANELS")/addons"; done
  fi
  for f in "$CFG"/klipperscreen/panels/*.py; do put "$f" "$PANELS"; done
  for f in "$CFG"/klipperscreen/panels/*.css; do [ -f "$f" ] || continue; put "$f" "$PANELS"; done
  # The themes' typeface. Without it they fall back to a system font, so it travels with them.
  FONTS="${FONTS:-$HOME/.local/share/fonts/voron-ui}"
  for f in "$CFG"/klipperscreen/fonts/*; do
    [ -f "$f" ] || continue
    put "$f" "$FONTS"
  done
  if [ "$check" != 1 ] && command -v fc-cache >/dev/null && [ -d "$FONTS" ]; then fc-cache "$FONTS"; fi
  [ -d "$STYLES/z-bolt/images" ] || { echo "KlipperScreen's stock z-bolt theme is missing" >&2; exit 1; }
  link z-bolt "$STYLES/KlipperScreen"
  for theme in "$CFG"/klipperscreen/themes/*; do
    [ -d "$theme" ] || continue
    dst="$STYLES/$(basename "$theme")"
    for f in "$theme"/style.css "$theme"/style.conf; do put "$f" "$dst"; done
    for f in "$theme"/images/*.svg; do put "$f" "$dst/images"; done
    # KlipperScreen does not fall back for missing icons: link every remaining stock glyph, without copying or editing it.
    for f in "$STYLES"/z-bolt/images/*; do
      [ -f "$f" ] || continue
      name="$(basename "$f")"
      [ -f "$theme/images/$name" ] || link "../../z-bolt/images/$name" "$dst/images/$name"
    done
  done
else
  echo "KlipperScreen not found at $PANELS, skipped its page"
fi
# crowsnest 4.1 looks for libcamera-hello to find a camera on the Pi's camera connector; Raspberry Pi OS now calls it rpicam-hello.
SHIM="${SHIM:-$HOME/.local/lib/crowsnest-compat}"
CNENV="${CNENV:-$HOME/printer_data/systemd/crowsnest.env}"
if [ -f "$CNENV" ] && command -v rpicam-hello >/dev/null && ! [ -e /usr/bin/libcamera-hello ]; then
  put "$CFG/tools/system/libcamera-hello" "$SHIM"
  [ "$check" = 1 ] || chmod +x "$SHIM/libcamera-hello"
  if ! grep -q "^PATH=.*$SHIM" "$CNENV"; then
    differs=1
    if [ "$check" = 1 ]; then echo "         differs: $CNENV"
    else
      [ -z "$(tail -c1 "$CNENV")" ] || echo >> "$CNENV"
      echo "PATH=$SHIM:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" >> "$CNENV"
      echo "updated $CNENV"
    fi
  fi
fi
for f in "$CFG"/media/guides/*; do [ -f "$f" ] && put "$f" "$GUIDES"; done
[ "$check" = 0 ] || [ "$differs" = 0 ]
