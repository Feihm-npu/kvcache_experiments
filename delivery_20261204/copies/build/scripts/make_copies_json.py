#!/usr/bin/env python3
"""C1 (req_1126): copies/build/copies.json, the registry of the delivered same-layout copies.

  python3 make_copies_json.py --build <copies/build> --scan offsets/build_scan.json \
      --selection offsets/selection.json --out copies.json

For every copy the registry holds the offset (dX, dY), the SHA-256 of the bitstream file and of its
configuration data, the SHA-256 of the routed checkpoint, the verdict lines of the build log, where
its unit location table and delay table are, and the result of compare_tables.py for it. The
selection rule and the full scan are referenced, so that the three copies can be traced back to
the 30 legal offsets.
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse_bit(path):
    data = Path(path).read_bytes()
    off, fields = 2 + struct.unpack(">H", data[:2])[0] + 2, {}
    while True:
        key, off = data[off:off + 1], off + 1
        if key == b"e":
            length = struct.unpack(">I", data[off:off + 4])[0]
            off += 4
            break
        n = struct.unpack(">H", data[off:off + 2])[0]
        fields[{b"a": "design", b"b": "part", b"c": "date", b"d": "time"}[key]] = \
            data[off + 2:off + 2 + n].rstrip(b"\0").decode()
        off += 2 + n
    config = data[off:off + length]
    return fields, sha(config), length


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", type=Path, required=True)
    ap.add_argument("--scan", type=Path, required=True)
    ap.add_argument("--selection", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    scan = json.loads(args.scan.read_text())
    selection = json.loads(args.selection.read_text())
    legal = set(o["dY"] for o in scan["legal_offsets"])
    comparison = json.loads((args.build / "tables" / "comparison.json").read_text())
    copies = {}
    for chosen in selection["copies"]:
        name, dy = chosen["name"], chosen["dY"]
        if dy not in legal:
            raise SystemExit("%s: dY=%d is not a legal offset of the scan" % (name, dy))
        d, t = args.build / name, args.build / "tables" / name
        bit, dcp = d / (name + ".bit"), d / (name + "_routed.dcp")
        header, config_sha, config_bytes = parse_bit(bit)
        log = (d / "build_log.txt").read_text().splitlines()
        checks = {
            "verify_pass": any(l.endswith("VERIFY PASS") for l in log),
            "cells_mismatches_0": any("cells verified (mismatches): 0" in l for l in log),
            "nets_mismatches_0": any("nets verified (mismatches): 0;" in l for l in log),
            "no_slice_overlap": any("copy slices 100, original slices 100, overlap 0, foreign cells inside copy slices 0" in l for l in log),
            "all_nets_routed": any("nets not fully routed in the whole design: 0" in l for l in log),
            "bitstream_written": any(("bitstream written: " + str(bit)) in l for l in log) or bit.exists(),
        }
        c = comparison["copies"][name]
        copies[name] = {
            "offset": {"dX": 0, "dY": dy},
            "bitstream": {"file": "%s/%s.bit" % (name, name), "sha256": sha(bit.read_bytes()), "bytes": bit.stat().st_size,
                          "config_data_sha256": config_sha, "config_data_bytes": config_bytes, "header": header},
            "routed_checkpoint": {"file": "%s/%s_routed.dcp" % (name, name), "sha256": sha(dcp.read_bytes())},
            "build_log": "%s/build_log.txt" % name,
            "build_checks": checks,
            "unit_location_table": "tables/%s/%s_cells.tsv" % (name, name),
            "routing_tables": ["tables/%s/%s_nets.tsv" % (name, name), "tables/%s/%s_nodes.tsv" % (name, name),
                               "tables/%s/%s_tiles.tsv" % (name, name)],
            "delay_tables": ["tables/%s/%s_net_delays.tsv" % (name, name), "tables/%s/%s_cell_delays.tsv" % (name, name)],
            "comparison_with_original": {
                "cells_nets_nodes_tiles_differ": sum(c["tables"][k]["mismatches"] for k in ("cells", "nets", "nodes", "tiles")),
                "cell_delay_rows_input_to_output_differ": c["tables"]["cell_delays"]["input_to_output_mismatches"],
                "cell_delay_rows_timing_checks_differ": c["tables"]["cell_delays"]["check_mismatches"],
                "net_delay_rows_differ": c["tables"]["net_delays"]["mismatches"],
                "net_delay_nets_differ": len(c["tables"]["net_delays"]["per_net"]),
                "net_delay_max_abs_difference_ns": c["tables"]["net_delays"]["max_abs_difference_ns"],
            },
        }
    out = {
        "schema": "req_1126.copies.copies/1", "requirement": "C1",
        "original": {
            "bitstream": {"file": "zybo/module/frozen/system_wrapper_apuf_ff_20260917.bit",
                          "sha256": "224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd",
                          "config_data_sha256": "40d3278c02a49e490fe68d6e2d551dc6e1c33e46d0d909bd494d469541d7f83c"},
            "unit_location_table": "tables/orig/orig_cells.tsv",
            "routing_tables": ["tables/orig/orig_nets.tsv", "tables/orig/orig_nodes.tsv", "tables/orig/orig_tiles.tsv"],
            "delay_tables": ["tables/orig/orig_net_delays.tsv", "tables/orig/orig_cell_delays.tsv"],
        },
        "moved_set": {"cells": 534, "nets": 529, "routing_nodes": 3141, "routing_tiles": 190,
                      "description": ("the four g_oi_apuf[j].u_oi_core (u_launch_top, u_launch_bot, the 64 u_top_mux and "
                                      "u_bot_mux stages, top_p_inst, bot_p_inst, q_reg), the top-level oi_launch_r_reg and "
                                      "its ninth load oi_launch_r_i_1; the nets top_p, bot_p, top_final, bot_final and the "
                                      "launch net oi_launch_r_reg_n_0")},
        "offset_scan": {"file": "offsets/build_scan.json", "legal_offsets": len(legal),
                        "selection": "offsets/selection.json", "rule_for_the_copies": selection["rule"]},
        "copies": copies,
    }
    args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    for name, c in sorted(copies.items()):
        print("%s (%+d,%+d): bit %s  config %s  checks %s" % (
            name, c["offset"]["dX"], c["offset"]["dY"], c["bitstream"]["sha256"][:16], c["bitstream"]["config_data_sha256"][:16],
            all(c["build_checks"].values())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
