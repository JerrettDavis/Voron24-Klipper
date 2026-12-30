# Spoolman

Spoolman keeps the list of your spools: colour, material, temperature, grams left. The printer knows which spool is in which lane, counts
what it uses against that spool, and writes the lane back to Spoolman.

## Everyday use

**KlipperScreen > BoxTurtle > Filament** (also on the print page): tap a lane, tap a spool. **No spool** clears the lane.

- **Load lane**, **Unload lane** and **Filament** are laid out like the boxes: top box on top, lane 1 on the left. Top 2 (gate 9) is grey
  because it has no feeder.
- Choosing a spool gives the lane its colour, material and nozzle temperature. If the spool was in another lane, it leaves that one.
- **Unloading a lane, or running it empty, also clears its spool.** Choose the spool again after putting one in.
- Changed the filament in Spoolman (temperature, colour)? The lane follows within a minute (not during a print).
- Add, edit and archive spools on Spoolman's own web page. Clear the lane before you archive or delete its spool: while a lane names a spool
  that is gone, Happy Hare cannot update any lane. The page then says "spool N is no longer in Spoolman".
- No quotation marks or apostrophes in filament and vendor names. The MMU cannot read them, so the page refuses such a spool.

Console: `SPOOL_SET GATE=0 SPOOLID=12`, or `SPOOLID=0` for none. `MMU_SPOOLMAN` lists what Spoolman has for this printer.

## On the web page (Mainsail)

The MMU panel shows each lane's spool, maker, name, colour and temperature, and the tool buttons take the colour of the lane they are
mapped to (`t_macro_color: gatemap`). A spool with several colours shows its first one.

## In OrcaSlicer

Needs OrcaSlicer **2.5.0 or newer**; older versions only look at material and colour and pick generic presets.

1. In the printer's connection settings choose the Moonraker printer agent, address `voron24.jerrettdavis.com`.
2. Press the filament **Sync** button next to the filament list. Lane 0 of the printer becomes filament 1, and so on.

Each lane names the preset to use. `spool_sync` picks it from the filament's maker and name ("Polymaker" + "PolyLite ABS Red" gives
*PolyLite ABS*), and otherwise the generic preset of the material (Matte and Silk PLA have their own).

To use another preset, for example your own tuned one: open the filament (not the spool) in Spoolman and put the preset's id in
**OrcaSlicer filament id**. The id is the `filament_id` in the preset's file. A preset copied from another one has the same id as the
one it came from, so to be picked, your preset must be one created as a new filament in OrcaSlicer (its id starts with `P`).

After an OrcaSlicer update that adds brands, run
`python3 tools/make_orca_filament_ids.py <OrcaSlicer source>/resources/profiles/OrcaFilamentLibrary` (the installed program packs
its presets, so this needs a source checkout of the same version), commit, and run `tools/install-extras.sh` on the printer.

## Setup

| Where | What |
|---|---|
| `moonraker.conf`, `[spoolman] server:` | `https://spoolman-ha.jerrettdavis.com:8444`, the endpoint without login that Home Assistant uses |
| Docker host, Spoolman's label `spoolman-ha-allow.ipwhitelist.sourcerange` | Addresses that endpoint answers to. Must contain `10.0.0.23/32`, this printer (repo `spoolman-homelab`). Reserve that address for the printer in the router |
| `moonraker.conf`, `[spool_sync]` | Keeps lanes and Bambu trays apart (see below), names each lane's OrcaSlicer preset, follows edits |
| `mmu/base/mmu.cfg`, `spoolman_support: push` | The printer decides which spool is in which lane and tells Spoolman. `off` without `[spoolman]` |
| `moonraker.conf`, `[mmu_server] update_spoolman_location` | `True` also writes the lane into the spool's Location, and empties that when it leaves |
| `spoolman.cfg` | The macro `SPOOL_SET`, used by the page |
| `klipperscreen/panels/bt_*.py` | The pages, installed by `tools/install-extras.sh` |

On first contact Happy Hare adds three fields to the spools in Spoolman: Printer Name, MMU Gate and RFID. At every start it sends its own lane
map, which wins over changes made to those fields in Spoolman. `spool_sync` adds one field to the filaments: OrcaSlicer filament id.

`spool_sync` wraps two methods of Happy Hare's Moonraker component instead of changing its files. After a Happy Hare update, check that
`tools/validate.sh` still says "lanes name their OrcaSlicer preset".

## Together with SpoolmanSync (the Bambu printers)

SpoolmanSync looks after the Bambu trays and knows nothing about this printer; Happy Hare looks after the lanes. `moonraker_components/spool_sync.py`
makes sure a spool is in one place only:

- Choose a spool for a lane here, and it leaves its Bambu tray in SpoolmanSync. The list shows such spools as "in a Bambu tray".
- Assign a spool to a Bambu tray, and its lane here is freed within a minute, or at the next start if the printer was off. Not during a print.
- Use `SPOOL_SET` or the Filament page for that. A Bambu spool put in a lane through Mainsail's own dialog is freed again a minute later.

Why a macro and not `MMU_GATE_MAP` directly: on its own that keeps the old colour in the lane a spool leaves, forgets the temperature when the
same spool is chosen again, and loses spools added after Moonraker started.

Tests: `python3 tools/test_spoolman.py`.
