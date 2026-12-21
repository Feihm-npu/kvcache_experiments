#!/usr/bin/env python3
"""Writes zybo/module/sha256_after_z3.json: the SHA-256 of the root-module files after the Z3 modifications
(req_1126), next to the values they had before ("frozen inputs" of the requirement).

  python3 record_module_sha256.py --delivery <delivery> --tests-log logs/module/tests_on_pc.txt \
      [--c1-delivery <delivery that holds copies/build/copies.json>] [--board-tests-log logs/module/tests_on_board.txt]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

BEFORE = {
    "module_core.py": "4930783dbb6a0a4cb5c43dc2521cb763d33c3ec9128c484b5e70645b5fc9995b",
    "module_serve.py": "955b0f39873cca943a1a414c58589c8fced469d54e574b04be46a2a76c8b837b",
    "module_enroll.py": "21bcbe5085228e023e2a9af14559e3d47b1288f300d9192a19679358fe4d4f4c",
    "module_client.py": "550bb0d6f62680fc673e3e3cea2d50f386be72c4542ee2ac38b33c587df3534a",
    "module_calibrate.py": "c40b53930d878be499886a4e4596bf6b4d337f3f09fd19a1e739136ad6e6dd26",
    "test_module.py": "596661a85b7b271655db522b7bb250bff262c40dc49eb191d6130c6aa37d944f",   # delivery_20261124_zybo (not a frozen input of the requirement)
}
FROZEN = {"frozen/puf_server.py": "a057df2c6136e72ed9ae10be55dbcbc2ab12f8a16f15d656e7bc1e17c488c1c5",
          "frozen/system_wrapper_apuf_ff_20260917.bit": "224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd",
          "challenges_K.npy": "00ca5b2ec93521515a05cf88e430c81f2290b826a431fbc7bbe237239a93b2b6",
          "challenges.npy": "def29c4141c2760ffcf5ef7ab850f53080de4fd4f2229d6208dc156acd88eace"}
CHANGES = {
    "module_core.py": "Z3.5 bitstream allow-list (frozen bitstream and the C1 copies) in check_bitstream() and MmioSource; docstring",
    "module_serve.py": ("Z3.1 full path on failure (w' in place of w, random value in place of r, c KDF iterations); "
                        "Z3.2 --t-fix and the overrun counter; Z3.3 --measure (default off) and a log without timings; "
                        "Z3.5 allow-list before anything else; PUF reads counted per request in the log"),
    "module_enroll.py": "Z3.5 allow-list check before the privilege check; bitstream name in the start record",
    "module_calibrate.py": "Z5 part 2: T_fix from 20 measured unlocks of the deployment image; calibration.json schema req_1126.zybo.calibration/1",
    "test_module.py": ("32 existing tests (two adapted to the timing-free default) + 14 new: full path on failure, "
                       "no timing without --measure, allow-list refusal, fixed reply time, overrun, calibration of T_fix, "
                       "the copy's file hash in the allow-list"),
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--delivery", type=Path, required=True)
    ap.add_argument("--tests-log", type=Path, default=None)
    ap.add_argument("--board-tests", default=None,
                    help="free text for tests_board.status when there is no board test log (e.g. why it is pending)")
    ap.add_argument("--board-tests-log", type=Path, default=None, help="logs/module/tests_on_board.txt of this delivery")
    ap.add_argument("--c1-delivery", type=Path, default=None,
                    help="the delivery that holds copies/build/copies.json when --delivery is a later batch")
    args = ap.parse_args()
    m = args.delivery / "zybo" / "module"
    modified = {}
    for name in sorted(CHANGES):
        now = sha(m / name)
        entry = {"after": now, "changes": CHANGES[name]}
        if name in BEFORE:
            entry["before"] = BEFORE[name]
        entry["status"] = "modified" if entry.get("before", now) != now else "unchanged"
        modified[name] = entry
    unchanged = dict((k, sha(m / k)) for k in FROZEN)
    assert unchanged == FROZEN, "a frozen input changed: %r" % unchanged
    core_text = (m / "module_core.py").read_text()
    c1_delivery = (args.c1_delivery or args.delivery).resolve()
    registry = json.loads((c1_delivery / "copies/build/copies.json").read_text())
    allow = {"224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd": "frozen system_wrapper_apuf_ff_20260917.bit"}
    for name in sorted(registry["copies"]):
        c = registry["copies"][name]
        allow[c["bitstream"]["sha256"]] = "%s (C1, offset dX=+0 dY=%+d)" % (name, c["offset"]["dY"])
    def log_summary(path):
        lines = [l for l in path.read_text().splitlines() if l.startswith("Ran ") or l in ("OK",) or l.startswith("FAILED")]
        return {"log": str(path.resolve().relative_to(args.delivery.resolve())), "summary": lines[-2:]}

    tests = log_summary(args.tests_log) if args.tests_log and args.tests_log.exists() else None
    import os                                # the directory that holds C1, as a path from this delivery
    c1_source = Path(os.path.relpath(c1_delivery, args.delivery.resolve())).as_posix() + "/copies/build/copies.json (C1)"
    board = (dict(log_summary(args.board_tests_log), status="done on board 1") if args.board_tests_log
             and args.board_tests_log.exists() else {"status": args.board_tests})
    rec = {
        "schema": "req_1126.zybo.module_sha256/1", "requirement": "Z3",
        "note": ("SHA-256 after the Z3 modifications. The allow-list holds the SHA-256 of the whole .bit files of the "
                 "frozen bitstream and of C1 copy1 (C1 was finished before these hashes were taken). Frozen inputs "
                 "are unchanged. module_client.py, research_frames.py and the frozen research firmware were not modified."),
        "modified": modified,
        "unchanged": dict(unchanged, **{"research_frames.py": sha(m / "research_frames.py")}),
        "bitstream_allow_list": allow,
        "bitstream_allow_list_matches_module_core": all(('"%s"' % sha) in core_text for sha in allow),
        "bitstream_allow_list_source": c1_source,
        "tests_pc": dict(tests or {}, command="python3 -m unittest -v test_module  (cwd zybo/module, PYTHONDONTWRITEBYTECODE=1)"),
        "tests_board": board,
    }
    (m / "sha256_after_z3.json").write_text(json.dumps(rec, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v["after"] for k, v in modified.items()}, indent=1))
    print("tests:", rec["tests_pc"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
