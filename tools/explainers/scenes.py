# All explainers. CLIPS[name] = Clip(build, seconds, caption, labels). See README.md in this folder.
import collections
Clip = collections.namedtuple('Clip', 'build seconds caption labels')
CLIPS = {}


def clip(name, seconds, caption, labels=()):
    """caption: one sentence that says what the picture shows.
    labels: [(from, to, text, x, y, kind)] drawn on the picture; times and position 0..1, kind '' | good | bad | info."""
    def wrap(f):
        assert name not in CLIPS, name
        CLIPS[name] = Clip(f, seconds, caption, tuple(labels))
        return f
    return wrap


# (group, title) for the guide browser and the web page, in this order
SHELF = {
    'Printer': dict(overview="The printer", bed_clear="Clear the bed", clean_nozzle="Clean the nozzle", sensors="Sensor check", motors="Motor check",
                    homing="Homing", tap="The probe (Tap)", level="Gantry level", z_offset="Paper test", first_layer="First layer",
                    bed_mesh="Bed shape", limits="Top speed", pid_bed="Bed temperature", pid_hotend="Nozzle temperature", cables="Check the cables"),
    'Vibration': dict(belts="Belt tension", belt_tighten="Tighten a belt", shaper="Input shaper", vibration_baseline="Quick check", vibration="Quiet speeds"),
    'Extruder and filament': dict(
        extruder_tube="Take the tube off", extruder_insert="Insert filament", extruder_mark="Mark 120 mm", extruder_measure="Measure the rest",
        load_filament="Loading", temperature="Print temperature", max_flow="Highest flow", pressure_advance="Pressure advance",
        retraction="Retraction", flow="Flow", stuck_extruder="Stuck filament"),
    'ERCF': dict(selector="Selector positions", selector_speed="Selector speed", selector_blocked="Blocked selector", servo="Servo grip",
                 outlet_tube="Open the outlet", outlet_cut="Cut at the outlet", gear="Measure 200 mm", outlet_tube_back="Close the outlet",
                 encoder="Encoder", gates="Other gates", bowden="Bowden length", mmu_speed="Loading speed", residual="Left in the hotend"),
    'BoxTurtle': dict(new_spool="New spool", lane_insert="Insert filament", lane_empty="Empty a lane", lane_switches="Lane switches",
                      feeder="Feeder distance", feeder_current="Feeder power", wheels_out="Wheels: feeding out", wheels_in="Wheels: winding in",
                      spool_tangle="Tangled spool"),
}

import scenes_motion, scenes_filament, scenes_mmu  # noqa: E402,F401  they fill CLIPS

ORDER = {n: (group, title) for group, names in SHELF.items() for n, title in names.items()}
assert set(ORDER) == set(CLIPS), set(ORDER) ^ set(CLIPS)
