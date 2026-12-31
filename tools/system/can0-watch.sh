#!/bin/sh
# Sets the CAN interface up again when it is down, stuck in bus-off, or back after a re-plug. Run by can0-watch.timer.
# (The USB adapter cannot restart itself: "restart-ms" is not supported by gs_usb on this one.)
# A working interface is never touched. To keep can0 down on purpose: sudo systemctl stop can0-watch.timer
IF="${1:-can0}"
detail=$(ip -d link show "$IF" 2>/dev/null) || exit 0    # no adapter: nothing to set up
case "$detail" in
  *"can state ERROR-ACTIVE"*|*"can state ERROR-WARNING"*|*"can state ERROR-PASSIVE"*) exit 0 ;;
esac
echo "$IF is not running, setting it up"
ip link set "$IF" down
ip link set "$IF" type can bitrate 1000000 && ip link set "$IF" txqueuelen 1024 && ip link set "$IF" up
