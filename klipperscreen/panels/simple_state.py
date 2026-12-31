"""Presentation policy shared by the everyday touchscreen panels."""
import math
import re

ACTIVE = {"printing", "paused"}
TERMINAL = {"complete", "cancelled", "error"}


def number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def can_prepare(status):
    return (status.get("webhooks", {}).get("state") == "ready"
            and status.get("print_stats", {}).get("state") in {"standby", "complete", "cancelled"})


def phase(status):
    stats = status.get("print_stats", {})
    state = stats.get("state")
    if status.get("webhooks", {}).get("state") in {"shutdown", "error"}:
        return "Printer needs attention"
    if state == "paused":
        return "Paused"
    if state in TERMINAL:
        return {"complete": "Print complete", "cancelled": "Print cancelled", "error": "Print needs attention"}[state]
    if state != "printing":
        return "Ready to print" if can_prepare(status) else "Connecting to printer"
    message = status.get("display_status", {}).get("message") or ""
    if "soak" in message.lower():
        return "Heat soaking"
    if not ((stats.get("info") or {}).get("current_layer") or number(stats.get("filament_used")) or 0):
        return "Preparing print"
    return "Printing"


def pause_needs_recovery(status):
    mmu = status.get("mmu") or {}
    stats = status.get("print_stats") or {}
    return stats.get("state") == "paused" and bool(
        mmu.get("is_locked") is True or mmu.get("runout") is True
        or mmu.get("reason_for_pause") or stats.get("message"))


def mmu_locked(mmu):
    """Before MMU_UNLOCK. Happy Hare v4's is_locked stays true until the print resumes, so its print_state decides."""
    state = mmu.get("print_state")
    return state == "pause_locked" if state else mmu.get("is_locked") is not False


def can_resume_recovered(status):
    # "operation" and "runout" also stay set until the resume itself, so they cannot be waited for.
    mmu = status.get("mmu") or {}
    return (status.get("print_stats", {}).get("state") == "paused"
            and not mmu_locked(mmu) and mmu.get("action") == "Idle"
            and mmu.get("filament") == "Loaded")      # an unlock alone proves nothing is in the nozzle


def selected_filament(mmu):
    gate = mmu.get("gate")
    count = mmu.get("num_gates", 12)
    if (not isinstance(count, int) or not isinstance(gate, int) or isinstance(gate, bool)
            or not 0 <= gate < count):
        return {"gate": None, "name": "No lane selected", "details": "Choose a lane in Filament",
                "color": None, "nozzle": "Nozzle state unknown", "auto_load": False, "spool_id": None}

    def at(field, default=""):
        values = mmu.get(field) or []
        return values[gate] if gate < len(values) else default

    spool = at("gate_spool_id", -1)
    name = " ".join(str(part) for part in (at("gate_vendor"), at("gate_filament_name")) if part)
    color = str(at("gate_color")).lstrip("#")[:6]
    assigned = isinstance(spool, int) and not isinstance(spool, bool) and spool > 0
    details = [str(at("gate_material"))] if at("gate_material") else []
    details.append(f"Spool {spool}" if assigned else "No spool assigned")
    if at("gate_status", -1) == 0:
        details.append("Lane empty")
    nozzle = {"Loaded": "Nozzle loaded", "Unloaded": "Nozzle empty"}.get(
        mmu.get("filament"), "Nozzle state unknown")
    return {"gate": gate, "name": name or ("Assigned filament" if assigned else "No spool assigned"),
            "details": ", ".join(details), "color": color if re.fullmatch("[0-9a-fA-F]{6}", color) else None,
            "nozzle": nozzle, "spool_id": spool if assigned else None,
            "auto_load": assigned and at("gate_status", -1) in (1, 2)
            and mmu.get("filament") == "Unloaded"}


def completion_hint(status):
    bed = status.get("heater_bed") or {}
    if number(bed.get("temperature")) is None:
        return "Bed temperature unknown. Check before removing parts."
    if (number(bed.get("target")) or 0) > 0:
        return "Bed still heating. Turn heaters off before removing parts."
    return "Let the bed cool before removing parts."


def progress(status):
    if status.get("print_stats", {}).get("state") == "complete":
        return 1.0
    value = number(status.get("virtual_sdcard", {}).get("progress"))
    if value is None:
        value = number(status.get("display_status", {}).get("progress"))
    return None if value is None else min(1.0, max(0.0, value))


def remaining(status, metadata):
    stats = status.get("print_stats", {})
    if stats.get("state") == "complete":
        return "Finished"
    if stats.get("state") not in ACTIVE or phase(status) == "Preparing print" or phase(status) == "Heat soaking":
        return "Estimate available during printing"
    elapsed = number(stats.get("print_duration"))
    total = number(metadata.get("estimated_time"))
    fraction = progress(status)
    if elapsed is None:
        return "Time estimate unavailable"
    if total is not None and total > elapsed:
        seconds = total - elapsed
    elif fraction is not None and 0.05 <= fraction < 1 and elapsed > 0:
        seconds = elapsed * (1 - fraction) / fraction
    else:
        return "Estimating remaining time"
    minutes = max(1, math.ceil(seconds / 60))
    return f"About {minutes // 60}h {minutes % 60:02d}m left" if minutes >= 60 else f"About {minutes} min left"


def attention(status):
    stats = status.get("print_stats", {})
    if stats.get("state") == "error" or pause_needs_recovery(status):
        return (status.get("mmu", {}).get("reason_for_pause") or stats.get("message") or
                "Check the printer before continuing")
    issues = status.get("printer_guard", {}).get("issues") or []
    if issues:
        issue = issues[0]
        return str(issue.get("message") or issue.get("title") or issue) if isinstance(issue, dict) else str(issue)
    return status.get("webhooks", {}).get("state_message", "") if phase(status) == "Printer needs attention" else ""
