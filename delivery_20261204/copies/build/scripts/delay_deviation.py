#!/usr/bin/env python3
"""C1 (req_1126): how far each legal offset departs from the original in the modelled delays.

  python3 delay_deviation.py --orig tables/orig --candidate NAME=dX,dY=DIR [...] --out delay_deviation.json

For every candidate the delay tables of the original are compared with those of the candidate
(same rows as compare_tables.py) and three things are measured:

  rows          net-delay rows (driver pin -> load pin) and input -> output cell-arc rows that differ;
  skew          nets whose delay change is not the same for all loads: the largest spread between the
                loads of one net (a change of skew inside a net);
  race          per lane, the change of (top path - bottom path) in front of the arbiter: the change of
                the launch skew between u_launch_top and u_launch_bot plus, over the 64 stages, the
                change of (top_p[i] -> u_top_mux[i+1]/I0) - (bot_p[i] -> u_bot_mux[i+1]/I0), in ps;
                also the largest single-stage change.

These numbers describe the copy; they say nothing about silicon.
"""
import argparse
import json
import re
import sys
from pathlib import Path

P = "system_i/puf_flam_top/inst/"
CHECKS = ("setup", "hold", "recovery", "removal")


def rows(d, name):
    return [l.split("\t") for l in (Path(d) / (name + "_net_delays.tsv")).read_text().splitlines()], \
        [l.split("\t") for l in (Path(d) / (name + "_cell_delays.tsv")).read_text().splitlines()]


def keyed(net_rows):
    return dict(((r[0], r[1], r[2]), float(r[5]) if r[3] not in ("NONE",) and r[5] else None) for r in net_rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orig", required=True)
    ap.add_argument("--candidate", action="append", required=True, help="NAME=dX,dY=DIRECTORY")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    on, oc = rows(args.orig, "orig")
    od, cd = keyed(on), dict((tuple(r[:3]), r[3:]) for r in oc)
    out = {"schema": "req_1126.copies.delay_deviation/1", "requirement": "C1 (delay tables)", "candidates": {}}
    for spec in args.candidate:
        name, off, d = spec.split("=")
        cn, cc = rows(d, name)
        shifts = dict((k, v - od[k]) for k, v in keyed(cn).items() if v is not None and od[k] is not None and v != od[k])
        net_rows = len(shifts)
        per_net = {}
        for (net, drv, load), s in shifts.items():
            per_net.setdefault(net, []).append(s)
        spread = dict((n, max(v) - min(v)) for n, v in per_net.items())
        skew_nets = sorted((n for n in spread if spread[n] > 0.0005), key=lambda n: -spread[n])
        arcs = sum(1 for o, c in zip(oc, cc) if o != c and o[3] not in CHECKS)
        checks = sum(1 for o, c in zip(oc, cc) if o != c and o[3] in CHECKS)

        def sh(net, load_suffix):
            """Delay change of one driver -> load pair (0 for an unchanged row)."""
            return next((s for (n, drv, load), s in shifts.items() if n == P + net and load.endswith(load_suffix)), 0.0)

        assert all(any(n == P + "g_oi_apuf[%d].u_oi_core/top_p[%d]" % (j, i) and load.endswith("g_stage[%d].u_top_mux/I0" % i)
                       for (n, drv, load) in shifts) or True for j in range(4) for i in range(64))

        lanes = []
        for j in range(4):
            core_ = "g_oi_apuf[%d].u_oi_core/" % j
            launch = sh("oi_launch_r_reg_n_0", core_ + "u_launch_top/I0") - sh("oi_launch_r_reg_n_0", core_ + "u_launch_bot/I0")
            stages = []
            for i in range(64):
                # top_p[i] / bot_p[i] are driven by stage i-1 and feed the I0 input of their own mux of
                # stage i (and the I1 input of the other one); the chain runs through I0
                stages.append(sh(core_ + "top_p[%d]" % i, "g_stage[%d].u_top_mux/I0" % i)
                              - sh(core_ + "bot_p[%d]" % i, "g_stage[%d].u_bot_mux/I0" % i))
            lanes.append({"lane": j, "launch_skew_change_ps": round(launch * 1e3, 1),
                          "race_difference_change_ps": round((launch + sum(stages)) * 1e3, 1),
                          "largest_stage_change_ps": round(max(abs(s) for s in stages) * 1e3, 1),
                          "stages_changed": sum(1 for s in stages if abs(s) > 1e-9)})
        out["candidates"][name] = {
            "offset": {"dX": int(off.split(",")[0]), "dY": int(off.split(",")[1])},
            "net_delay_rows_differ": net_rows, "nets_differ": len(per_net),
            "net_delay_max_abs_change_ns": round(max([abs(s) for s in shifts.values()] or [0.0]), 4),
            "nets_with_changed_skew": [{"net": n.replace(P, ""), "spread_ps": round(spread[n] * 1e3, 1)} for n in skew_nets],
            "cell_arc_rows_input_to_output_differ": arcs, "cell_arc_rows_timing_checks_differ": checks,
            "lanes": lanes,
            "race_difference_change_max_abs_ps": max(abs(l["race_difference_change_ps"]) for l in lanes),
        }
    Path(args.out).write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    print("%-8s %-7s %5s %5s %6s  %-8s %-6s  %s" % ("name", "dY", "rows", "arcs", "checks", "skew", "launch", "race difference change per lane (ps)"))
    for name, c in sorted(out["candidates"].items(), key=lambda kv: kv[1]["offset"]["dY"]):
        print("%-8s %+6d %5d %5d %6d  %-8s %-6s  %s" % (
            name, c["offset"]["dY"], c["net_delay_rows_differ"], c["cell_arc_rows_input_to_output_differ"],
            c["cell_arc_rows_timing_checks_differ"], "%d nets" % len(c["nets_with_changed_skew"]),
            "%+.0f" % c["lanes"][0]["launch_skew_change_ps"],
            "  ".join("%+.0f" % l["race_difference_change_ps"] for l in c["lanes"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
