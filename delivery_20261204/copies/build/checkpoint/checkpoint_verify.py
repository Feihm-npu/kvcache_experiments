#!/usr/bin/env python3
"""C1 step 1 (req_1126): does the 0917 routed checkpoint regenerate the frozen bitstream?

  python3 checkpoint_verify.py --frozen system_wrapper_apuf_ff_20260917.bit \
      --regen regen_from_routed_dcp.bit --routed-dcp system_wrapper_routed.dcp --build-script build_ff.tcl \
      --vivado-log verify.out --out checkpoint_verify.json

regen_from_routed_dcp.bit is what verify.tcl (write_bitstream on the opened checkpoint) produced.
The .bit header (preamble, design name, part, date, time) is not compared; the configuration data
after the 'e' (0x65) length field is compared byte by byte. Also written: the SHA-256 of both
configuration data blocks and of both files, the header fields, the first and last byte offset at
which the files differ, and whether every difference lies before the configuration data.
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

FROZEN_SHA = "224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd"
BUILD_SCRIPT_SHA = "114b786a4edaaaec03bd94d8643af70df771e699800bf39516d3d4ace8dca069"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse(path):
    """Fields of a Xilinx .bit file as the frozen research firmware's parse_bit_data() reads them: a
    2-byte length and the preamble, 2 bytes, then 'a' design, 'b' part, 'c' date, 'd' time and the
    'e' (0x65) 4-byte length of the configuration data."""
    data = Path(path).read_bytes()
    off, fields = 2 + struct.unpack(">H", data[:2])[0] + 2, {}
    while True:
        if off >= len(data):
            raise ValueError("bit header parse: no 0x65 field")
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
    if len(config) != length:
        raise ValueError("bit file is shorter than its length field says")
    return {"file": str(path), "file_bytes": len(data), "file_sha256": sha(data), "header": fields,
            "config_data_offset": off, "config_data_bytes": length, "config_data_sha256": sha(config)}, data, config


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("frozen", "regen", "routed-dcp", "build-script", "vivado-log", "out"):
        ap.add_argument("--" + a, required=True)
    args = ap.parse_args()
    frozen, fdata, fconfig = parse(args.frozen)
    regen, rdata, rconfig = parse(args.regen)
    differing = [i for i, (a, b) in enumerate(zip(fdata, rdata)) if a != b]
    same_length = len(fdata) == len(rdata)
    dcp = Path(args.routed_dcp).read_bytes()
    log = Path(args.vivado_log).read_text()
    result = {
        "schema": "req_1126.copies.checkpoint_verify/1", "requirement": "C1.1",
        "frozen_bitstream": frozen, "regenerated_bitstream": regen,
        "routed_checkpoint": {"path": str(args.routed_dcp), "bytes": len(dcp), "sha256": sha(dcp)},
        "build_script": {"path": str(args.build_script), "sha256": sha(Path(args.build_script).read_bytes()),
                         "sha256_in_requirement": BUILD_SCRIPT_SHA},
        "frozen_sha256_in_requirement": FROZEN_SHA,
        "config_data_identical": fconfig == rconfig,
        "files_same_length": same_length,
        "file_differences": {"count": len(differing) + abs(len(fdata) - len(rdata)),
                             "first_offset": differing[0] if differing else None,
                             "last_offset": differing[-1] if differing else None,
                             "all_before_config_data": bool(differing) and differing[-1] < frozen["config_data_offset"]},
        "header_fields_differ": sorted(k for k in frozen["header"] if frozen["header"].get(k) != regen["header"].get(k)),
        "vivado_log_lines": [l for l in log.splitlines() if l.startswith("C1 ") or "write_bitstream completed" in l],
    }
    result["verdict"] = bool(result["config_data_identical"] and frozen["file_sha256"] == FROZEN_SHA
                             and result["build_script"]["sha256"] == BUILD_SCRIPT_SHA)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: result[k] for k in ("config_data_identical", "files_same_length", "file_differences",
                                            "header_fields_differ", "verdict")}, indent=1))
    print("config data: frozen %s  regen %s" % (frozen["config_data_sha256"], regen["config_data_sha256"]))
    return 0 if result["verdict"] else 1


if __name__ == "__main__":
    sys.exit(main())
