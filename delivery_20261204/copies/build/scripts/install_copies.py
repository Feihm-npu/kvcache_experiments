#!/usr/bin/env python3
"""C1 (req_1126): put the selected offsets into the delivery as copies/build/copyN.

  python3 install_copies.py --build <copies/build> --selection offsets/selection.json \
      --source 50=/path/build/copy1:copy1:/path/tables \
      --source -15=/path/build/copy2:copy2:/path/tables \
      --source 37=/path/build/cand/dy_37:c37:/path/build/cand/tables ...

For every copy of offsets/selection.json the source is <dY>=<build directory>:<prefix>:<tables
directory>: the build directory holds build_copy.tcl's outputs (<prefix>.bit, <prefix>_routed.dcp,
build_log.txt, the console output, the reports) and the tables directory holds extract_tables.tcl's
outputs (<prefix>_*.tsv). They are copied under the copy's name: copyN/copyN.bit,
copyN/copyN_routed.dcp, tables/copyN/copyN_*.tsv. Files are copied, never rewritten, so the
SHA-256 of a bitstream does not depend on the name under which it was built.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

BUILD_FILES = [".bit", "_routed.dcp", "_drc.rpt", "_timing_summary.rpt", "_slice_footprint.txt",
               "_all_route_status.tsv", "_foreign_cells_in_copy_slices.txt", "_vivado.log", "_vivado.jou"]
TABLE_FILES = ["_cells.tsv", "_nets.tsv", "_nodes.tsv", "_tiles.tsv", "_net_delays.tsv", "_cell_delays.tsv",
               "_extract_log.txt", "_drc.rpt", "_timing_summary.rpt"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", type=Path, required=True)
    ap.add_argument("--selection", type=Path, required=True)
    ap.add_argument("--source", action="append", required=True, help="dY=BUILD_DIR:PREFIX:TABLES_DIR")
    args = ap.parse_args()
    sel = json.loads(args.selection.read_text())
    sources = {}
    for spec in args.source:
        dy, rest = spec.split("=", 1)
        build, prefix, tables = rest.split(":")
        sources[int(dy)] = (Path(build), prefix, Path(tables))
    made = []
    for c in sel["copies"]:
        name, dy = c["name"], c["dY"]
        if dy not in sources:
            raise SystemExit("no source for %s (dY=%+d)" % (name, dy))
        build, prefix, tables = sources[dy]
        dst, dst_t = args.build / name, args.build / "tables" / name
        for d in (dst, dst_t):
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True)
        for suffix in BUILD_FILES:
            src = build / (prefix + suffix)
            if src.exists():
                shutil.copy2(str(src), str(dst / (name + suffix)))
        shutil.copy2(str(build / "build_log.txt"), str(dst / "build_log.txt"))
        console = build / (prefix + "_console.out")          # build_copy.tcl run inside the directory
        if not console.exists():
            console = build / "console.out"                    # run_cands.sh
        if not console.exists():
            console = build.parent / (prefix + "_console.out")  # run from the parent directory
        if not console.exists():
            raise SystemExit("console output of %s not found under %s" % (prefix, build))
        shutil.copy2(str(console), str(dst / (name + "_console.out")))
        for suffix in TABLE_FILES:
            src = tables / (prefix + suffix)
            if not src.exists():
                raise SystemExit("missing table %s" % src)
            shutil.copy2(str(src), str(dst_t / (name + suffix)))
        made.append((name, dy, sorted(p.name for p in dst.iterdir())))
    for name, dy, files in made:
        print("%s (dY=%+d): %d files in %s/, tables in tables/%s/" % (name, dy, len(files), name, name))
    # a copy directory that is not selected any more is removed
    for d in sorted(args.build.glob("copy[0-9]*")):
        if d.is_dir() and d.name not in [m[0] for m in made]:
            shutil.rmtree(str(d))
            print("removed %s (not selected)" % d.name)
    for d in sorted((args.build / "tables").glob("copy[0-9]*")):
        if d.is_dir() and d.name not in [m[0] for m in made]:
            shutil.rmtree(str(d))
            print("removed tables/%s (not selected)" % d.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
