# One spool, one place. SpoolmanSync (the Bambu printers) and Happy Hare (this printer) both note in Spoolman where a spool is, each in
# its own field, and neither looks at the other's. This component keeps the two in step:
#   - a spool put in a lane with SPOOL_SET leaves its Bambu tray (the macro calls spool_sync_claim)
#   - a spool that SpoolmanSync puts in a Bambu tray leaves its lane here
#
# It also makes what Spoolman knows about a lane's filament reach the web page and OrcaSlicer (Happy Hare's own code stays
# untouched, two of its methods are wrapped here):
#   - a filament with several colours gets its first one (Happy Hare reads only the single colour)
#   - a lane names the OrcaSlicer preset of its filament, so OrcaSlicer picks that brand and not a generic one
#   - a filament edited in Spoolman is taken over into its lane
# Installed to ~/moonraker/moonraker/components/ by tools/install-extras.sh. Section [spool_sync] in moonraker.conf.
from __future__ import annotations
import asyncio
import json
import logging
import os
import re

TRAY = "active_tray"        # SpoolmanSync's field: JSON text, the tray's id, empty or absent if the spool is in no tray
ORCA = "orca_filament_id"   # field of a Spoolman filament: the OrcaSlicer preset to use, when the guess below is not the one
PRESETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orca_filament_ids.json")


def text_of(item, field):
    """A Spoolman extra field, which holds JSON text."""
    raw = (item.get("extra") or {}).get(field)
    try:
        value = json.loads(raw) if raw else ""
    except ValueError:
        value = raw
    return value if isinstance(value, str) else ""


def tray_of(spool):
    return text_of(spool, TRAY)


def words(text):
    return set(re.findall(r"[a-z0-9]+", (text or "").lower().replace("+", " plus ")))


def orca_id(filament, presets):
    """The preset for a Spoolman filament: the one set by hand, else the maker's product named in it, else the generic one.
    presets is {filament_id: [vendor, material, product]}. Empty if there is none, then OrcaSlicer goes by material."""
    if text_of(filament, ORCA):
        return text_of(filament, ORCA)
    material = (filament.get("material") or "").upper().strip()
    family = {"PLA+": "PLA", "ABS+": "ABS", "PETG+": "PETG", "FLEXIBLE (TPU)": "TPU"}.get(material, material)
    maker = words((filament.get("vendor") or {}).get("name"))
    named = words(filament.get("name")) | words(material)
    found, generic = [], {}
    for fid, (vendor, kind, product) in presets.items():
        if kind.upper() != family:
            continue
        if vendor == "Generic":
            generic[product] = fid
        elif maker and words(vendor) == maker:
            need = words(product) - maker
            if need <= named:
                found.append((len(need), fid))
    if found:
        return max(found)[1]
    for finish in ("Silk", "Matte"):
        if finish.lower() in named and f"Generic {family} {finish}" in generic:
            return generic[f"Generic {family} {finish}"]
    return generic.get(f"Generic {family}", "")


class LaneDatabase:
    """Moonraker's database as Happy Hare sees it: each lane it writes gets its preset."""
    def __init__(self, database, owner):
        self.database, self.owner = database, owner

    def __getattr__(self, name):
        return getattr(self.database, name)

    async def insert_batch(self, namespace, records):
        if namespace == "lane_data":
            cache = self.owner.mmu_server.spool_location
            for lane in records.values():
                attr = cache.get(lane.get("spool_id"), ("", -1, {}))[2]
                if attr.get("orca_id"):
                    # OrcaSlicer takes a string for a preset. Happy Hare writes Spoolman's number here, which it ignores
                    lane["filament_id"] = attr["orca_id"]
        return await self.database.insert_batch(namespace, records)


class SpoolSync:
    def __init__(self, config):
        self.server = config.get_server()
        # The network here loses about one DNS answer in ten. The system asks again after 5 s, which is when Moonraker gives up on
        # a connection, so one Spoolman call in seven failed. Ask again after 1 s. Read at the first lookup, so set it at load.
        os.environ.setdefault("RES_OPTIONS", "timeout:1 attempts:4")
        self.interval = config.getfloat("interval", 60., minval=10.)
        self.lock = asyncio.Lock()      # a claim and a check must not see each other half done
        self.pause = 1.
        self.spoolman = None
        self.mmu_server = None          # Happy Hare's component, once its methods are wrapped
        self.presets = {}
        self.seen = None                # what the lanes' spools looked like at the last check
        self.timer = self.server.get_event_loop().register_timer(self.tick)
        self.server.register_remote_method("spool_sync_claim", self.claim)

    async def component_init(self):
        self.spoolman = self.server.lookup_component("spoolman", None)
        if self.spoolman is None:
            logging.info("spool_sync: no [spoolman] section, nothing to do")
            return
        self.hook_happy_hare()
        self.timer.start(delay=self.interval)

    def hook_happy_hare(self):
        mmu_server = self.server.lookup_component("mmu_server", None)
        if not all(hasattr(mmu_server, a) for a in ("_get_filament_attr", "database", "spool_location")):
            if mmu_server is not None:
                logging.warning("spool_sync: this Happy Hare is not as expected, lanes are left as it writes them")
            return
        try:
            with open(PRESETS, encoding="utf8") as f:
                self.presets = json.load(f)
        except (OSError, ValueError):
            logging.exception("spool_sync: cannot read OrcaSlicer's preset ids")
        read = mmu_server._get_filament_attr

        def attributes(spool):
            attr = read(spool)
            filament = spool.get("filament") or {}
            if not attr.get("color"):
                attr["color"] = (filament.get("multi_color_hexes") or "").split(",")[0].strip().strip("#").lower()
            attr["orca_id"] = orca_id(filament, self.presets)
            return attr
        mmu_server._get_filament_attr = attributes
        mmu_server.database = LaneDatabase(mmu_server.database, self)
        self.mmu_server = mmu_server

    async def close(self):
        self.timer.stop()

    async def request(self, method, path, body=None):
        response = await self.server.lookup_component("http_client").request(
            method, f"{self.spoolman.spoolman_url}/v1/{path}", body=body, attempts=3)
        response.raise_for_status()
        return response.json()

    async def claim(self, spool_id):
        """This spool is now in this printer: take it out of its Bambu tray."""
        if self.spoolman is None or not spool_id or spool_id < 0:
            return
        async with self.lock:
            try:
                tray = tray_of(await self.request("GET", f"spool/{int(spool_id)}"))
                if tray:
                    # null removes the field (Spoolman 0.26 and later), other fields stay as they are
                    await self.request("PATCH", f"spool/{int(spool_id)}", {"extra": {TRAY: None}})
                    logging.info("spool_sync: spool %s left Bambu tray %s", spool_id, tray)
            except Exception:
                logging.exception("spool_sync: cannot take spool %s out of its Bambu tray", spool_id)

    async def tick(self, eventtime):
        try:
            async with self.lock:
                if self.seen is None and self.mmu_server is not None and self.spoolman.connected():
                    await self.add_field()
                await self.check()
        except Exception as e:
            logging.info("spool_sync: check skipped: %s", e)       # Klipper or Spoolman is not there now
        return self.server.get_event_loop().get_loop_time() + self.interval

    async def keep_location(self, spool):
        """Happy Hare blanks the location when a lane is freed, some time after the command. Put the tray's name back."""
        location, path = spool.get("location"), f"spool/{spool['id']}"
        if not location or "@ MMU Gate:" in location:
            return
        for _ in range(10):
            await asyncio.sleep(self.pause)
            if not (await self.request("GET", path)).get("location"):
                await self.request("PATCH", path, {"location": location})
                return

    async def check(self):
        """Free the lanes whose spool is in a Bambu tray by now, and take over what was edited in Spoolman."""
        if not self.spoolman.connected():
            return
        apis = self.server.lookup_component("klippy_apis")
        status = await apis.query_objects({"mmu": ["gate_spool_id"], "print_stats": ["state"]})
        if status.get("print_stats", {}).get("state") in ("printing", "paused"):
            return
        lanes = {sid: gate for gate, sid in enumerate(status.get("mmu", {}).get("gate_spool_id") or []) if sid > 0}
        if not lanes:
            return
        spools = await self.request("GET", "spool")
        for spool in spools:
            gate = lanes.get(spool["id"])
            if gate is None or not tray_of(spool):
                continue
            del lanes[spool["id"]]
            logging.info("spool_sync: spool %s is in Bambu tray %s, freeing gate %s", spool["id"], tray_of(spool), gate)
            await apis.run_gcode(f"SPOOL_SET GATE={gate} SPOOLID=0")
            await self.keep_location(spool)
            await apis.run_gcode(f"M118 Spool {spool['id']} is in a Bambu tray now, so gate {gate} has no spool any more")
        await self.follow_edits(apis, [s for s in spools if s["id"] in lanes])

    async def follow_edits(self, apis, spools):
        """Happy Hare reads a spool when it is assigned. Read the lanes again when one has changed since, and once at the start."""
        if self.mmu_server is None or not spools:
            return
        seen = {s["id"]: self.mmu_server._get_filament_attr(s) for s in spools}
        if self.seen is None or any(sid in self.seen and self.seen[sid] != attr for sid, attr in seen.items()):
            logging.info("spool_sync: reading the lanes' spools again")
            await apis.run_gcode("MMU_SPOOLMAN REFRESH=1 QUIET=1")
        self.seen = seen

    async def add_field(self):
        """Offer the field for a preset chosen by hand on Spoolman's filament page."""
        if any(f.get("key") == ORCA for f in await self.request("GET", "field/filament")):
            return
        await self.request("POST", f"field/filament/{ORCA}", {"name": "OrcaSlicer filament id", "field_type": "text"})


def load_component(config):
    return SpoolSync(config)
