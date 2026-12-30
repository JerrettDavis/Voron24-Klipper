#!/usr/bin/env bash
# Keep a known-good state of the printer, and go back to it. Run on the Pi.
#   tools/snapshot.sh save [--firmware]     into ~/known-good/<time>/ ; --firmware also builds an image for every board
#   tools/snapshot.sh list
#   tools/snapshot.sh rollback <folder> [--yes]     without --yes it only says what it would do
# save changes nothing on the printer. rollback refuses during a print, saves the present state first, and flashes no board.
# Python environments and system packages are not included. Copy the folder off the Pi now and then: an SD card can die.
set -eu
CFG="${CFG:-$HOME/printer_data/config}"
ROOT="${SNAPSHOTS:-$HOME/known-good}"
MR="${MR:-http://127.0.0.1:7125}"
REPOS="klipper moonraker Happy-Hare KlipperScreen klippain_config klippain_shaketune crowsnest"

state() {
  curl -fsS -m 5 "$MR/printer/objects/query?print_stats" 2>/dev/null |
    python3 -c 'import sys,json; print(json.load(sys.stdin)["result"]["status"]["print_stats"]["state"])' 2>/dev/null || echo unknown
}

save() {
  dir="$ROOT/$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$dir/diffs"
  for r in $REPOS printer_data/config; do
    [ -d "$HOME/$r/.git" ] || continue
    printf '%s %s %s\n' "$r" "$(git -C "$HOME/$r" rev-parse HEAD)" "$(git -C "$HOME/$r" describe --tags --always --dirty)"
    n="$(basename "$r")"
    git -C "$HOME/$r" diff HEAD --binary > "$dir/diffs/$n.diff"
    git -C "$HOME/$r" ls-files --others --exclude-standard > "$dir/diffs/$n.untracked"
  done > "$dir/versions.txt"
  { cat /etc/os-release; uname -a; curl -fsS -m 10 "$MR/printer/objects/query?mcu" || true; } > "$dir/system.txt"
  # the whole config folder, with what git does not track; the Klippain links stay links
  tar -C "$HOME/printer_data" -czf "$dir/config.tar.gz" config
  [ -d "$HOME/printer_data/database" ] && tar -C "$HOME/printer_data" -czf "$dir/database.tar.gz" database
  [ -d "$HOME/mainsail" ] && tar -C "$HOME" -czf "$dir/mainsail.tar.gz" mainsail
  # untracked files in klipper: other projects' modules and the build settings
  (cd "$HOME/klipper" && { git ls-files --others --exclude-standard; ls .config* config.* 2>/dev/null || true; } |
    sort -u | tar -czf "$dir/klipper-untracked.tar.gz" -T -)
  if [ "${1:-}" = "--firmware" ]; then
    mkdir -p "$dir/firmware"
    for c in "$CFG"/firmware/*.config; do
      name="$(basename "$c" .config)"
      work="$(mktemp -d)"
      cp "$c" "$work/.config"
      if make -C "$HOME/klipper" KCONFIG_CONFIG="$work/.config" OUT="$work/out/" -j4 > "$dir/firmware/$name.log" 2>&1; then
        for f in klipper.bin klipper.uf2; do
          [ -f "$work/out/$f" ] && cp "$work/out/$f" "$dir/firmware/$name.${f##*.}"
        done
        cp "$c" "$dir/firmware/"
      else
        echo "firmware $name did not build, see $dir/firmware/$name.log" >&2
      fi
      rm -rf "$work"
    done
  fi
  (cd "$dir" && find . -type f ! -name SHA256SUMS -print0 | xargs -0 sha256sum > SHA256SUMS)
  echo "$dir"
}

rollback() {
  dir="$1"; go="${2:-}"
  [ -f "$dir/versions.txt" ] || { echo "no snapshot at $dir"; exit 1; }
  (cd "$dir" && sha256sum --quiet -c SHA256SUMS) || { echo "the snapshot is damaged"; exit 1; }
  run() { if [ "$go" = "--yes" ]; then echo "+ $*"; "$@"; else echo "would: $*"; fi; }
  if [ "$go" = "--yes" ]; then
    case "$(state)" in printing|paused) echo "a print is running"; exit 1 ;; esac
    echo "present state saved in $(save)"
    run sudo systemctl stop KlipperScreen klipper moonraker
  fi
  while read -r r sha _; do
    # the config folder comes back whole from its archive, below
    [ "$r" = printer_data/config ] && continue
    [ "$(git -C "$HOME/$r" rev-parse HEAD)" = "$sha" ] && continue
    run git -C "$HOME/$r" stash push -m "before rollback"
    run git -C "$HOME/$r" reset -q --hard "$sha"      # stays on its branch, so updates keep working
    n="$(basename "$r")"
    [ -s "$dir/diffs/$n.diff" ] && run git -C "$HOME/$r" apply "$dir/diffs/$n.diff"
  done < "$dir/versions.txt"
  # moved aside, not unpacked over: a file added since (a new .cfg in mmu/base) must not stay
  aside="$ROOT/replaced-$(date +%Y%m%d-%H%M%S)"
  run mkdir -p "$aside"
  run mv "$CFG" "$aside/config"
  run tar -C "$HOME/printer_data" -xzf "$dir/config.tar.gz"
  if [ -f "$dir/database.tar.gz" ]; then
    run mv "$HOME/printer_data/database" "$aside/database"
    run tar -C "$HOME/printer_data" -xzf "$dir/database.tar.gz"
  fi
  if [ -f "$dir/mainsail.tar.gz" ]; then
    run mv "$HOME/mainsail" "$aside/mainsail"
    run tar -C "$HOME" -xzf "$dir/mainsail.tar.gz"
  fi
  run tar -C "$HOME/klipper" -xzf "$dir/klipper-untracked.tar.gz"
  run "$CFG/tools/install-extras.sh"
  run sudo systemctl start moonraker klipper KlipperScreen
  [ -d "$dir/firmware" ] && echo "Firmware images of that state: $dir/firmware (flash only if the boards were flashed since)"
  return 0
}

case "${1:-}" in
  save) save "${2:-}" ;;
  list) ls -1 "$ROOT" 2>/dev/null ;;
  rollback) [ $# -ge 2 ] || { echo "which snapshot?"; exit 2; }; rollback "$2" "${3:-}" ;;
  *) sed -n '2,7p' "$0"; exit 2 ;;
esac
