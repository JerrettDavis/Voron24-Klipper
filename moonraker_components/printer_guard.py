# Recovery for Klipper. Installed to ~/moonraker/moonraker/components/ by tools/install-extras.sh.
#
# Two faults are repaired with a Firmware Restart, which heats and moves nothing:
#   * Klipper never got going ("error", a board or the CAN bus not ready): max_restarts quick tries, then it keeps trying,
#     retry_every seconds apart and doubling up to retry_max, so it comes back by itself once power or a cable does.
#   * A board was lost while running ("shutdown", lost communication) and no print was under way: restarted,
#     at once up to lost_restarts_per_hour times, after that only every retry_max seconds.
# Nothing else is touched: an emergency stop, a heater fault and every other shutdown wait for a person, as does a print.
import asyncio
import logging
import re
import time

# what klippy/serialhdl.py and klippy/mcu.py say when a board cannot be reached while starting; a config or CRC error is not one
CONNECT = re.compile(r"mcu '([^']+)': (?:Unable to (?:connect|open)|Serial connection closed)"
                     r"|Failed automated reset of MCU '([^']+)'|Can not update MCU '([^']+)' config as it is shutdown|Unable to obtain '\w+' response|Timeout on connect", re.I)
LOST = re.compile(r"Lost communication with MCU '([^']+)'")
WARN_ID = "printer_guard_connect"


class PrinterGuard:
    def __init__(self, config):
        self.server = config.get_server()
        self.can = config.get("can_interface", "can0")
        self.limit = config.getint("max_restarts", 2, minval=0, maxval=5)
        self.wait = config.getfloat("wait", 30., above=0.)
        self.retry_every = config.getfloat("retry_every", 60., minval=0.)
        self.retry_max = config.getfloat("retry_max", 300., above=0.)
        self.lost_limit = config.getint("lost_restarts_per_hour", 3, minval=0, maxval=10)
        self.tries = 0
        self.slow = 0           # slow retries so far, for the back-off
        self.lost = []          # when a lost board was restarted
        self.task = None
        self.napping = False    # between slow retries, when a new event may replace the task
        self.server.register_event_handler("server:klippy_started", self._kick)
        self.server.register_event_handler("server:klippy_shutdown", self._kick)
        self.server.register_event_handler("server:klippy_ready", self._ready)

    def _ready(self):
        if self.tries:
            logging.info("printer_guard: Klipper is ready after %d restart(s)", self.tries)
        self.tries = self.slow = 0
        self.server.remove_warning(WARN_ID)

    def _kick(self, *args):
        # never block these events: Klipper's connection setup waits for them
        if self.task is not None and not self.task.done():
            if not self.napping:
                return
            self.task.cancel()
        self.napping = False
        self.task = asyncio.get_running_loop().create_task(self._recover())

    async def _printing(self):
        """Whether a print was under way. Klipper still answers this after a shutdown; no answer counts as unknown (None)."""
        status = await self.server.lookup_component("klippy_apis").query_objects({"print_stats": None}, default=None)
        state = (status or {}).get("print_stats", {}).get("state")
        # "error" is what a shutdown turns a running print into
        return None if state is None else state in ("printing", "paused", "error")

    def _state(self):
        return str(self.server.lookup_component("klippy_connection").state).lower()

    def _problem(self):
        """(kind, board) for a fault this repairs, else (None, None)."""
        name = self._state()
        if name in ("error", "shutdown"):
            message = self.server.lookup_component("klippy_connection").state.message
            m = (CONNECT if name == "error" else LOST).search(message)
            if m:
                return ("connect" if name == "error" else "lost"), next((g for g in m.groups() if g), "?")
        return None, None

    def _can_state(self):
        try:
            with open(f"/sys/class/net/{self.can}/operstate") as f:
                return f.read().strip()
        except OSError:
            return "missing"

    async def _restart(self, why, *args):
        logging.info("printer_guard: " + why + ", firmware restart", *args)
        await self.server.lookup_component("klippy_apis").do_restart("FIRMWARE_RESTART")

    async def _nap(self):
        """Waits longer each time, then for Klipper to finish whatever it is doing."""
        delay = min(self.retry_every * 2 ** min(self.slow, 16), self.retry_max)
        self.slow += 1
        self.napping = True
        await asyncio.sleep(delay)
        for _ in range(int(self.wait)):
            if self._state() not in ("startup", "disconnected"):
                break
            await asyncio.sleep(1.)
        self.napping = False

    async def _recover(self):
        try:
            await asyncio.sleep(5.)
            while True:
                kind, board = self._problem()
                if kind is None:
                    return
                if kind == "lost":
                    printing = await self._printing()
                    if printing is not False:
                        why = "during a print" if printing else "and it is not known whether a print was running"
                        self._warn(f"Board '{board}' was lost {why}, so Klipper was not restarted. Check its power and "
                                   "cable, then press Firmware Restart.")
                        return
                for _ in range(int(self.wait)):
                    if self._can_state() == "up":
                        break
                    await asyncio.sleep(1.)
                can = self._can_state()
                if self._problem()[0] != kind:
                    continue        # someone was faster, or it turned into the other fault
                if can == "up" and kind == "lost":
                    now = time.monotonic()
                    self.lost = [t for t in self.lost if now - t < 3600]
                    if len(self.lost) >= self.lost_limit:
                        if not self.lost_limit or not self.retry_every:
                            return self._warn(f"Board '{board}' dropped out. Check its 24 V supply, CAN plug and cable, "
                                              "then press Firmware Restart.")
                        self._warn(f"Board '{board}' keeps dropping out. Check its 24 V supply, CAN plug and cable. "
                                   "Klipper is still restarted, but less often.")
                        self.napping = True
                        await asyncio.sleep(self.retry_max)
                        self.napping = False
                        if self._problem()[0] != kind or await self._printing() is not False:
                            continue
                    self.lost.append(now)
                    return await self._restart("board '%s' was lost while idle", board)
                if can == "up" and self.tries < self.limit:
                    self.tries += 1
                    return await self._restart("board '%s' did not answer (try %d of %d)", board, self.tries, self.limit)
                self._explain(board, can)
                if not self.limit or not self.retry_every:
                    return
                await self._nap()
                if self._problem()[0] == "connect" and self._can_state() == "up":
                    self.tries += 1
                    return await self._restart("still trying to reach board '%s' (try %d)", board, self.tries)
        except Exception:
            logging.exception("printer_guard: recovery failed")

    def _warn(self, text):
        self.server.add_warning("Printer guard: " + text, warn_id=WARN_ID)

    def _explain(self, board, can):
        if can == "missing":
            text = f"The CAN adapter ({self.can}) is not there. Check its USB cable, then restart the Raspberry Pi."
        elif can != "up":
            text = f"The CAN bus ({self.can}) is down. Restart the Raspberry Pi. If it stays down, check the wiring and the terminators."
        else:
            text = (f"Klipper cannot reach board '{board}' after {self.tries} restarts. Check its 24 V supply and its data cable, "
                    "Klipper keeps trying and starts by itself once the board answers.")
        self._warn(text)


def load_component(config):
    return PrinterGuard(config)
