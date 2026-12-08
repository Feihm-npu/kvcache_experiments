#!/usr/bin/env python3
"""C1 (req_1126): compare the tables of each copy with the tables of the original, row by row.

  python3 compare_tables.py --orig <dir> --copy copy1=0,50=<dir> [--copy copy2=dx,dy=<dir> ...] \
      --out comparison.json [--text comparison.txt]

<dir> holds the files written by extract_tables.tcl:
  <prefix>_cells.tsv        cell, ref name, site (LOC), BEL, tile, pins (REF_PIN=DIR:site pin, ...)
  <prefix>_nets.tsv         net, pins, ROUTE string, ROUTE_STATUS, IS_ROUTE_FIXED
  <prefix>_nodes.tsv        net, node (TILE_XxYy/WIRE), cost code
  <prefix>_tiles.tsv        tile, type        (the tile of every routing node: 190 rows)
  <prefix>_net_delays.tsv   net, driver pin, load pin, corner, delay type, DATAPATH_NET_DELAY (ns)
  <prefix>_cell_delays.tsv  cell, from pin, to pin, arc type, DELAY_SLOW_MAX_RISE, DELAY_SLOW_MAX_FALL (ns)
                           arc types: combinational, Reg Clk to Q, Reg Set/Clr = an input pin to an output pin
                           (the cell delay of the requirement); setup, hold, recovery, removal = timing checks
                           between two input pins of a register (reported separately)

The prefix of a directory is the name of its last path component. A copy is compared after moving
every site, tile and node by its offset (dX, dY). The output lists every row that is not an exact
translation of the original, so that a non-empty list is a deviation and not a summary.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

XY = re.compile(r"^(.*?)_X(\d+)Y(\d+)$")


def shift(name, dx, dy):
    m = XY.match(name)
    if not m:
        return name
    return "%s_X%dY%d" % (m.group(1), int(m.group(2)) + dx, int(m.group(3)) + dy)


def shift_text(text, dx, dy):
    """Every _XxYy name inside a string (site pins such as SLICE_X8Y19/A) moved by (dx, dy)."""
    return re.sub(r"([A-Za-z0-9]+(?:_[A-Za-z0-9]+)*)_X(\d+)Y(\d+)",
                  lambda m: "%s_X%dY%d" % (m.group(1), int(m.group(2)) + dx, int(m.group(3)) + dy), text)


def rows(path):
    return [l.split("\t") for l in path.read_text().splitlines()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(d):
    p = Path(d).name
    return {"dir": Path(d), "prefix": p,
            "cells": rows(Path(d) / (p + "_cells.tsv")), "nets": rows(Path(d) / (p + "_nets.tsv")),
            "nodes": rows(Path(d) / (p + "_nodes.tsv")), "tiles": dict(rows(Path(d) / (p + "_tiles.tsv"))),
            "net_delays": rows(Path(d) / (p + "_net_delays.tsv")),
            "cell_delays": rows(Path(d) / (p + "_cell_delays.tsv"))}


def compare(orig, copy, dx, dy):
    out = {"offset": {"dX": dx, "dY": dy}, "tables": {}}
    bad = []
    # ---- cells: same order, same ref, site and tile moved, same BEL, same pins
    diffs = []
    if len(orig["cells"]) != len(copy["cells"]):
        diffs.append(["row count", len(orig["cells"]), len(copy["cells"])])
    for o, c in zip(orig["cells"], copy["cells"]):
        expect = [o[0], o[1], shift(o[2], dx, dy), o[3], shift(o[4], dx, dy), shift_text(o[5], dx, dy)]
        if c != expect:
            diffs.append({"cell": o[0], "copy": c[1:], "expected": expect[1:]})
    out["tables"]["cells"] = {"rows": len(orig["cells"]), "mismatches": len(diffs), "different": diffs[:50]}
    bad += diffs
    # ---- nets: same pins, same ROUTE string, same status; the copy's routes are fixed
    diffs, fixed_o, fixed_c = [], set(), set()
    if len(orig["nets"]) != len(copy["nets"]):
        diffs.append(["row count", len(orig["nets"]), len(copy["nets"])])
    for o, c in zip(orig["nets"], copy["nets"]):
        if o[:4] != c[:4]:
            diffs.append({"net": o[0], "copy": c[1:4], "expected": o[1:4]})
        if o[4] == "1":
            fixed_o.add(o[0])
        if c[4] == "1":
            fixed_c.add(c[0])
    out["tables"]["nets"] = {"rows": len(orig["nets"]), "mismatches": len(diffs), "different": diffs[:50],
                             "route_string_identical": not diffs,
                             "routes_fixed_in_original": len(fixed_o), "routes_fixed_in_copy": len(fixed_c),
                             "routed_nets_fixed_in_copy": len(fixed_c)}
    bad += diffs
    # ---- nodes: every node is the original node moved
    on, cn = {}, {}
    for r in orig["nodes"]:
        on.setdefault(r[0], []).append((r[1], r[2]))
    for r in copy["nodes"]:
        cn.setdefault(r[0], []).append((r[1], r[2]))
    diffs, total = [], 0
    if set(on) != set(cn):
        diffs.append(["net set differs", sorted(set(on) ^ set(cn))[:20]])
    for net in on:
        if net not in cn:
            continue
        total += len(on[net])
        expect = sorted((shift(n.split("/")[0], dx, dy) + "/" + n.split("/")[1], k) for n, k in on[net])
        if sorted(cn[net]) != expect:
            diffs.append({"net": net, "copy": sorted(cn[net])[:12], "expected": expect[:12]})
    out["tables"]["nodes"] = {"rows": total, "nets": len(on), "mismatches": len(diffs), "different": diffs[:20]}
    bad += diffs
    # ---- tiles: every tile has a counterpart of the same type
    diffs = []
    for t, ty in orig["tiles"].items():
        s = shift(t, dx, dy)
        if copy["tiles"].get(s) != ty:
            diffs.append({"tile": t, "type": ty, "copy": s, "copy_type": copy["tiles"].get(s)})
    extra = sorted(set(copy["tiles"]) - set(shift(t, dx, dy) for t in orig["tiles"]))
    out["tables"]["tiles"] = {"rows": len(orig["tiles"]), "mismatches": len(diffs), "different": diffs[:50],
                              "copy_only": extra[:20]}
    bad += diffs
    # ---- net delays: same key, corner and type; the value must be equal
    key = lambda r: tuple(r[:3])
    od, cd = dict((key(r), r) for r in orig["net_delays"]), dict((key(r), r) for r in copy["net_delays"])
    diffs, no_path, fast = [], 0, 0
    if set(od) != set(cd) or len(od) != len(orig["net_delays"]) or len(cd) != len(copy["net_delays"]):
        diffs.append(["row set differs", sorted(set(od) ^ set(cd))[:20]])
    per_net = {}
    for k in sorted(set(od) & set(cd)):
        o, c = od[k], cd[k]
        if o[3] == "NONE":
            no_path += 1
            if c[3] != "NONE":
                diffs.append({"row": list(k), "original": o[3:], "copy": c[3:]})
            continue
        if o[3] == "Fast":
            fast += 1
        if o[3:5] != c[3:5] or o[5] != c[5]:
            d = {"row": list(k), "corner": o[3], "type": o[4], "original_s": o[5], "copy_s": c[5],
                 "copy_minus_original_ns": float(c[5]) - float(o[5]) if c[5] else None}
            diffs.append(d)
            per_net.setdefault(k[0], []).append(d["copy_minus_original_ns"])
    out["tables"]["net_delays"] = {
        "rows": len(orig["net_delays"]), "mismatches": len(diffs), "different": diffs,
        "rows_without_timing_path": no_path, "rows_fast_corner_zero": fast,
        "per_net": dict((n, {"rows": len(v), "min_ns": min(v), "max_ns": max(v)}) for n, v in per_net.items()),
        "max_abs_difference_ns": max([abs(x) for v in per_net.values() for x in v], default=0.0)}
    bad += diffs
    # ---- cell delays: input -> output arcs must be identical; timing checks between input pins are
    # reported apart because their values follow the slews at the pins (clock branch, reset route)
    checks = ("setup", "hold", "recovery", "removal")
    is_check = lambda r: r[3] in checks
    pairs = list(zip(orig["cell_delays"], copy["cell_delays"]))
    io_diff = [{"original": o, "copy": c} for o, c in pairs if not is_check(o) and o != c]
    ck_diff = [{"cell": o[0], "from": o[1], "to": o[2], "check": o[3], "original_s": [o[4], o[5]], "copy_s": [c[4], c[5]]}
               for o, c in pairs if is_check(o) and o != c]
    counts_o = [len(orig["cell_delays"]), len(copy["cell_delays"])]
    if counts_o[0] != counts_o[1]:
        io_diff.append(["row count"] + counts_o)
    out["tables"]["cell_delays"] = {
        "rows": len(orig["cell_delays"]),
        "input_to_output_rows": sum(1 for r in orig["cell_delays"] if not is_check(r)),
        "input_to_output_mismatches": len(io_diff), "input_to_output_different": io_diff[:20],
        "check_rows": sum(1 for r in orig["cell_delays"] if is_check(r)),
        "check_mismatches": len(ck_diff), "check_different": ck_diff,
        "note": ("input -> output arcs are the cell delays of the requirement; setup/hold/recovery/removal "
                 "arcs are timing checks between two input pins of a register and depend on the slews "
                 "of the nets arriving at those pins")}
    bad += io_diff + ck_diff
    out["tables_with_differences"] = sorted(t for t, v in out["tables"].items() if any(
        v.get(k) for k in ("mismatches", "input_to_output_mismatches", "check_mismatches")))
    out["all_rows_equal"] = {
        "cells_nets_nodes_tiles": not any(out["tables"][t]["mismatches"] for t in ("cells", "nets", "nodes", "tiles")),
        "cell_delays_input_to_output": out["tables"]["cell_delays"]["input_to_output_mismatches"] == 0,
        "cell_delays_timing_checks": out["tables"]["cell_delays"]["check_mismatches"] == 0,
        "net_delays": out["tables"]["net_delays"]["mismatches"] == 0}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orig", required=True)
    ap.add_argument("--copy", action="append", required=True, help="NAME=dX,dY=DIRECTORY")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    orig = load(args.orig)
    result = {"schema": "req_1126.copies.comparison/1", "requirement": "C1 (delay tables: every copy row must equal the original row)",
              "original": {"dir": str(args.orig), "rows": {k: (len(v) if isinstance(v, list) else len(v)) for k, v in orig.items()
                                                           if k in ("cells", "nets", "nodes", "tiles", "net_delays", "cell_delays")}},
              "copies": {}}
    for spec in args.copy:
        name, off, d = spec.split("=")
        dx, dy = (int(x) for x in off.split(","))
        result["copies"][name] = compare(orig, load(d), dx, dy)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    for name, r in result["copies"].items():
        t = r["tables"]
        print("%s (%+d,%+d): cells %d/%d, nets %d/%d, nodes %d/%d, tiles %d/%d differ; cell arcs input->output "
              "%d/%d, timing checks %d/%d differ; net-delay rows %d of %d differ (max %.3f ns, %d nets)" % (
                  name, r["offset"]["dX"], r["offset"]["dY"], t["cells"]["mismatches"], t["cells"]["rows"],
                  t["nets"]["mismatches"], t["nets"]["rows"], t["nodes"]["mismatches"], t["nodes"]["rows"],
                  t["tiles"]["mismatches"], t["tiles"]["rows"],
                  t["cell_delays"]["input_to_output_mismatches"], t["cell_delays"]["input_to_output_rows"],
                  t["cell_delays"]["check_mismatches"], t["cell_delays"]["check_rows"],
                  t["net_delays"]["mismatches"], t["net_delays"]["rows"], t["net_delays"]["max_abs_difference_ns"],
                  len(t["net_delays"]["per_net"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
