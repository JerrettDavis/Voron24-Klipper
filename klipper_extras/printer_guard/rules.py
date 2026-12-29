# What an error message means and what to do about it. Only messages that were checked against the installed sources.
import collections, re

Rule = collections.namedtuple('Rule', 'pattern code level title text wizard command info')


def rule(pattern, code, level, title, text, wizard='', command='', info=False):
    """level: 'act' = someone has to do something, 'warn' = worth knowing. info: also look at normal console lines, not only errors.
    {0}, {1} in title, text and command are the groups of the pattern."""
    return Rule(re.compile(pattern, re.I | re.S), code, level, title, text, wizard, command, info)


# the 3D guide (media/guides) that shows what to do, by problem code
CLIPS = {
    'probe_scatter': 'clean_nozzle', 'probe_dirty': 'clean_nozzle', 'probe_stuck': 'tap', 'probe_silent': 'cables', 'level_failed': 'level',
    'home_silent': 'homing', 'home_stuck': 'homing', 'not_homed': 'bed_clear', 'thermistor': 'cables', 'heater_slow': 'cables',
    'driver_short': 'cables', 'driver_error': 'cables', 'board_lost': 'cables', 'board_reset': 'cables', 'accel_silent': 'cables',
    'mmu_clog': 'spool_tangle', 'mmu_runout': 'new_spool', 'mmu_empty': 'lane_insert', 'mmu_stuck': 'stuck_extruder',
    'selector_uncal': 'selector', 'selector_blocked': 'selector_blocked', 'mmu_pickup': 'servo', 'mmu_slip': 'spool_tangle',
    'mmu_load': 'bowden', 'mmu_unload': 'stuck_extruder', 'lane_grip': 'lane_insert', 'lane_move': 'lane_switches',
}


def clip_for(code):
    return CLIPS.get(code) or ('' if code.startswith('lane_distance') else 'lane_switches' if code.startswith('lane_') else '')


RULES = [
    # ---- probe and homing
    rule(r"Probe samples exceed samples_tolerance", 'probe_scatter', 'act', "The probe readings do not agree",
         "Usually plastic on the nozzle tip. Clean the nozzle while it is warm, check that the toolhead does not wobble, then run "
         "the gantry level check.", 'level'),
    rule(r"Retries aborting: .*increasing|Too many retries", 'level_failed', 'act', "The gantry could not be levelled",
         "Each round got worse or did not settle. Check that all four Z belts are tight, no Z motor is unplugged or hot, and "
         "nothing blocks the gantry.", 'level'),
    rule(r"Probe triggered prior to movement", 'probe_stuck', 'act', "The probe was already triggered",
         "Something holds the nozzle up: plastic between nozzle and bed, or a toolhead that does not drop back. Push the toolhead "
         "up and let go, it must fall back by itself.", 'sensors'),
    rule(r"No trigger on (?:probe|z\w*) after full movement", 'probe_silent', 'act', "The probe never triggered",
         "The nozzle touched nothing. Check that the bed plate is on and the probe cable is plugged in."),
    rule(r"No trigger on (\w+) after full movement", 'home_silent', 'act', "Axis {0} did not find its end",
         "The motor stall was not detected. Check for a blocked or slack belt, then test the homing.", 'homing'),
    rule(r"Endstop (\S+) still triggered after retract", 'home_stuck', 'act', "The endstop of {0} stays triggered",
         "The axis moved away but the sensor did not release. Move the head to the middle by hand with the motors off and home again.",
         'homing'),
    rule(r"Must home (?:axis )?(?:first|before)", 'not_homed', 'warn', "The printer is not homed",
         "Make sure the bed is empty, then home all axes."),
    rule(r"Move out of range", 'out_of_range', 'warn', "A move would leave the print area",
         "Check in the slicer that the model fits the bed and that the right printer is selected."),
    # ---- heaters
    rule(r"Heater (\S+) not heating at expected rate", 'heater_slow', 'act', "{0} did not heat as expected",
         "Klipper switched everything off to be safe. Switch the power off and check that the heater wires and the temperature sensor are "
         "firmly in place. If the hardware is fine, tune the temperature control."),
    rule(r"ADC out of range", 'thermistor', 'act', "A temperature sensor reads nonsense",
         "Its cable is broken, shorted or unplugged. Look for the sensor that shows a wrong temperature and check its plug and cable."),
    rule(r"Extrude below minimum temp", 'cold_extrude', 'warn', "The nozzle is too cold to push filament", "Heat the nozzle first."),
    # ---- motor drivers
    rule(r"TMC '([^']+)' reports error:.*(?:\bot=1|Overtemp)", 'driver_hot', 'act', "Motor driver {0} is too hot",
         "Let it cool down. Check the electronics fan, then the motor current."),
    rule(r"TMC '([^']+)' reports error:.*(?:s2g|s2vs|Short)", 'driver_short', 'act', "Motor driver {0} reports a short circuit",
         "Switch the power off before touching anything. Check the motor cable for a pinched or broken wire."),
    rule(r"TMC '([^']+)' reports error", 'driver_error', 'act', "Motor driver {0} reports a fault",
         "Switch the power off and on once. If it returns, check the motor plug and the driver.", 'sensors'),
    rule(r"Unable to (?:read|write) tmc uart '([^']+)'", 'driver_silent', 'act', "Motor driver {0} does not answer",
         "Check that the 24 V supply is on and the driver is seated.", 'sensors'),
    # ---- boards
    rule(r"Shutdown due to webhooks request|Shutdown due to M112|shutdown: Command request", 'estop', 'act', "Emergency stop",
         "Someone or some program pressed the emergency stop. Check that the printer is safe, then use Firmware Restart."),
    rule(r"Lost communication with MCU '([^']+)'|Timeout with MCU '([^']+)'", 'board_lost', 'act', "The connection to board {0} was lost",
         "Check its power and data cable and the CAN plugs, then use Firmware Restart. A cable that moves with the toolhead often "
         "fails only in some positions."),
    rule(r"MCU '([^']+)' spontaneous restart", 'board_reset', 'act', "Board {0} restarted by itself",
         "That is nearly always its power supply. Check the 24 V plug and wires of this board."),
    rule(r"Timer too close|Rescheduled timer in the past|Missed scheduling of next", 'too_late', 'act', "A command reached a board too late",
         "The Raspberry Pi or the CAN bus was overloaded for a moment. Use Firmware Restart. If it happens again, stop other programs "
         "on the Pi and check the CAN plugs and terminators."),
    rule(r"Invalid adxl345 id|adxl345.*(?:not|no) (?:respond|data)|No accelerometer measurements found", 'accel_silent', 'act',
         "The accelerometer does not answer", "Check its plug on the toolhead board.", 'sensors'),
    # ---- MMU
    rule(r"clog/tangle has been detected|A clog has been detected|A tangle has been detected", 'mmu_clog', 'act', "The filament stopped moving",
         "Look at the spool first: a crossed winding is the usual cause. Then check for a clogged nozzle. When the filament moves "
         "freely, press Resume."),
    rule(r"Runout detected on|Filament runout occurred", 'mmu_runout', 'act', "The filament ran out",
         "Put a new spool of the same material in this lane and wait until it has loaded, then press Resume."),
    rule(r"Gate (\d+) is empty", 'mmu_empty', 'act', "Gate {0} has no filament", "Insert filament in this lane.", '', "MMU_PRELOAD GATE={0}"),
    rule(r"filament is stuck in extruder", 'mmu_stuck', 'act', "The filament is stuck in the extruder",
         "Heat the nozzle to printing temperature and unload again. If it stays stuck, open the extruder and look for a swollen tip."),
    rule(r"stuck somewhere", 'mmu_jam', 'act', "The filament is stuck on its way",
         "Do not pull hard. Check the tube from the lane to the ERCF for a kink or a broken piece, then run MMU_RECOVER."),
    rule(r"Selector is not calibrated", 'selector_uncal', 'act', "The selector positions are unknown", "Teach the gate positions once.",
         'selector'),
    rule(r"Homing selector failed|Selector touch operation detected blockage|Unblocking selector|attempts at homing failed", 'selector_blocked',
         'act', "The selector is blocked", "Remove filament that sticks out between a gate and the selector, then home the MMU.", '', "MMU_HOME"),
    rule(r"Selector is not homed", 'selector_unhomed', 'warn', "The selector does not know where it is", "Home the MMU.", '', "MMU_HOME"),
    rule(r"Filament not detected in encoder|Couldn't pick up filament|Could not reach the gate", 'mmu_pickup', 'act',
         "The MMU could not grab the filament",
         "Check that filament reaches the ERCF gate and its tip is not chewed. If it does, the servo grips too loosely.", 'servo'),
    rule(r"Gear moved ([\d.]+)mm.{0,40}encoder measured ([\d.]+)mm", 'mmu_slip', 'warn', "The filament slipped in the MMU",
         "The gear pushed {0} mm but only {1} mm arrived. Check for a spool that does not turn freely, then the servo grip.", 'servo',
         info=True),
    rule(r"Load sequence failed", 'mmu_load', 'act', "Loading the filament failed",
         "Check the spool and the tube, then load again. If it happens on every gate, measure the bowden length again.", 'bowden'),
    rule(r"Unload sequence failed", 'mmu_unload', 'act', "Unloading the filament failed",
         "The tip may be stuck in the extruder or cut badly. Heat the nozzle and unload again."),
    rule(r"Gate (\d+): filament not loaded, the feeder did not grip", 'lane_grip', 'act', "The feeder of gate {0} did not grip the filament",
         "Cut the tip straight and push it in until it stops. If the feeder does have it, the switch behind the feeder does not "
         "trigger.", 'lane_switches', info=True),
    rule(r"Gate (\d+): (?:filament not loaded|rewind stopped), (.+?)\.", 'lane_move', 'act', "Gate {0}: the lane did not finish",
         "The BoxTurtle reports that {1}. Check the tube for a kink and the switches of this lane.", 'lane_switches', info=True),
]


def explain(message, errors_only=False, info_only=False):
    """The first rule that fits, as a dict ready to become an issue, or None."""
    message = re.sub(r'<[^>]+>', '', message)
    for r in RULES:
        if info_only and not r.info:
            continue
        m = r.pattern.search(message)
        if not m:
            continue
        groups = [g for g in m.groups() if g is not None]
        fill = lambda s: re.sub(r'\{(\d)\}', lambda k: groups[int(k.group(1))] if int(k.group(1)) < len(groups) else '?', s)
        return {'code': r.code, 'level': r.level, 'title': fill(r.title), 'text': fill(r.text), 'wizard': r.wizard,
                'command': fill(r.command)}
    return None
