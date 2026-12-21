#!/usr/bin/env python3
"""Checks a req_1126 delivery directory against the requirement's layout and its own tables.

  python verify_delivery.py <delivery_dir> [--make-sha] [--sha] [--c1-delivery <dir holding C1>]

Every file of the layout that is present is checked (format, hash, completeness). A file that is
absent is reported as absent and is not an error by itself, but a requirement whose status in
requirements_status.json is "done" must have its files. Also checked: the bitstream allow-list in
module_core.py, in zybo_board.py and in req1126_board.py must equal the frozen bitstream plus the
copies of copies/build/copies.json; the SHA-256 recorded after Z3 must be those of the files; and
no output may hold a key, a passphrase or a root value.

--make-sha writes SHA256SUMS.txt (every file of the delivery except itself, paths relative to the
delivery directory); --sha runs `sha256sum -c SHA256SUMS.txt` inside it. Exit status 0 when no
check fails. Nothing here analyses PUF data.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

FROZEN_BIT = "224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd"
FROZEN_CONFIG = "40d3278c02a49e490fe68d6e2d551dc6e1c33e46d0d909bd494d469541d7f83c"
RESEARCH = "a057df2c6136e72ed9ae10be55dbcbc2ab12f8a16f15d656e7bc1e17c488c1c5"
K_FILE, K_RAW = "00ca5b2ec93521515a05cf88e430c81f2290b826a431fbc7bbe237239a93b2b6", \
    "6743daa679eaf86c3cba25c028728774bcf4a80f214b17d9b9e2e31cec55acd5"
X_FILE = "def29c4141c2760ffcf5ef7ab850f53080de4fd4f2229d6208dc156acd88eace"
BINDING_SCRIPT = "1400462275b460322506f38fa624670319c6b0b268a4eded65baebcf7b616ae5"
IDS = ["C1", "C2", "C3", "Z1", "Z2", "Z3", "Z4", "Z5", "Z6", "Z7", "J1", "J2"]
STATUSES = ("done", "partial", "blocked", "not_started")
PUBLIC_ENROLLMENT = {"device_id", "lanes", "m", "t", "ecc_hex", "seed_hex", "challenges_sha256", "tag_hex"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def config_data(path):
    data = Path(path).read_bytes()
    off = 2 + int.from_bytes(data[:2], "big") + 2
    while True:
        key, off = data[off:off + 1], off + 1
        if key == b"e":
            length = int.from_bytes(data[off:off + 4], "big")
            return data[off + 4:off + 4 + length]
        off += 2 + int.from_bytes(data[off:off + 2], "big")


def allow_list_of(text):
    """The SHA-256 values of the bitstream allow-list (ALLOWED_BITSTREAMS or COPIES) in a Python source.
    BIT_SHA, the frozen bitstream, is a constant in module_core.py and zybo_board.py."""
    m = re.search(r"^(ALLOWED_BITSTREAMS|COPIES) = \{(.*?)^\}", text, re.S | re.M)
    if not m:
        return []
    values = re.findall(r"[0-9a-f]{64}", m.group(2))
    return sorted(values + ([FROZEN_BIT] if "BIT_SHA" in m.group(2) else []))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("delivery", type=Path)
    ap.add_argument("--make-sha", action="store_true")
    ap.add_argument("--sha", action="store_true")
    ap.add_argument("--c1-delivery", type=Path, default=None,
                    help="the delivery directory that holds part C1 (copies/build/copies.json) when this delivery "
                         "is a later batch that only uses the copies")
    args = ap.parse_args()
    root = args.delivery.resolve()
    # part C1 lives in this delivery, or in the delivery named by --c1-delivery when this batch only uses the
    # copies (the bitstreams, their tables and the checkpoint verification are checked where they were delivered)
    c1_root = (args.c1_delivery.resolve() if args.c1_delivery else root)
    checks = []

    def check(name, ok, detail=None):
        """ok=True/False is a result; ok=None means the item is absent (see requirements_status.json)."""
        checks.append({"check": name, "ok": None if ok is None else bool(ok), "detail": detail})


    def present(rel):
        p = root / rel
        return p if p.exists() else None

    def load(rel):
        return np.load(str(root / rel), allow_pickle=False)

    def is_lanes(rel, shape):
        p = present(rel)
        if not p:
            return None
        a = load(rel)
        return a.dtype == np.int8 and tuple(a.shape) == tuple(shape) and bool(np.isin(a, [0, 1]).all())

    # ---- JSON and the status file
    bad = []
    jsons = sorted(p for p in root.rglob("*.json"))
    for p in jsons:
        try:
            json.loads(p.read_text())
        except ValueError as exc:
            bad.append("%s: %s" % (p.relative_to(root), exc))
    check("all JSON files parse", not bad, {"files": len(jsons), "bad": bad})
    status = json.loads((root / "requirements_status.json").read_text())
    entries = status.get("requirements", status)

    check("requirements_status.json lists C1-C3, Z1-Z7, J1-J2 with done/partial/blocked/not_started and a note",
          all(i in entries and entries[i].get("status") in STATUSES and entries[i].get("note") for i in IDS)
          and sorted(entries) == sorted(IDS), {"ids": sorted(entries)})

    # ---- frozen inputs
    frozen = "zybo/module/frozen/system_wrapper_apuf_ff_20260917.bit"
    k = load("zybo/module/challenges_K.npy")
    check("frozen inputs: bitstream file and configuration data, research firmware, K",
          present(frozen) and sha256(root / frozen) == FROZEN_BIT
          and hashlib.sha256(config_data(root / frozen)).hexdigest() == FROZEN_CONFIG
          and sha256(root / "zybo/module/frozen/puf_server.py") == RESEARCH
          and sha256(root / "zybo/module/challenges_K.npy") == K_FILE
          and hashlib.sha256(np.ascontiguousarray(k).tobytes()).hexdigest() == K_RAW and k.shape == (4096, 64))
    check("challenge set X (zybo/module/challenges.npy)", sha256(root / "zybo/module/challenges.npy") == X_FILE)

    # ---- C1: the registry, the copies, the tables, the allow-lists
    reg_p = c1_root / "copies/build/copies.json"
    if reg_p.exists():
        reg = json.loads(reg_p.read_text())
        names, shas, problems = [], [], []
        for name, c in sorted(reg["copies"].items()):
            names.append(name)
            bit = c1_root / "copies/build" / c["bitstream"]["file"]
            if not bit.exists() or sha256(bit) != c["bitstream"]["sha256"] or \
                    hashlib.sha256(config_data(bit)).hexdigest() != c["bitstream"]["config_data_sha256"]:
                problems.append("%s: bitstream" % name)
            shas.append(c["bitstream"]["sha256"])
            dcp = c1_root / "copies/build" / c["routed_checkpoint"]["file"]
            if not dcp.exists() or sha256(dcp) != c["routed_checkpoint"]["sha256"]:
                problems.append("%s: routed checkpoint" % name)
            log = (c1_root / "copies/build" / c["build_log"]).read_text()
            if "VERIFY PASS" not in log or not all(c["build_checks"].values()):
                problems.append("%s: build log" % name)
            for rel in [c["unit_location_table"]] + c["routing_tables"] + c["delay_tables"] + \
                    [reg["original"]["unit_location_table"]] + reg["original"]["routing_tables"] + reg["original"]["delay_tables"]:
                if not (c1_root / "copies/build" / rel).exists():
                    problems.append(rel)
        for rel in ("checkpoint/checkpoint_verify.json", "offsets/offset_scan.json", "offsets/build_scan.json",
                    "tables/comparison.json", "scripts/build_copy.tcl", "scripts/extract_tables.tcl", "scripts/compare_tables.py"):
            if not (c1_root / "copies/build" / rel).exists():
                problems.append(rel)
        cv = json.loads((c1_root / "copies/build/checkpoint/checkpoint_verify.json").read_text())
        if not cv["verdict"]:
            problems.append("checkpoint verification")
        scan = json.loads((c1_root / "copies/build/offsets/build_scan.json").read_text())
        legal = set(o["dY"] for o in scan["legal_offsets"])
        comp = json.loads((c1_root / "copies/build/tables/comparison.json").read_text())
        for name, c in reg["copies"].items():
            if c["offset"]["dY"] not in legal or c["offset"]["dX"] != 0:
                problems.append("%s: offset not in the scan's legal set" % name)
            if name not in comp["copies"] or any(comp["copies"][name]["tables"][t]["mismatches"] for t in ("cells", "nets", "nodes", "tiles")):
                problems.append("%s: not an exact translation of cells, nets, nodes and tiles" % name)
        check("C1%s: registry, bitstreams (file and configuration data), checkpoints, build logs, tables, checkpoint "
              "verification, scan; each copy an exact translation of cells/nets/nodes/tiles"
              % ("" if c1_root == root else " (in %s)" % c1_root.name), not problems, problems)
        expected = sorted([FROZEN_BIT] + shas)
        core = allow_list_of((root / "zybo/module/module_core.py").read_text())
        board = allow_list_of((root / "zybo/tools/zybo_board.py").read_text())
        runner = allow_list_of((root / "zybo/tools/req1126_board.py").read_text())
        check("bitstream allow-list identical in module_core.py, zybo_board.py, req1126_board.py and the registry",
              core == board == expected and runner == sorted(shas),
              {"module_core": len(core), "zybo_board": len(board), "req1126_board": len(runner), "registry": 1 + len(shas)})
        if c1_root != root and (root / "copies/reads/meta.json").exists():
            # the bitstreams this batch actually loaded must be those of the registry: C2 records their SHA-256
            used = dict((n, c["bitstream_sha256"]) for n, c in
                        json.loads((root / "copies/reads/meta.json").read_text())["copies"].items())
            check("C2: the copies read in this batch are the C1 bitstreams of %s (SHA-256 of the whole files)"
                  % c1_root.name, used == dict((n, c["bitstream"]["sha256"]) for n, c in reg["copies"].items()), used)
    else:
        names = []
        check("C1: copies/build/copies.json", None, "absent")

    # ---- Z3: hashes after the modifications, tests
    z3 = present("zybo/module/sha256_after_z3.json")
    if z3:
        rec = json.loads(z3.read_text())
        wrong = [n for n, e in rec["modified"].items() if sha256(root / "zybo/module" / n) != e["after"]]
        wrong += [n for n, h in rec["unchanged"].items() if sha256(root / "zybo/module" / n) != h]
        tlog = root / "logs/module/tests_on_pc.txt"
        ran = re.search(r"^Ran (\d+) tests", tlog.read_text(), re.M) if tlog.exists() else None
        ok = tlog.exists() and tlog.read_text().rstrip().endswith("OK") and ran is not None
        check("Z3: recorded SHA-256 equal the module files; PC test log ends with OK", not wrong and ok,
              {"wrong": wrong, "pc_tests": int(ran.group(1)) if ran else None})
    else:
        check("Z3: sha256_after_z3.json", None, "absent")

    # ---- C2
    reads = present("copies/reads/meta.json")
    if reads:
        meta = json.loads(reads.read_text())

        def expected_shape(g):
            return [g["repeats"], 4096, 4] if g["challenges"] == 4096 else [g["challenges"], 4]   # X x 1: (N, 4)

        bad = [g["label"] for g in meta["groups"]
               if not is_lanes("copies/" + g["array_file"], expected_shape(g))
               or sha256(root / "copies" / g["array_file"]) != g["array_sha256"]]
        want = {"frozen_K"} | set(sum([[n + "_K", n + "_X"] for n in names], []))
        labels = [g["label"] for g in meta["groups"]]
        check("C2: %s read in one boot; int8 arrays of the required shapes; recorded SHA-256" % sorted(want),
              not bad and sorted(labels) == sorted(want) and meta["same_boot_for_all_groups"] and meta["families"] == ["apuf_lanes"],
              {"groups": labels, "bad": bad})
    else:
        check("C2: copies/reads/meta.json", None, "absent")

    # ---- enrollments (C3, Z4) and calibration (Z5)
    for rel, device in (("copies/enrollment_copy1.json", "210251A08870-copy1"), ("zybo/module/enrollment_210251A08870.json", "210251A08870")):
        p = present(rel)
        if p:
            obj = json.loads(p.read_text())
            check("%s: public fields only, lanes [0,1,2,3], t 64, m 13, device %s" % (rel, device),
                  set(obj) == PUBLIC_ENROLLMENT and obj["device_id"] == device and obj["lanes"] == [0, 1, 2, 3]
                  and obj["t"] == 64 and obj["m"] == 13 and obj["challenges_sha256"] == K_RAW
                  and HEX64.match(obj["tag_hex"]) is not None and len(obj["seed_hex"]) == 1088)
        else:
            check(rel, None, "absent")
    cal = present("zybo/module/calibration.json")
    if cal:
        obj = json.loads(cal.read_text())
        worst = obj["t_fix"]["max_request_to_ku_s"]
        import math
        t_fix = math.ceil(worst * 1.2 / 0.1 - 1e-9) * 0.1
        check("Z5 calibration: kdf_s >= 1.0 s in every trial; T_fix = 1.2 x max of 20 unlocks rounded up to 0.1 s",
              obj["c"] >= 1 and min(obj["kdf_s"]) >= 1.0 and len(obj["t_fix"]["unlock_trials"]) == 20
              and abs(obj["t_fix"]["t_fix_s"] - t_fix) < 1e-9 and obj["t_fix"]["iterations"] == obj["c"],
              {"c": obj["c"], "min_kdf_s": obj["min_kdf_s"], "t_fix_s": obj["t_fix"]["t_fix_s"]})
    else:
        check("Z5: calibration.json", None, "absent")

    # ---- Z1
    b = present("zybo/boards.json")
    if b:
        obj = json.loads(b.read_text())
        board = obj["boards"][0]
        complete = bool(board.get("device_dna")) and bool(board.get("printed_label"))
        check("Z1 boards.json: serial and MAC present", board["serial"] == "210251A08870" and bool(board.get("eth0_mac")))
        check("Z1 boards.json: Device DNA and printed label",
              True if complete else (False if entries.get("Z1", {}).get("status") == "done" else None),
              {"device_dna": board.get("device_dna"), "printed_label": board.get("printed_label"),
               "status": entries.get("Z1", {}).get("status")})

    # ---- Z2
    for family in ("apuf_lanes", "ff_lanes"):
        rel = "zybo/power_cycle/210251A08870_room_%s.npy" % family
        if present(rel):
            check("Z2 %s: int8 (40, 4096, 4)" % family, is_lanes(rel, (40, 4096, 4)) is True)

    # ---- Z6
    t = present("zybo/timing/unlock_timing_210251A08870.json")
    if t:
        obj = json.loads(t.read_text())
        g1, g2 = obj["groups"]["1_measure_on"], obj["groups"]["2_measure_off"]
        check("Z6: 20 measured unlocks with step timings, 20 derives, 20 successful and 20 failed unlocks without timing",
              len(g1["unlocks"]) == 20 and all("timing" in u["reply"] and u["reply"]["success"] is True for u in g1["unlocks"])
              and len(g1["derives"]) == 20 and len(g2["successful"]) == 20 and len(g2["failed"]) == 20
              and all("timing" not in u["reply"] for u in g2["successful"] + g2["failed"])
              and all(u["reply"]["error"] == "reconstruction" for u in g2["failed"])
              and set(g2["overrun"].values()) == {0},
              {"overrun": g2["overrun"], "c": obj["c"], "t_fix_s": obj["t_fix_s"]})

    # ---- Z7
    c = present("zybo/interface/closure_210251A08870.json")
    if c:
        obj = json.loads(c.read_text())
        check("Z7: 100 research commands all rejected, challenges counted, one unlock afterwards still works",
              obj["commands_sent"] == 100 and obj["commands_rejected"] == 100 and obj["all_rejected"]
              and obj["challenges_total"] == sum(obj["challenges_per_command"]) and obj["challenges_total"] > 0
              and obj["unlock_after"]["success"] is True and obj["puf_reads_by_rejected_commands"] == 0,
              {"challenges_total": obj["challenges_total"]})

    # ---- J1
    cfgs = {n: present("jetson/binding/%s.json" % n) for n in ("owner", "modified", "other", "moved")}
    if all(cfgs.values()):
        ports = dict((n, json.loads(p.read_text())["command"][-1]) for n, p in cfgs.items())
        check("J1: four module configs (owner/modified on 3041/3043 with the frozen enrollment, other/moved on copy 1)",
              ports == {"owner": "3041", "modified": "3043", "other": "3041", "moved": "3043"}
              and json.loads(cfgs["other"].read_text())["device_id"] == "210251A08870-copy1")
    bind = present("jetson/binding/root_module_binding_qwen3_orin.json")
    check("J1: binding test output", None if not bind else True, None if bind else "absent")
    results = sorted((root / "jetson/results").glob("cold_tier_cost_qwen3_orin_2048_run*.json")) if (root / "jetson/results").exists() else []
    env_files = sorted(p.name for p in (root / "jetson/env").glob("*")) if (root / "jetson/env").exists() else []
    check("J2: three cold-tier outputs and before/after records",
          (len(results) == 3 and bool(env_files)) if results else None, {"results": len(results), "env": env_files})

    # ---- no key, passphrase or root value in any output
    leaks = []
    for p in jsons + sorted(root.rglob("*.log")) + sorted(root.rglob("*.txt")) + sorted(root.rglob("*.out")):
        if "zybo/module/test_" in str(p) or "/tools/" in str(p) or p.name == "SHA256SUMS.txt":
            continue
        text = p.read_text(errors="replace")
        for m in re.finditer(r'"(key_hex|passphrase_hex|root_hex|k_u_hex|ku_hex|r_hex)"\s*:\s*"([0-9a-fA-F]{8,})"', text):
            leaks.append("%s: %s" % (p.relative_to(root), m.group(1)))
    check("no key, passphrase or root value in any delivered output", not leaks, leaks[:10])

    # ---- a requirement marked done must have its files
    done_missing = []
    need = {"C1": ["copies/build/copies.json", "copies/build/tables/comparison.json"],
            "C2": ["copies/reads/meta.json"] + sum([["copies/reads/%s_K_apuf_lanes.npy" % n, "copies/reads/%s_X_apuf_lanes.npy" % n] for n in names], []),
            "C3": ["copies/enrollment_copy1.json"], "Z1": ["zybo/boards.json"], "Z2": ["zybo/power_cycle/210251A08870_room_meta.json"],
            "Z3": ["zybo/module/sha256_after_z3.json", "logs/module/tests_on_board.txt"],
            "Z4": ["zybo/module/enrollment_210251A08870.json"], "Z5": ["zybo/module/calibration.json"],
            "Z6": ["zybo/timing/unlock_timing_210251A08870.json"], "Z7": ["zybo/interface/closure_210251A08870.json"],
            "J1": ["jetson/binding/root_module_binding_qwen3_orin.json"], "J2": []}
    for i in IDS:
        if entries.get(i, {}).get("status") == "done":
            base = c1_root if i == "C1" else root          # C1's files may live in the other delivery
            done_missing += ["%s: %s" % (i, rel) for rel in need[i] if not (base / rel).exists()]
    check("every requirement marked done has its files", not done_missing, done_missing)

    # ---- SHA256SUMS.txt
    if args.make_sha:
        files = sorted(p for p in root.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt" and ".git" not in p.parts)
        (root / "SHA256SUMS.txt").write_text("".join("%s  %s\n" % (sha256(p), p.relative_to(root).as_posix()) for p in files))
    if args.sha:
        proc = subprocess.run(["sha256sum", "-c", "SHA256SUMS.txt"], cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        listed = [l.split("  ", 1)[1] for l in (root / "SHA256SUMS.txt").read_text().splitlines()] if (root / "SHA256SUMS.txt").exists() else []
        on_disk = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt")
        check("sha256sum -c SHA256SUMS.txt passes and lists every file of the delivery",
              proc.returncode == 0 and sorted(listed) == on_disk, {"files": len(listed), "not_listed": sorted(set(on_disk) - set(listed))[:10]})

    for c in checks:
        state = "ABSENT" if c["ok"] is None else "PASS" if c["ok"] else "FAIL"
        print("%s  %s%s" % (state, c["check"],
                            "" if c["ok"] is not False or c["detail"] is None else "   <- %s" % (json.dumps(c["detail"], ensure_ascii=False)[:300])))
    ok = all(c["ok"] is not False for c in checks)
    print(json.dumps({"ok": ok, "failed": [c["check"] for c in checks if c["ok"] is False],
                      "absent": [c["check"] for c in checks if c["ok"] is None]}, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
