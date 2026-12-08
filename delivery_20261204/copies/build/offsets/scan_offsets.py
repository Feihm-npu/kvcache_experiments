#!/usr/bin/env python3
"""C1 (req_1126): which translations (dX, dY) of the moved set are legal on the device?

Input (export_sites.tcl on the 0917 routed checkpoint, in this directory):
  slices.tsv        every SLICE site: name, site type, tile, tile type
  tiles_all.tsv     every tile of the device: name, type
  moved_cells.tsv   the moved cells: name, LOC, BEL, ref name (the VCC constant cells have no LOC)
  moved_nodes.tsv   every routing node of the moved nets: TILE_XxYy/WIRE

An offset is legal when
  (a) every moved cell's site, moved by (dX, dY), exists with the same site type (SLICEL / SLICEM) and
      the same tile type (the BELs and pins of a site depend on its type);
  (b) every tile that carries a routing node of a moved net, moved by (dX, dY), exists with the same
      tile type;
  (c) no slice of the copy is a slice of the original (requirement C1.3).
Phase 2 (check the wires themselves at the translated tiles) is done in Vivado for the survivors.
"""
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def xy(name):
    """(X, Y) of a site or tile name; None for anything else. Several tiles can share one (X, Y):
    INT_L_X10Y19, INT_INTERFACE_L_X10Y19 and PCIE_NULL_X10Y19 all do, so tiles are keyed by name."""
    m = re.search(r"_X(\d+)Y(\d+)$", name)
    return (int(m.group(1)), int(m.group(2))) if m else None


def shift(name, dx, dy):
    """The name moved by (dX, dY), or None when the name has no _XxYy suffix."""
    m = re.search(r"_X(\d+)Y(\d+)$", name)
    if not m:
        return None
    x, y = int(m.group(1)), int(m.group(2))
    return "%s_X%dY%d" % (name[:m.start()], x + dx, y + dy)


def main():
    slices, tiles = {}, {}
    for line in (HERE / "slices.tsv").read_text().splitlines():
        name, stype, tile, ttype = line.split("\t")
        slices[name] = (stype, ttype, tile)
    for line in (HERE / "tiles_all.tsv").read_text().splitlines():
        name, ttype = line.split("\t")
        tiles[name] = ttype
    cells = [l.split("\t") for l in (HERE / "moved_cells.tsv").read_text().splitlines()]
    placed = [(c[0], c[1], c[2], c[3]) for c in cells if c[1].startswith("SLICE_")]
    node_tiles = collections.Counter(line.split("/")[0] for line in (HERE / "moved_nodes.tsv").read_text().splitlines())
    cell_x = sorted(set(xy(p[1])[0] for p in placed))
    cell_y = sorted(set(xy(p[1])[1] for p in placed))
    orig = set(p[1] for p in placed)
    sx = sorted(set(xy(k)[0] for k in slices))
    sy = sorted(set(xy(k)[1] for k in slices))
    scan = [(dx, dy) for dy in range(min(sy) - max(cell_y), max(sy) - min(cell_y) + 1)
            for dx in range(min(sx) - max(cell_x), max(sx) - min(cell_x) + 1)]
    legal, failures = [], collections.Counter()
    best = []
    for dx, dy in scan:
        bad_sites = sum(1 for _, site, _, _ in placed
                        if shift(site, dx, dy) not in slices
                        or slices[shift(site, dx, dy)][:2] != slices[site][:2])
        bad_tiles = sum(n for tile, n in node_tiles.items() if tiles.get(shift(tile, dx, dy)) != tiles[tile])
        overlap = len(set(shift(p[1], dx, dy) for p in placed) & orig)
        bad = bad_sites + bad_tiles + overlap
        if bad == 0:
            legal.append({"dX": dx, "dY": dy})
        else:
            failures["site or tile type differs" if bad_sites else "routing tile type differs" if bad_tiles
                      else "slice overlap"] += 1
            best.append((bad, dx, dy, bad_sites, bad_tiles, overlap))
    best.sort()
    out = {
        "schema": "req_1126.copies.offset_scan/1", "requirement": "C1.2/C1.3",
        "inputs": "export of the 0917 routed checkpoint (export_sites.tcl): slices.tsv, tiles_all.tsv, moved_cells.tsv, moved_nodes.tsv",
        "moved_cells_placed": len(placed), "constant_cells_without_loc": len(cells) - len(placed),
        "moved_cells_footprint": {"slice_X": [min(cell_x), max(cell_x)], "slice_Y": [min(cell_y), max(cell_y)],
                                  "slices": len(orig)},
        "routing": {"nodes": sum(node_tiles.values()), "tiles": len(node_tiles),
                    "tiles_by_type": dict(collections.Counter(tiles[t] for t in node_tiles).most_common())},
        "device_slice_grid": {"slice_X": [min(sx), max(sx)], "slice_Y": [min(sy), max(sy)], "slices": len(slices)},
        "offsets_scanned": len(scan),
        "offset_ranges": {"dX": [min(s[0] for s in scan), max(s[0] for s in scan)],
                          "dY": [min(s[1] for s in scan), max(s[1] for s in scan)]},
        "criteria": ["(a) every moved cell's site exists at the offset with the same site type and tile type",
                     "(b) every tile carrying a routing node of a moved net exists at the offset with the same tile type",
                     "(c) no slice of the copy is one of the original slices"],
        "legal_offsets": legal,
        "rejected_offsets": {"count": len(scan) - len(legal),
                             "first_failing_criterion": dict(failures),
                             "closest_rejections": [{"dX": d[1], "dY": d[2], "problems": d[0], "cell_sites": d[3],
                                                     "routing_tiles": d[4], "slice_overlap": d[5]} for d in best[:8]]},
        "note": ("Phase 1 is on site and tile types only. For every surviving offset phase 2 checks in Vivado "
                 "that each routing wire exists in the translated tile and that the cells can be placed with "
                 "their BELs and locked pins; the build of the copy is the final proof."),
    }
    (HERE / "offset_scan.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: out[k] for k in ("moved_cells_placed", "routing", "offsets_scanned", "legal_offsets")}, indent=1))
    print("first failing criterion:", dict(failures))
    for d in best[:6]:
        print("  closest rejection: dX=%+d dY=%+d problems=%d (sites %d, routing tiles %d, overlap %d)" % (
            d[1], d[2], d[0], d[3], d[4], d[5]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
