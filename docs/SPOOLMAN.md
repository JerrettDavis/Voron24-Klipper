# Spoolman

Spoolman keeps the list of your spools: colour, material, temperature, grams left. The printer knows which spool is in which lane, counts
what it uses against that spool, and writes the lane back to Spoolman.

## Everyday use

**KlipperScreen > BoxTurtle > Filament** (also on the print page): tap a lane, tap a spool. **No spool** clears the lane.

- **Load lane**, **Unload lane** and **Filament** are laid out like the boxes: top box on top, lane 1 on the left. Top 2 (gate 9) is grey
  because it has no feeder.
- Choosing a spool gives the lane its colour, material and nozzle temperature. If the spool was in another lane, it leaves that one.
- **Unloading a lane, or running it empty, also clears its spool.** Choose the spool again after putting one in.
- Changed the filament in Spoolman (temperature, colour)? Choose the spool again, or run `MMU_SPOOLMAN REFRESH=1`.
- Add, edit and archive spools on Spoolman's own web page. Clear the lane before you archive or delete its spool: while a lane names a spool
  that is gone, Happy Hare cannot update any lane. The page then says "spool N is no longer in Spoolman".
- No quotation marks or apostrophes in filament and vendor names. The MMU cannot read them, so the page refuses such a spool.

Console: `SPOOL_SET GATE=0 SPOOLID=12`, or `SPOOLID=0` for none. `MMU_SPOOLMAN` lists what Spoolman has for this printer.

## Setup

| Where | What |
|---|---|
| `moonraker.conf`, `[spoolman] server:` | `https://spoolman-ha.jerrettdavis.com:8444`, the endpoint without login that Home Assistant uses |
| Docker host, Spoolman's label `spoolman-ha-allow.ipwhitelist.sourcerange` | Addresses that endpoint answers to. Must contain `10.0.0.23/32`, this printer (repo `spoolman-homelab`). Reserve that address for the printer in the router |
| `moonraker.conf`, `[spool_sync]` | Keeps lanes and Bambu trays apart, see below |
| `mmu/base/mmu.cfg`, `spoolman_support: push` | The printer decides which spool is in which lane and tells Spoolman. `off` without `[spoolman]` |
| `moonraker.conf`, `[mmu_server] update_spoolman_location` | `True` also writes the lane into the spool's Location, and empties that when it leaves |
| `spoolman.cfg` | The macro `SPOOL_SET`, used by the page |
| `klipperscreen/panels/bt_*.py` | The pages, installed by `tools/install-extras.sh` |

On first contact Happy Hare adds three fields to the spools in Spoolman: Printer Name, MMU Gate and RFID. At every start it sends its own lane
map, which wins over changes made to those fields in Spoolman.

## Together with SpoolmanSync (the Bambu printers)

SpoolmanSync looks after the Bambu trays and knows nothing about this printer; Happy Hare looks after the lanes. `moonraker_components/spool_sync.py`
makes sure a spool is in one place only:

- Choose a spool for a lane here, and it leaves its Bambu tray in SpoolmanSync. The list shows such spools as "in a Bambu tray".
- Assign a spool to a Bambu tray, and its lane here is freed within a minute, or at the next start if the printer was off. Not during a print.
- Use `SPOOL_SET` or the Filament page for that. A Bambu spool put in a lane through Mainsail's own dialog is freed again a minute later.

Why a macro and not `MMU_GATE_MAP` directly: on its own that keeps the old colour in the lane a spool leaves, forgets the temperature when the
same spool is chosen again, and loses spools added after Moonraker started.

Tests: `python3 tools/test_spoolman.py`.
