# One spool, one place. SpoolmanSync (the Bambu printers) and Happy Hare (this printer) both note in Spoolman where a spool is, each in
# its own field, and neither looks at the other's. This component keeps the two in step:
#   - a spool put in a lane with SPOOL_SET leaves its Bambu tray (the macro calls spool_sync_claim)
#   - a spool that SpoolmanSync puts in a Bambu tray leaves its lane here
# Installed to ~/moonraker/moonraker/components/ by tools/install-extras.sh. Section [spool_sync] in moonraker.conf.
from __future__ import annotations
import asyncio
import json
import logging
import os

TRAY = "active_tray"        # SpoolmanSync's field: JSON text, the tray's id, empty or absent if the spool is in no tray


def tray_of(spool):
    raw = (spool.get("extra") or {}).get(TRAY)
    try:
        value = json.loads(raw) if raw else ""
    except ValueError:
        value = raw
    return value if isinstance(value, str) else ""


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
        self.timer = self.server.get_event_loop().register_timer(self.tick)
        self.server.register_remote_method("spool_sync_claim", self.claim)

    async def component_init(self):
        self.spoolman = self.server.lookup_component("spoolman", None)
        if self.spoolman is None:
            logging.info("spool_sync: no [spoolman] section, nothing to do")
            return
        self.timer.start(delay=self.interval)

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
        """Free the lanes whose spool is in a Bambu tray by now."""
        if not self.spoolman.connected():
            return
        apis = self.server.lookup_component("klippy_apis")
        status = await apis.query_objects({"mmu": ["gate_spool_id"], "print_stats": ["state"]})
        if status.get("print_stats", {}).get("state") in ("printing", "paused"):
            return
        lanes = {sid: gate for gate, sid in enumerate(status.get("mmu", {}).get("gate_spool_id") or []) if sid > 0}
        if not lanes:
            return
        for spool in await self.request("GET", "spool"):
            gate = lanes.get(spool["id"])
            if gate is None or not tray_of(spool):
                continue
            logging.info("spool_sync: spool %s is in Bambu tray %s, freeing gate %s", spool["id"], tray_of(spool), gate)
            await apis.run_gcode(f"SPOOL_SET GATE={gate} SPOOLID=0")
            await self.keep_location(spool)
            await apis.run_gcode(f"M118 Spool {spool['id']} is in a Bambu tray now, so gate {gate} has no spool any more")


def load_component(config):
    return SpoolSync(config)
