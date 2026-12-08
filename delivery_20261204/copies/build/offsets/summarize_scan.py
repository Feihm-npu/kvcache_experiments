#!/usr/bin/env python3
"""C1 (req_1126): the legal offsets of the moved set, from the three scans in this directory.

  python3 summarize_scan.py [--scan-dir <dir with dy_<dY>/ from run_scan.sh>] [--out build_scan.json] [--copies]

offset_scan.json      phase 1 (scan_offsets.py): site and tile types, slice overlap
phase2_wires.tsv      phase 2 (phase2_wires.tcl): every routing wire exists in its translated tile
dy_<dY>/              phase 3 (run_scan.sh / scan_build.tcl): the real build up to its VERIFY line

An offset is legal when all three phases accept it. Which of the legal offsets become the copies is
decided afterwards by select_copies.py, from the delay tables of every legal offset (run_cands.sh).
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def log_value(text, pattern):
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scan-dir", type=Path, default=HERE)
    ap.add_argument("--out", type=Path, default=HERE / "build_scan.json")
    args = ap.parse_args()
    phase1 = json.loads((HERE / "offset_scan.json").read_text())
    candidates = [o["dY"] for o in phase1["legal_offsets"]]
    wires = dict()
    for line in (HERE / "phase2_wires.tsv").read_text().splitlines()[1:]:
        dy, tiles, tiles_missing, w, missing, first = line.split("\t")
        wires[int(dy)] = {"wires": int(w), "wires_missing": int(missing), "tiles_missing": int(tiles_missing)}
    rows, legal = [], []
    for dy in candidates:
        d = args.scan_dir / ("dy_%d" % dy)
        row = {"dY": dy, "phase1_site_tile_types_and_no_overlap": True, "phase2_wires": wires.get(dy)}
        result, blog = d / "scan_result.txt", d / "build_log.txt"
        text = blog.read_text() if blog.exists() else ""
        row["phase3_build"] = {
            "route_strings_reapplied_on": log_value(text, r"re-applied the original route strings on (\d+) nets"),
            "route_string_failures": log_value(text, r"re-applied the original route strings on \d+ nets, failures (\d+)"),
            "cells_moved_failures": log_value(text, r"moved 534 cells .* failures (\d+)"),
            "build_log": "offsets/scan/dy_%d/build_log.txt" % dy,
        }
        if result.exists():
            lines = result.read_text().splitlines()
            verdict = lines[0].split("\t")[1] if lines and lines[0].startswith("VERIFY\t") else None
            r = dict(l.split("\t") for l in lines[1:] if "\t" in l)     # cells_mismatches, nets_mismatches, ...
            row["phase3_build"].update({
                "verdict": verdict, "cells_mismatches": int(r["cells_mismatches"]), "nets_mismatches": int(r["nets_mismatches"]),
                "slice_overlap": int(r["slice_overlap"]), "foreign_cells_in_copy_slices": int(r["foreign_cells"])})
            ok = (verdict == "PASS" and row["phase3_build"]["cells_mismatches"] == 0
                  and row["phase3_build"]["nets_mismatches"] == 0 and row["phase3_build"]["slice_overlap"] == 0
                  and row["phase3_build"]["foreign_cells_in_copy_slices"] == 0 and row["phase3_build"]["route_string_failures"] == 0)
        elif text:
            # the build stopped at the route strings: Vivado refused some of them, so the translation is not legal
            row["phase3_build"].update(verdict="FAIL", note="the original route strings could not all be re-applied")
            ok = False
        else:
            row["phase3_build"].update(verdict=None, note="not built")
            ok = False
        row["legal"] = bool(ok and wires.get(dy, {}).get("wires_missing") == 0)
        if row["legal"]:
            legal.append(dy)
        rows.append(row)
    out = {
        "schema": "req_1126.copies.build_scan/1", "requirement": "C1.2 C1.3 C1.5",
        "phases": {
            "phase1": "scan_offsets.py: %d offsets scanned (dX %d..%d, dY %d..%d); %d pass: every moved cell's site and every routing tile keeps its type and no slice of the copy is one of the original slices"
                      % (phase1["offsets_scanned"], *phase1["offset_ranges"]["dX"], *phase1["offset_ranges"]["dY"], len(candidates)),
            "phase2": "phase2_wires.tcl: for each phase-1 candidate, every routing wire of the moved nets exists in its translated tile",
            "phase3": "run_scan.sh with scan_build.tcl: build_copy.tcl up to its VERIFY line (move the cells with BEL and locked pins, re-apply the original route strings, place and route the rest, verify sites, BELs, pin maps and routing nodes)",
        },
        "legal_offsets": [{"dX": 0, "dY": d} for d in legal],
        "rejected_offsets": [row["dY"] for row in rows if not row["legal"]],
        "candidates": rows,
    }
    out["copies"] = "offsets/selection.json (select_copies.py: the three legal offsets whose delay tables differ least)"
    args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print("legal dY:", legal)
    print("rejected dY:", out["rejected_offsets"])
    for row in rows:
        b = row["phase3_build"]
        print("  dY=%+d  phase2 wires missing %s  build %s  route failures %s  problems(cells %s, nets %s, overlap %s, foreign %s)" % (
            row["dY"], row["phase2_wires"]["wires_missing"] if row["phase2_wires"] else "?", b.get("verdict"),
            b.get("route_string_failures"), b.get("cells_mismatches"), b.get("nets_mismatches"),
            b.get("slice_overlap"), b.get("foreign_cells_in_copy_slices")))
    print("copies: see offsets/selection.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
