"""Lists the power nets of a KiCad board with their copper, or the pads of given nets - the material for a cases file.

    python net_pads.py BOARD.kicad_pcb                 # every net: pads, tracks (mm, widest), zones, vias
    python net_pads.py BOARD.kicad_pcb /GND +5V        # pads of these nets: REF.PAD, value, footprint, position (mm)

Run it with KiCad's Python (it imports pcbnew).
"""
import sys
import warnings
from collections import defaultdict

warnings.filterwarnings("ignore")
import pcbnew  # noqa: E402

if len(sys.argv) < 2:
    sys.exit(__doc__)
board = pcbnew.LoadBoard(sys.argv[1])
mm = pcbnew.ToMM
pads = defaultdict(list)
for fp in board.GetFootprints():
    for p in fp.Pads():
        if p.GetNetname():
            pads[p.GetNetname()].append((fp, p))
tracks = defaultdict(lambda: [0.0, 0.0, 0])  # length, widest, vias
for t in board.GetTracks():
    s = tracks[t.GetNetname()]
    if t.GetClass() == "PCB_VIA":
        s[2] += 1
    else:
        s[0] += mm(t.GetLength())
        s[1] = max(s[1], mm(t.GetWidth()))
zones = defaultdict(list)
for z in board.Zones():
    if z.GetNetname():
        zones[z.GetNetname()] += [board.GetLayerName(L) for L in z.GetLayerSet().Seq()]

want = sys.argv[2:]
if not want:
    print(f"{'net':24} {'pads':>5} {'track mm':>9} {'widest':>7} {'vias':>5}  zones")
    for n in sorted(pads, key=lambda n: (-(len(zones[n]) > 0), -tracks[n][1], n)):
        L, w, v = tracks[n]
        print(f"{n:24} {len(pads[n]):5} {L:9.1f} {w:7.2f} {v:5}  {' '.join(zones[n])}")
    sys.exit()
names = {str(k) for k in board.GetNetsByName().keys()}
for n in want:
    net = next((c for c in (n, "/" + n.lstrip("/"), n.lstrip("/")) if c in names), None)
    if net is None:
        print(f"{n}: not on the board")
        continue
    print(f"{net}: {len(pads[net])} pads")
    for fp, p in sorted(pads[net], key=lambda q: (q[0].GetReference(), q[1].GetNumber())):
        pos = p.GetPosition()
        kind = "THT" if p.GetDrillSizeX() > 0 else "SMD"
        print(f"  {fp.GetReference()}.{p.GetNumber():4} {fp.GetValue()[:22]:22} {str(fp.GetFPID().GetLibItemName())[:34]:34} "
              f"{kind} ({mm(pos.x):.2f}, {mm(pos.y):.2f})")
