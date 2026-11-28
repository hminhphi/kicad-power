---
name: pcb-current-check
license: MIT
description: Checks whether the power copper of a KiCad board carries its current - DC current flow per net from the .kicad_pcb (zones, tracks, pads, vias on F.Cu/B.Cu), voltage drop, copper loss, current per mm of width and the hot spots, with a picture per net. Use when asked whether a trace, pour, connector pad or via field can take N amps, after moving power parts or reshaping a pour, before ordering a board that carries high current, or to compare two layouts. Not for signal integrity, AC/switching loss or thermal simulation.
---

# PCB current check (KiCad)

Two scripts in `scripts/` of this skill's folder, both run with **KiCad's Python** (they import `pcbnew`):

| script | what |
|---|---|
| `net_pads.py BOARD` | every net with pads, track length, widest track, vias, zones (power nets first) |
| `net_pads.py BOARD NET ...` | the pads of those nets as `REF.PAD`, value, footprint, THT/SMD, position |
| `current_check.py BOARD CASES.json` | solves each case, prints the table, writes `current_<case>.png` |

KiCad's Python: Windows `C:\Program Files\KiCad\<ver>\bin\python.exe`; macOS
`/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3`; Linux the system
`python3` that imports `pcbnew`. It needs **PyMuPDF and numpy** in that Python (`<python> -m pip install pymupdf numpy`
if `import pymupdf` fails). Two copper layers only (F.Cu, B.Cu).

## Steps

1. **Find the power nets and their pads**: `net_pads.py BOARD`, then `net_pads.py BOARD <net>` for each net to check.
   Pick the **reference pad** (where the current comes in: connector, fuse output, regulator output, sense
   resistor end) and the **load pads** (where it leaves: servo headers, fuse inputs, regulator inputs).
2. **Write the cases file** (JSON). Put it next to the board (e.g. `tools/current_cases.json`) so it is kept:

   ```json
   {"note": "printed above the table: say where the currents come from",
    "cases": [
     {"name": "RAIL_IN", "net": "/RAIL_IN", "ref": "J13.2", "terminals": {"F2.1": -15, "F3.1": -15}},
     {"name": "VSERVO_L", "net": "/VSERVO_L", "ref": "R2.2", "terminals": {"J20.2 J21.2 J22.2": -2.5}},
     {"name": "GND", "net": "/GND", "ref": "J10.1", "current": 30,
      "terminals": {"J20.3 J21.3 J22.3": 2.5, "J13.1": -30, "J12.1": 20}}]}
   ```

   * `terminals`: amps **into** the net at each pad; a load drawing current is **negative**. The reference pad takes
     the balance, so a supply net is "ref = source, loads negative" and a return net (GND) is "ref = where it goes
     back to the source, every load's return positive".
   * A key with several pads separated by spaces gives **each** of them that current.
   * A footprint with several pads of the same number (fuse holder clips, a MOSFET's drain tab) is taken as one
     terminal over all of them.
   * `current` only labels the I column. `net` may be written with or without the leading `/`.
   * Use the worst case the hardware allows: fuse rating, the supply's current limit, servos stalled at the same time.
     Say in `note` which it is.
3. **Run it.** Time on a 95 x 60 mm board at the default 0.1 mm grid: about 1 min for a small net, about 10 min for
   a ground net that covers the board (it prints the seconds per case). Run long ones in the background, or use
   `--res 0.2` for a first look: about 4-8 x faster, drop and loss within ~5 %, but the peak A/mm reads low (a
   ground net: 7.5 instead of 17.6 A/mm), so judge hot spots at 0.1 mm.

   ```
   <kicad python> <skill>/scripts/current_check.py BOARD.kicad_pcb CASES.json [--oz 2] [--json out.json] [name ...]
   ```

   Zones are refilled in memory first (`--no-refill` uses the fills stored in the file; they may be stale). Copper
   weight: `--oz`, else the board's stackup, else 1 oz - the first output line says which. **Check that line**: the
   default 1 oz doubles the drop and the loss of a 2 oz board. `name ...` runs only the cases whose name contains one
   of the words. PNGs go to `<board folder>/build/` unless `--out` says otherwise.
4. **Read the table and look at the pictures** (Read the PNGs: F.Cu left, B.Cu right, both seen from the top; grey =
   no current, blue/green = fine, yellow = watch, red = limit, magenta = beyond):

   | column | meaning | rough guide |
   |---|---|---|
   | drop mV | worst voltage between the reference pad and a terminal | compare with the load's tolerance (servo rail: tens of mV are nothing; a sense or feedback path: check) |
   | loss W | copper loss of the whole net | > 0.5 W in one small region warms it noticeably |
   | max A/mm | highest current per mm of width | `--watch 3.7` (a 4 mm trace at 15 A, 20 degC rise, IPC-2221 outer) / `--limit 7` (0.35 mm at 2.5 A) |
   | > watch / > limit mm² | copper area above those densities | a few mm² at a pad's edge or in a via ring is normal; a long neck is the problem |
   | worst spot | layer and position (KiCad page coordinates, mm) | open the board there |

   A spot above the limit matters when it is a **neck that the current cannot avoid** (a pour cut by a track, a thin
   bridge between two pours, one via carrying a whole rail); a small corner of a pad where the current crowds in does
   not. The picture says which.
5. **Report**: the table, the copper weight, the load case, and the PNG of every net with a red/magenta region. These are
   **computed, not measured**; say so. For a change of layout, run before and after on the same cases file and give
   both rows.

## What it models and what not

* DC only: sheet resistance of the copper (rho 1.72e-8 ohm m, thickness from oz), 0.1 mm grid, both layers. Via barrels
  25 um plating; a plated hole with a lead counts as soldered (a low extra resistance). Copper islands not reached from
  the reference pad are dropped.
* Not modelled: temperature (the density thresholds stand in for it), the resistance of wires, connectors and solder
  joints, inner layers, skin effect, AC ripple currents.
* `terminal X: not connected to REF` means the net's copper is broken between them (an unfilled or cut zone, a missing
  track): fix the board or check `--no-refill`.

## Mistakes to avoid

* Do not give every load the full rail current: the reference takes the balance, so loads that add up to more than the
  source can deliver invent current.
* A return net has its own case; the supply net's drop does not include GND's.
* Zone fills: the tool refills them; if the board was edited outside KiCad and a zone is not refilled in the file, the
  stored fill is stale - keep the default refill.
* Close the board in KiCad before editing it with other tools; this tool only reads it.
