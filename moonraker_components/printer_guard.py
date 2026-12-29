# Start-up recovery for Klipper. Installed to ~/moonraker/moonraker/components/ by tools/install-extras.sh.
#
# After power-on a CAN board or the CAN interface is sometimes not ready when Klipper starts. Klipper then stops with an error and
# waits for someone to press Firmware Restart. This does that, at most max_restarts times in a row, and then explains what to check.
#
# It acts only on Klipper's state "error" (it never got going) with a connection message. It never acts on "shutdown", which is the
# emergency stop, a heater fault or a board lost while running.
import asyncio
import logging
import re

CONNECT = re.compile(r"mcu '([^']+)': (?:Unable to (?:connect|open)|Serial connection closed)|Timeout on connect", re.I)
WARN_ID = "printer_guard_connect"


class PrinterGuard:
    def __init__(self, config):
        self.server = config.get_server()
        self.can = config.get("can_interface", "can0")
        self.limit = config.getint("max_restarts", 2, minval=0, maxval=5)
        self.wait = config.getfloat("wait", 30., above=0.)
        self.tries = 0
        self.task = None
        self.server.register_event_handler("server:klippy_started", self._started)
        self.server.register_event_handler("server:klippy_ready", self._ready)

    def _ready(self):
        if self.tries:
            logging.info("printer_guard: Klipper is ready after %d restart(s)", self.tries)
        self.tries = 0
        self.server.remove_warning(WARN_ID)

    def _started(self, state):
        # never block this event: Klipper's connection setup waits for it
        if self.task is None or self.task.done():
            self.task = asyncio.get_running_loop().create_task(self._recover())

    def _problem(self):
        """The board that cannot be reached, or None if this is not ours to handle."""
        state = self.server.lookup_component("klippy_connection").state
        if str(state).lower() != "error":
            return None
        m = CONNECT.search(state.message)
        return (m.group(1) or "?") if m else None

    def _can_state(self):
        try:
            with open(f"/sys/class/net/{self.can}/operstate") as f:
                return f.read().strip()
        except OSError:
            return "missing"

    async def _recover(self):
        try:
            await asyncio.sleep(5.)
            board = self._problem()
            if board is None:
                return
            for _ in range(int(self.wait)):
                if self._can_state() == "up":
                    break
                await asyncio.sleep(1.)
            can = self._can_state()
            if self._problem() is None:
                return      # someone was faster
            if can != "up" or self.tries >= self.limit:
                self._explain(board, can)
                return
            self.tries += 1
            logging.info("printer_guard: board '%s' did not answer, firmware restart %d of %d", board, self.tries, self.limit)
            await self.server.lookup_component("klippy_apis").do_restart("FIRMWARE_RESTART")
        except Exception:
            logging.exception("printer_guard: start-up recovery failed")

    def _explain(self, board, can):
        if can == "missing":
            text = f"The CAN adapter ({self.can}) is not there. Check its USB cable, then restart the Raspberry Pi."
        elif can != "up":
            text = f"The CAN bus ({self.can}) is down. Restart the Raspberry Pi. If it stays down, check the wiring and the terminators."
        else:
            text = (f"Klipper cannot reach board '{board}' after {self.tries} restarts. Check its 24 V supply and its data cable, "
                    "then press Firmware Restart.")
        self.server.add_warning("Printer guard: " + text, warn_id=WARN_ID)


def load_component(config):
    return PrinterGuard(config)
