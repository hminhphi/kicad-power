"""DC current check of the power copper of a KiCad board (2 copper layers).

Each case names a net, a reference pad and the current entering the net at other pads. The tool rasterises that net's
copper (filled zones, tracks, pads on F.Cu and B.Cu; vias and plated holes join the layers), solves the DC current
flow (sheet resistance of the copper, conjugate gradients), and reports per case:

  drop mV   largest voltage between the reference pad and a terminal
  loss W    copper loss of the net
  max A/mm  highest current per mm of copper width (current density x copper thickness, as trace tables read it)
  area      copper above the "watch" and "limit" densities, and the worst spot (board coordinates, mm)

and writes current_<case>.png (F.Cu left, B.Cu right, as seen from the top; grey no current, blue/green fine,
yellow at "watch", red at "limit", magenta beyond).

    python current_check.py BOARD.kicad_pcb CASES.json [--oz 2] [--res 0.1] [--out DIR] [--json FILE]
                            [--no-refill] [--watch 3.7] [--limit 7] [case name filter ...]

Run it with KiCad's Python (it imports pcbnew) with PyMuPDF and numpy installed. Copper weight: --oz, else the
board's stackup copper thickness, else 1 oz (said so in the output). Thresholds default to IPC-2221 outer-layer
widths for a 20 degC rise read as current per mm of width: 3.7 A/mm (a 4 mm trace at 15 A) "watch", 7 A/mm (0.35 mm
at 2.5 A) "limit" - a short neck inside a large pour can run above them. Computed, not measured.

CASES.json:
  {"note": "free text, printed",
   "cases": [{"name": "RAIL_IN", "net": "/RAIL_IN", "ref": "J13.2",
              "terminals": {"F2.1": -15, "F3.1": -15}, "current": 30}]}
  terminals: amps INTO the net at each pad ("REF.PAD"); negative = drawn out by a load. The reference pad (the
  source, 0 V) takes the balance. "current" is only the label of the I column (default: the larger of the inflow and
  the outflow over the terminals). A key may list pads separated by spaces ("J20.2 J21.2 J22.2": -2.5 = each).
"""
import argparse
import json
import math
import os
import sys
import time
import warnings

warnings.filterwarnings("ignore")
try:
    import pymupdf as fitz  # noqa: E402
except ImportError:  # older PyMuPDF
    import fitz  # noqa: E402
import numpy as np  # noqa: E402
import pcbnew  # noqa: E402

RHO = 1.72e-8  # copper, ohm m
PLATING = 25e-6  # via barrel wall, m
SOLDER_G = 50.0  # extra siemens for a plated hole with a part lead soldered in

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("board")
ap.add_argument("cases")
ap.add_argument("filter", nargs="*", help="run only cases whose name contains one of these")
ap.add_argument("--oz", type=float, help="copper weight in oz (default: board stackup, else 1)")
ap.add_argument("--res", type=float, default=0.1, help="grid, mm (default 0.1)")
ap.add_argument("--out", help="folder for the PNGs (default: <board folder>/build)")
ap.add_argument("--json", help="also write the results to this JSON file")
ap.add_argument("--no-refill", action="store_true", help="use the zone fills stored in the file")
ap.add_argument("--no-png", action="store_true")
ap.add_argument("--watch", type=float, default=3.7, help="A/mm")
ap.add_argument("--limit", type=float, default=7.0, help="A/mm")
A = ap.parse_args()

T0 = time.time()
board = pcbnew.LoadBoard(A.board)
LAYERS = [pcbnew.F_Cu, pcbnew.B_Cu]
ERR = pcbnew.FromMM(0.005)
if not A.no_refill:
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())  # in memory; the file is not written

# copper thickness: --oz, else the stackup, else 1 oz
oz_src = "--oz"
OZ = A.oz
if OZ is None:
    try:
        for it in board.GetDesignSettings().GetStackupDescriptor().GetList():
            if it.GetType() == pcbnew.BS_ITEM_TYPE_COPPER:
                OZ, oz_src = pcbnew.ToMM(it.GetThickness()) / 0.035, "board stackup"
                break
    except Exception:
        pass
if OZ is None:
    text = open(A.board, encoding="utf-8").read()
    i = text.find('(type "copper") (thickness ')
    if i > 0:
        OZ, oz_src = float(text[i + 27: text.index(")", i + 27)]) / 0.035, "board stackup"
if OZ is None:
    OZ, oz_src = 1.0, "default - no stackup in the board, pass --oz"
T_CU = 35e-6 * OZ
G_SHEET = T_CU / RHO  # siemens per square
T_BOARD = pcbnew.ToMM(board.GetDesignSettings().GetBoardThickness()) * 1e-3

bb = board.GetBoardEdgesBoundingBox()
RES = A.res
OX, OY = pcbnew.ToMM(bb.GetX()) - RES, pcbnew.ToMM(bb.GetY()) - RES
W, H = pcbnew.ToMM(bb.GetWidth()) + 2 * RES, pcbnew.ToMM(bb.GetHeight()) + 2 * RES
NX, NY = int(math.ceil(W / RES)), int(math.ceil(H / RES))
MM = 72 / 25.4
SCALE = (1 / RES) / MM
fitz.TOOLS.set_aa_level(0)


def net_name(n):
    names = {str(k) for k in board.GetNetsByName().keys()}
    for c in (n, "/" + n.lstrip("/"), n.lstrip("/")):
        if c in names:
            return c
    sys.exit(f"net {n!r} is not on the board")


def raster(polysets):
    doc = fitz.open()
    page = doc.new_page(width=W * MM, height=H * MM)
    sh = page.new_shape()
    for ps in polysets:
        for i in range(ps.OutlineCount()):
            for k, chain in enumerate([ps.Outline(i)] + [ps.Hole(i, h) for h in range(ps.HoleCount(i))]):
                pts = [((chain.CPoint(j).x / 1e6 - OX) * MM, (chain.CPoint(j).y / 1e6 - OY) * MM) for j in range(chain.PointCount())]
                if len(pts) < 3:
                    continue
                sh.draw_polyline(pts + [pts[0]])
                c = (0, 0, 0) if k == 0 else (1, 1, 1)
                sh.finish(fill=c, color=c, width=0.01, closePath=True)
    sh.commit()
    pix = page.get_pixmap(matrix=fitz.Matrix(SCALE, SCALE), colorspace=fitz.csGRAY, alpha=False)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    out = np.zeros((NY, NX), bool)
    h, w = min(NY, a.shape[0]), min(NX, a.shape[1])
    out[:h, :w] = a[:h, :w] < 128
    return out


def poly(item, L):
    s = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(s, L, 0, ERR, pcbnew.ERROR_INSIDE)
    return s


def net_copper(net):
    masks = []
    for L in LAYERS:
        ps = [z.GetFilledPolysList(L) for z in board.Zones()
              if z.GetNetname() == net and z.IsOnLayer(L) and z.HasFilledPolysForLayer(L)]
        ps += [poly(t, L) for t in board.GetTracks() if t.GetNetname() == net and t.IsOnLayer(L)]
        ps += [poly(p, L) for fp in board.GetFootprints() for p in fp.Pads() if p.GetNetname() == net and p.IsOnLayer(L)]
        masks.append(raster(ps))
    barrel = lambda d_mm: math.pi * d_mm * 1e-3 * PLATING / (RHO * T_BOARD)  # noqa: E731
    links = [(t.GetPosition().x / 1e6, t.GetPosition().y / 1e6, barrel(t.GetDrillValue() / 1e6))
             for t in board.GetTracks() if t.GetNetname() == net and t.GetClass() == "PCB_VIA"]
    links += [(p.GetPosition().x / 1e6, p.GetPosition().y / 1e6, barrel(p.GetDrillSizeX() / 1e6) + SOLDER_G)
              for fp in board.GetFootprints() for p in fp.Pads() if p.GetNetname() == net and p.GetDrillSizeX() > 0]
    return np.array(masks), links


def pad_cells(spec, mask, net):
    ref, num = spec.rsplit(".", 1)
    fp = board.FindFootprintByReference(ref)
    if fp is None:
        sys.exit(f"terminal {spec}: no footprint {ref}")
    sel = np.zeros_like(mask)
    found = False
    for p in fp.Pads():
        if p.GetNumber() != num:
            continue
        found = True
        if p.GetNetname() != net:
            sys.exit(f"terminal {spec}: pad is on {p.GetNetname()!r}, not {net!r}")
        for li, L in enumerate(LAYERS):
            if p.IsOnLayer(L):
                sel[li] |= raster([poly(p, L)]) & mask[li]
    if not found:
        sys.exit(f"terminal {spec}: {ref} has no pad {num}")
    if not sel.any():
        sys.exit(f"terminal {spec}: no copper cells")
    return sel


def cell(x, y):
    return int(round((y - OY) / RES - 0.5)), int(round((x - OX) / RES - 0.5))


def solve(net, ref, terminals):
    mask, links = net_copper(net)
    gnd = pad_cells(ref, mask, net)
    # keep only copper connected to the reference pad (islands make the system singular)
    reach = gnd.copy()
    li_cells = [(cell(x, y), g) for x, y, g in links]
    while True:
        old = reach.sum()
        for _ in range(40):
            r = reach.copy()
            r[:, 1:, :] |= reach[:, :-1, :]
            r[:, :-1, :] |= reach[:, 1:, :]
            r[:, :, 1:] |= reach[:, :, :-1]
            r[:, :, :-1] |= reach[:, :, 1:]
            reach = r & mask
        for (i, j), _g in li_cells:
            if 0 <= i < NY and 0 <= j < NX and mask[0, i, j] and mask[1, i, j] and (reach[0, i, j] or reach[1, i, j]):
                reach[0, i, j] = reach[1, i, j] = True
        if reach.sum() == old:
            break
    m = reach
    b = np.zeros(m.shape)
    cells = {}
    for spec, amps in terminals.items():
        c = pad_cells(spec, mask, net) & m
        if not c.any():
            sys.exit(f"terminal {spec}: not connected to {ref} on {net}")
        cells[spec] = c
        b[c] += amps / c.sum()
    free = m & ~gnd
    gx = G_SHEET * (m[:, :, 1:] & m[:, :, :-1])
    gy = G_SHEET * (m[:, 1:, :] & m[:, :-1, :])
    vl = [(i, j, g) for (i, j), g in li_cells if 0 <= i < NY and 0 <= j < NX and m[0, i, j] and m[1, i, j]]
    vi = np.array([v[0] for v in vl], int)
    vj = np.array([v[1] for v in vl], int)
    vg = np.array([v[2] for v in vl])

    def Aop(v):
        v = v * free
        out = np.zeros_like(v)
        d = gx * (v[:, :, 1:] - v[:, :, :-1])
        out[:, :, 1:] += d
        out[:, :, :-1] -= d
        d = gy * (v[:, 1:, :] - v[:, :-1, :])
        out[:, 1:, :] += d
        out[:, :-1, :] -= d
        if len(vg):
            d = vg * (v[0, vi, vj] - v[1, vi, vj])
            np.add.at(out[0], (vi, vj), d)
            np.add.at(out[1], (vi, vj), -d)
        return out * free

    diag = np.zeros(m.shape)
    diag[:, :, 1:] += gx
    diag[:, :, :-1] += gx
    diag[:, 1:, :] += gy
    diag[:, :-1, :] += gy
    if len(vg):
        np.add.at(diag[0], (vi, vj), vg)
        np.add.at(diag[1], (vi, vj), vg)
    inv = np.where(free & (diag > 0), 1 / np.where(diag > 0, diag, 1), 0)
    rhs = b * free
    x = np.zeros_like(rhs)
    r = rhs - Aop(x)
    z = inv * r
    p = z.copy()
    rz = (r * z).sum()
    nb = math.sqrt((rhs * rhs).sum()) or 1.0
    for it in range(20000):
        Ap = Aop(p)
        a = rz / (p * Ap).sum()
        x += a * p
        r -= a * Ap
        if math.sqrt((r * r).sum()) < 1e-7 * nb:
            break
        z = inv * r
        rz2 = (r * z).sum()
        p = z + (rz2 / rz) * p
        rz = rz2
    v = x * free
    ix = gx * (v[:, :, :-1] - v[:, :, 1:])
    iy = gy * (v[:, :-1, :] - v[:, 1:, :])
    jx = np.zeros(m.shape)
    jy = np.zeros(m.shape)
    jx[:, :, 1:] += ix ** 2 / 2
    jx[:, :, :-1] += ix ** 2 / 2
    jy[:, 1:, :] += iy ** 2 / 2
    jy[:, :-1, :] += iy ** 2 / 2
    J = np.sqrt(jx + jy) / RES  # A per mm of width
    P = (gx * (v[:, :, 1:] - v[:, :, :-1]) ** 2).sum() + (gy * (v[:, 1:, :] - v[:, :-1, :]) ** 2).sum()
    if len(vg):
        P += (vg * (v[0, vi, vj] - v[1, vi, vj]) ** 2).sum()
    drops = {s: float(abs(v[c].mean())) for s, c in cells.items()}
    return dict(mask=m, J=J, P=float(P), drops=drops, iters=it, vias=len(vg))


def save_png(path, mask, J):
    img = np.full((NY, 2 * NX + 20, 3), 255, np.uint8)
    stops = [(0, (200, 200, 200)), (0.15, (80, 120, 230)), (0.35, (60, 190, 90)), (A.watch / A.limit, (240, 210, 40)),
             (1.0, (230, 40, 30)), (1.2, (200, 0, 200))]
    for li in range(2):
        t = np.clip(J[li] / A.limit, 0, 1.2)
        rgb = np.zeros((NY, NX, 3))
        for k in range(len(stops) - 1):
            (a0, c0), (a1, c1) = stops[k], stops[k + 1]
            sel = (t >= a0) & (t <= a1)
            f = ((t - a0) / (a1 - a0))[..., None]
            rgb[sel] = (np.array(c0) * (1 - f) + np.array(c1) * f)[sel]
        rgb[~mask[li]] = (255, 255, 255)
        img[:, li * (NX + 20): li * (NX + 20) + NX] = rgb.astype(np.uint8)
    fitz.Pixmap(fitz.csRGB, img.shape[1], img.shape[0], img.tobytes(), 0).save(path)


def expand(terms):
    out = {}
    for k, a in terms.items():
        for spec in k.split():
            out[spec] = out.get(spec, 0.0) + float(a)
    return out


spec = json.load(open(A.cases, encoding="utf-8"))
out_dir = A.out or os.path.join(os.path.dirname(os.path.abspath(A.board)), "build")
os.makedirs(out_dir, exist_ok=True)
print(f"board {os.path.basename(A.board)}, copper {OZ:.2g} oz ({oz_src}), {T_BOARD * 1e3:.2g} mm, grid {RES} mm, "
      f"zones {'as stored' if A.no_refill else 'refilled'} ({time.time() - T0:.0f} s to load)")
if spec.get("note"):
    print(spec["note"])
print(f"{'case':12} {'I':>6} {'drop mV':>8} {'loss W':>7} {'max A/mm':>9}  {'>' + format(A.watch, 'g') + ' A/mm':>10} "
      f"{'>' + format(A.limit, 'g') + ' A/mm':>10}  worst spot")
results = []
for c in spec["cases"]:
    if A.filter and not any(f.lower() in c["name"].lower() for f in A.filter):
        continue
    net = net_name(c["net"])
    terms = expand(c["terminals"])
    I = c.get("current", max(sum(a for a in terms.values() if a > 0), -sum(a for a in terms.values() if a < 0)))
    t1 = time.time()
    r = solve(net, c["ref"], terms)
    J, m = r["J"], r["mask"]
    li, i, j = np.unravel_index(np.argmax(J * m), J.shape)
    area_w = float((J * m > A.watch).sum() * RES * RES)
    area_l = float((J * m > A.limit).sum() * RES * RES)
    drop = max(r["drops"].values()) * 1e3
    x, y = OX + (j + .5) * RES, OY + (i + .5) * RES
    lay = "F.Cu" if li == 0 else "B.Cu"
    print(f"{c['name']:12} {I:6.1f} {drop:8.1f} {r['P']:7.2f} {J[li, i, j]:9.1f}  {area_w:8.1f}mm2 {area_l:8.1f}mm2  "
          f"{lay} ({x:.1f},{y:.1f})  {time.time() - t1:.0f} s")
    png = None
    if not A.no_png:
        png = os.path.join(out_dir, f"current_{c['name']}.png")
        save_png(png, m, J)
    results.append(dict(name=c["name"], net=net, current=I, drop_mV=round(drop, 2), loss_W=round(r["P"], 3),
                        max_A_per_mm=round(float(J[li, i, j]), 2), area_watch_mm2=round(area_w, 2),
                        area_limit_mm2=round(area_l, 2), worst=dict(layer=lay, x=round(x, 2), y=round(y, 2)),
                        drops_mV={k: round(v * 1e3, 2) for k, v in r["drops"].items()}, vias=r["vias"],
                        cg_iterations=r["iters"], seconds=round(time.time() - t1, 1), png=png))
print("worst spot in KiCad page coordinates (mm), as the cursor shows them with the page origin")
if A.json:
    json.dump(dict(board=os.path.abspath(A.board), oz=OZ, grid_mm=RES, watch=A.watch, limit=A.limit, cases=results),
              open(A.json, "w", encoding="utf-8"), indent=1)
