#!/usr/bin/env python3
"""BoxTurtle lane -> ERCF gate commissioning test (cold, no toolhead moves). Run on the Pi:

  bt_gate_test.py LANE GATE [--cap 1500]      full test: feed until the encoder counts, synced moves, retract, park
  bt_gate_test.py LANE GATE --park-from MM    only retract and park, tip is MM past the encoder

Needs mmu/base/zz_bt_{feeders,wheels}_commissioning.cfg. Selector must already be on GATE with nothing bridging it.
"""
import argparse, json, time, urllib.error, urllib.parse, urllib.request

B = "http://localhost:7125"
CURRENT, FEED_SPEED, SYNC_SPEED, PARK = 0.8, 100, 100, 16.0


def get(p):
    return json.load(urllib.request.urlopen(B + p, timeout=60))["result"]


def g(s):
    req = urllib.request.Request(B + "/printer/gcode/script?" + urllib.parse.urlencode({"script": s}), method="POST")
    try:
        urllib.request.urlopen(req, timeout=180).read()
    except urllib.error.HTTPError as e:
        raise SystemExit("G-code failed: %s\n%s" % (s, e.read().decode()[:500]))


def mmu():
    return get("/printer/objects/query?mmu")["status"]["mmu"]


def enc():
    time.sleep(0.25)
    return mmu()["encoder"]["encoder_pos"]


def measured(cmd):
    e = enc()
    g(cmd + "\nM400")
    return enc() - e  # the encoder counts up in both directions


class Lane:
    def __init__(self, n):
        self.n, self.synced = n, False

    def sync(self, on):
        if on:
            g("MMU_STEPPER STEPPER=bt_feed_%d ENABLE=1" % self.n)
        g("MMU_STEPPER_SYNC_MANUAL_MOTION STEPPER=bt_feed_%d MOTION_SOURCE=%s" % (self.n, "unit0_gear" if on else ""))
        self.synced = on

    def stop(self):
        try:
            if self.synced:
                self.sync(False)
        finally:
            g("BT_OFF\nMMU_SERVO POS=up")

    def move(self, d):
        """One continuous move of the ERCF gear with the feeder synced to it; BT_FEED sequences the wheel."""
        return measured("BT_FEED LANE=%d STEPPER=unit0_gear MOVE=%.2f SPEED=%d" % (self.n, d, SYNC_SPEED))


def feed(lane, cap, fast):
    tot = 0.0
    if fast:
        m = measured("BT_FEED LANE=%d MOVE=%.0f SPEED=%d" % (lane.n, fast, FEED_SPEED))
        tot = fast
        if m > 15:
            return tot, m
    while tot < cap:
        m = measured("BT_FEED LANE=%d MOVE=100 SPEED=%d" % (lane.n, FEED_SPEED))
        tot += 100
        if m > 15:
            return tot, m
    raise SystemExit("FAIL: fed %.0f mm and the encoder saw nothing" % tot)


def retract(lane, tip):
    if tip > 100:
        m = lane.move(-(tip - 30))
        print("retract %.0f: measured %.1f" % (tip - 30, m))
        if m < 0.75 * (tip - 30):
            raise SystemExit("FAIL: slipping on retract, stopped before parking")
    for i in range(12):
        m = lane.move(-20)
        print("  chunk -20: measured %.1f" % m)
        if m < 10:  # the tip left the encoder about m mm into this chunk
            extra = PARK - (20 - m)
            if extra > 0:
                lane.move(-extra)
            print("PARKED about %.0f mm behind the encoder" % max(PARK, 20 - m))
            return
    raise SystemExit("FAIL: encoder still counting after the expected distance")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lane", type=int)
    ap.add_argument("gate", type=int)
    ap.add_argument("--cap", type=float, default=1500)
    ap.add_argument("--fast", type=float, default=0, help="first leg in one move; keep it shorter than the tube")
    ap.add_argument("--park-from", type=float)
    ap.add_argument("--speed", type=float, default=SYNC_SPEED, help="synced move speed, mm/s")
    a = ap.parse_args()
    globals()["SYNC_SPEED"] = a.speed
    if a.lane not in range(12) or a.lane == 5:
        raise SystemExit("lane %d is not available" % a.lane)
    s = mmu()
    if s["gate"] != a.gate or s["is_locked"] or s["sync_drive"] or s["filament_pos"] != 0:
        raise SystemExit("MMU not ready: gate %s filament_pos %s" % (s["gate"], s["filament_pos"]))
    lane = Lane(a.lane)
    try:
        g("SET_TMC_CURRENT STEPPER=bt_feed_%d CURRENT=%s\nMMU_SERVO POS=up" % (a.lane, CURRENT))
        tip = a.park_from
        if tip is None:
            fed, tip = feed(lane, a.cap, a.fast)
            print("lane %d reached the gate %d encoder after %.0f mm" % (a.lane, a.gate, fed))
        g("MMU_SERVO POS=down")
        lane.sync(True)
        if a.park_from is None:
            r = lane.move(300)
            tip += r
            print("synced +300: measured %.1f" % r)
            if r < 255:
                raise SystemExit("FAIL: synced feed is slipping")
        retract(lane, tip)
        print("PASS lane %d gate %d" % (a.lane, a.gate))
    finally:
        lane.stop()


if __name__ == "__main__":
    main()
