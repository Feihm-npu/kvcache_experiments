#!/usr/bin/env python3
"""C1 (req_1126): which legal offsets become the copies.

  python3 select_copies.py --deviation offsets/delay_deviation.json --out offsets/selection.json

delay_deviation.json (delay_deviation.py) holds, for every legal offset of offsets/build_scan.json,
how much its delay tables differ from those of the original design. The copies are the three with
the smallest deviation, ranked by:
  1. input -> output cell-arc rows that differ,
  2. net-delay rows that differ,
  3. nets whose delay change is not the same for all loads,
  4. timing-check arc rows that differ,
  5. distance from dY = +50 (the clock-region translation the requirement anticipated).
They are named copy1, copy2, copy3 in this order. The requirement allows one to three copies.
"""
import argparse
import json
import sys
from pathlib import Path


def key(item):
    name, c = item
    dy = c["offset"]["dY"]
    return (c["cell_arc_rows_input_to_output_differ"], c["net_delay_rows_differ"], len(c["nets_with_changed_skew"]),
            c["cell_arc_rows_timing_checks_differ"], abs(dy - 50), dy)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deviation", type=Path, required=True)
    ap.add_argument("--scan", type=Path, default=None, help="offsets/build_scan.json (every legal offset must be present)")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    dev = json.loads(args.deviation.read_text())
    ranked = sorted(dev["candidates"].items(), key=key)
    if args.scan:
        legal = sorted(o["dY"] for o in json.loads(args.scan.read_text())["legal_offsets"])
        have = sorted(c["offset"]["dY"] for _, c in ranked)
        if legal != have:
            raise SystemExit("the deviation table does not cover the legal offsets: %r vs %r" % (have, legal))
    chosen = ranked[:3]
    out = {
        "schema": "req_1126.copies.selection/1", "requirement": "C1.5",
        "rule": ("the three legal offsets whose delay tables differ least from the original design, ranked by the "
                 "input -> output cell-arc rows that differ, then the net-delay rows that differ, then the nets with "
                 "a change of skew, then the timing-check rows that differ, then the distance from dY = +50"),
        "ranked_offsets": [dict(name=n, dY=c["offset"]["dY"], arcs=c["cell_arc_rows_input_to_output_differ"],
                                net_rows=c["net_delay_rows_differ"], skew_nets=len(c["nets_with_changed_skew"]),
                                checks=c["cell_arc_rows_timing_checks_differ"],
                                race_change_max_abs_ps=c["race_difference_change_max_abs_ps"]) for n, c in ranked],
        "copies": [dict((k, v) for k, v in zip(("name", "dY", "arcs", "net_rows", "skew_nets", "checks",
                                                "race_change_max_abs_ps"),
                                               ("copy%d" % (i + 1), c["offset"]["dY"], c["cell_arc_rows_input_to_output_differ"],
                                                c["net_delay_rows_differ"], len(c["nets_with_changed_skew"]),
                                                c["cell_arc_rows_timing_checks_differ"], c["race_difference_change_max_abs_ps"])))
                   for i, (n, c) in enumerate(chosen)],
    }
    args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    for i, (n, c) in enumerate(ranked):
        print("%2s dY=%+4d arcs %2d rows %3d skew %2d checks %d race %3d ps" % (
            "" if i >= 3 else "copy%d" % (i + 1), c["offset"]["dY"], c["cell_arc_rows_input_to_output_differ"],
            c["net_delay_rows_differ"], len(c["nets_with_changed_skew"]), c["cell_arc_rows_timing_checks_differ"],
            c["race_difference_change_max_abs_ps"]))
    print("copies:", [(x["name"], x["dY"]) for x in out["copies"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
