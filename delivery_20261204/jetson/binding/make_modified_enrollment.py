#!/usr/bin/env python3
"""J1 `modified`: a copy of an enrollment.json whose ecc_hex differs in exactly one byte.

  python3 make_modified_enrollment.py enrollment.json enrollment_modified.json

The first byte of ecc_hex is XORed with 0x01. Every other field, tag_hex included, stays as it is,
so the deployment service either fails to reconstruct the word or recomputes another root: either
way the tag does not match and the unlock fails. The output file must not exist yet."""
import json
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 3:
        sys.stderr.write(__doc__)
        return 2
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if dst.exists():
        sys.stderr.write("refusing to overwrite %s\n" % dst)
        return 2
    obj = json.loads(src.read_text())
    ecc = bytearray(bytes.fromhex(obj["ecc_hex"]))
    old = ecc[0]
    ecc[0] ^= 0x01
    out = dict(obj)
    out["ecc_hex"] = bytes(ecc).hex()
    if out == obj:
        raise SystemExit("nothing changed")
    text = json.dumps(out, indent=2, sort_keys=True) + "\n"
    json.loads(text)
    dst.write_text(text)
    print(json.dumps({"written": str(dst), "changed_field": "ecc_hex", "byte_index": 0,
                      "before": "%02x" % old, "after": "%02x" % ecc[0],
                      "other_fields_unchanged": all(out[k] == obj[k] for k in obj if k != "ecc_hex")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
