#!/usr/bin/env python3
"""Host-side runner of the board-1 steps of req_1126: Z3 tests on the board, Z4, Z5, C2, C3.

  python req1126_board.py --out <delivery> check
  python req1126_board.py --out <delivery> prep
  python req1126_board.py --out <delivery> z4 --yes          # formal enrollment of board 1 (once)
  python req1126_board.py --out <delivery> z5                # calibration: c and T_fix
  python req1126_board.py --out <delivery> c2                # same-boot reads: frozen, every copy (K and X), frozen again
  python req1126_board.py --out <delivery> c3 --yes          # enrollment of copy 1 (once)
  python req1126_board.py --out <delivery> seal              # the enrollment image leaves the board
  python req1126_board.py --out <delivery> all --yes         # check, prep, z4, z5, c2, c3, seal in this order

The order follows the requirement: C1 is finished, so the copies are in Z3's allow-list and the
final SHA-256 of the firmware is recorded; then Z4 (formal enrollment, once), Z5 (c, T_fix), C2
(same boot: frozen K x9, copy1 K x9 and X x1, frozen reloaded), C3 (enrollment of copy 1). The
last step removes module_enroll.py from the board and leaves the board with the frozen bitstream
loaded and the research service running on it. Z2, Z6, Z7 need a person for true power cycles
and are not part of this runner.

The copies and their SHA-256 are the COPIES table below (delivery_20261204/copies/build).

Nothing here is a power cycle. Every step writes its complete terminal output under
<delivery>/logs/boards/<step>/ (every SSH command with its argv, output and duration) and a
run_status.json; a step that fails leaves what it produced in place and stops.

Before `prep`: board 1 powered on and reachable (the PC answers DHCP on the board link, or the
board owns a static address), the frozen research firmware and bitstream at their 0917 paths on
the board, and nothing else using the research port or the PL.
"""
import argparse
import hashlib
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from host_common import Remote, ssh_ok, utc, write_json  # noqa: E402

# replaced by tests: how the board is reached and how a request is sent to a deployment service
REMOTE_FACTORY = Remote
CLIENT = None

REMOTE_DIR = "/home/xilinx/puf/req1126_20261204"
FROZEN_RESEARCH = "/home/xilinx/puf/puf_server_apuf_ff_20260917.py"
FROZEN_BIT = "/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit"
OLD_DIR = "/home/xilinx/puf/req1120_20261124"                  # the previous batch's directory on the board
BOARD_PY = ["sudo", "-n", "env", "PYTHONPATH=/home/xilinx/.local/lib/python3.6/site-packages",
            "PYTHONDONTWRITEBYTECODE=1", "python3"]
SERIAL = "210251A08870"
LANES, T = "0,1,2,3", 64
FROZEN_SHA = "224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd"
# the same-layout copies of part C1: name -> (SHA-256 of copies/build/<name>/<name>.bit, dY); dX is 0 for all
COPIES = {
    "copy1": ("44400f5ffb620c4cbf1abe43be44004fd64ff08cc542f91bca097330011ec0c8", +50),
    "copy2": ("4f84219312927ca591af72de85a0f6e1f12ba22bc1ee4a65e2374eb349bcbbb5", -15),
    "copy3": ("84c1c4a6f79a76e076413fdb33c46694cf6bdbe4c6fe132d93053e82aa8b5ab6", +60),
}
COPY1_SHA = COPIES["copy1"][0]                        # the copy of C3 and J1
RESEARCH_SHA = "a057df2c6136e72ed9ae10be55dbcbc2ab12f8a16f15d656e7bc1e17c488c1c5"
K_FILE_SHA = "00ca5b2ec93521515a05cf88e430c81f2290b826a431fbc7bbe237239a93b2b6"
K_RAW_SHA = "6743daa679eaf86c3cba25c028728774bcf4a80f214b17d9b9e2e31cec55acd5"
X_FILE_SHA = "def29c4141c2760ffcf5ef7ab850f53080de4fd4f2229d6208dc156acd88eace"   # of challenges.npy
X_RAW_SHA = "3c66523a7df30edbab19526a020288c6a6872e4e5af4d8175b4275a4c55b925f"   # of the array bytes (what zybo_board.py records)
PORTS = (":3040 ", ":3041 ", ":3043 ", ":3049 ")
STEPS = ("check", "prep", "z4", "z5", "c2", "c3", "seal")
MODULE_FILES = ("module_core.py", "module_serve.py", "module_enroll.py", "module_calibrate.py",
                "module_client.py", "research_frames.py", "test_module.py", "challenges_K.npy")
FROZEN_FILES = ("puf_server.py", "system_wrapper_apuf_ff_20260917.bit")
K_REMOTE, X_REMOTE = REMOTE_DIR + "/module/challenges_K.npy", REMOTE_DIR + "/challenges.npy"
COPY1_REMOTE = REMOTE_DIR + "/copy1.bit"


def copy_remote(name):
    return REMOTE_DIR + "/%s.bit" % name


def offset_text(name):
    return {"dX": 0, "dY": COPIES[name][1]}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- board services
# a service always runs as "<python> <image> ..."; a shell that only mentions an image is left alone
PL_USERS = ('for p in /proc/[0-9]*; do c=$(tr "\\0" " " < "$p/cmdline" 2>/dev/null); '
            'f=${c%% *}; case "${f##*/}" in python|python3|python3.*) ;; *) continue ;; esac; '
            'case "$c" in *module_serve.py*|*puf_server_apuf_ff_20260917.py*|*module_enroll.py*|'
            '*module_calibrate.py*) echo "${p#/proc/} $c";; esac; done')


def pl_users(remote):
    return [l.strip() for l in remote.shell(PL_USERS).stdout.splitlines() if l.strip()]


def listeners(remote):
    return [l for l in remote.get(["ss", "-ltn"]).splitlines() if any(p in l for p in PORTS)]


def stop_pl_users(remote, timeout=40.0):
    """Stops every research or deployment service on the board (TERM, then KILL) and waits for the ports."""
    end = time.monotonic() + timeout
    signalled = False
    while True:
        users, ports = pl_users(remote), listeners(remote)
        if not users and not ports:
            return
        if users:
            remote.run(["sudo", "-n", "kill"] + (["-KILL"] if signalled else ["-TERM"]) + [u.split()[0] for u in users],
                       check=False)
            signalled = True
        if time.monotonic() > end:
            raise RuntimeError("services still on the PL after %d s: %r %r" % (timeout, users, ports))
        time.sleep(1.0)


def start_research(remote, bit, log_name):
    """Starts the frozen research service WITH PL programming from `bit` (frozen bitstream or copy1)."""
    inner = ("nohup setsid python3 %s --bit %s --port 3040 --base 0x40000000 "
             ">>%s/logs/%s 2>&1 </dev/null &" % (FROZEN_RESEARCH, bit, REMOTE_DIR, log_name))
    remote.shell(shlex.join(["sudo", "-n", "sh", "-c", inner]))
    end = time.monotonic() + 90
    while time.monotonic() < end:
        if ":3040 " in remote.get(["ss", "-ltn"]):
            time.sleep(0.5)
            return
        time.sleep(0.5)
    raise RuntimeError("the research service did not start from %s" % bit)


def snapshot(remote, bit=FROZEN_BIT):
    return json.loads(remote.get(["python3", REMOTE_DIR + "/zybo_board.py", "snapshot", "--bit", bit]))


def service_ok(snap, bit, sha):
    procs = snap["research_processes"]
    return bool(snap["fpga_manager_state"] == "operating" and len(procs) == 1 and bit in procs[0]["argv"]
                and "--no-program" not in procs[0]["argv"] and snap["bitstream_sha256"] == sha
                and snap["research_firmware_sha256"] == RESEARCH_SHA)


def research_on(remote, bit, sha, tag):
    stop_pl_users(remote)
    start_research(remote, bit, "research_%s.log" % tag)
    snap = snapshot(remote, bit)
    if not service_ok(snap, bit, sha):
        raise RuntimeError("the research service does not run on %s: %s" % (
            bit, json.dumps({k: snap.get(k) for k in ("fpga_manager_state", "bitstream_sha256", "research_processes",
                                                       "boot_id")})))
    return snap


def board_python(remote, script, *args, **kw):
    """Runs one of the module images on the board as root with xilinx's site-packages (bchlib)."""
    return remote.shell(shlex.join(BOARD_PY + [REMOTE_DIR + "/module/" + script] + [str(a) for a in args]), **kw)


def fetch(remote, name, work):
    """Copies REMOTE_DIR/out/<name> from the board into work/<name>; returns the directory."""
    incoming = work / ".incoming"
    if incoming.exists():
        shutil.rmtree(incoming)
    got = remote.get_dir(REMOTE_DIR + "/out/" + name, incoming)
    dest = work / name
    if dest.exists():
        shutil.rmtree(dest)
    got.replace(dest)
    shutil.rmtree(incoming, ignore_errors=True)
    return dest


def client_from_host(args, ctx, port, request):
    """One request to the board's deployment service from the PC: module_client.py reads stdin, so the
    request (a throw-away passphrase) is never in an argv, a file or a log. Returns the reply dict."""
    proc = subprocess.run([sys.executable, str(ctx["module"] / "module_client.py"), "--host",
                           args.board_host.split("@")[-1], "--port", str(port)], input=(request + "\n").encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    if proc.returncode != 0:
        raise RuntimeError("module_client could not talk to the service on port %d: %s" % (
            port, proc.stderr.decode("utf-8", "replace").strip()))
    return json.loads(proc.stdout.decode().split("\n", 1)[0])


# ---------------------------------------------------------------- steps
def step_check(args, ctx):
    """Everything the later steps need, tested without touching the board's state."""
    report = {"utc": utc(), "board_host": args.board_host, "ok": False}
    try:
        report["ethernet_link_carrier"] = Path("/sys/class/net/enp4s0/carrier").read_text().strip()
    except OSError:
        report["ethernet_link_carrier"] = None
    report["usb_jtag_serial_on_host"] = any(
        p.read_text().strip() == SERIAL for p in Path("/sys/bus/usb/devices").glob("*/serial") if p.exists())
    report["ssh"] = ssh_ok(args.board_host, timeout=4)
    if not report["ssh"]:
        report["why"] = ("the board does not answer on %s. Link carrier 0 means board 1 is powered off or its "
                         "cable is unplugged: switch it on and wait about 40 s. After a power-up the board needs "
                         "an address: the PC must answer DHCP on the board link (dnsmasq, root) or the board needs "
                         "a static one." % args.board_host)
        return report
    remote = ctx["remote"](args.board_host, ctx["logs"])
    report["sudo_on_board"] = remote.run(["sudo", "-n", "true"], check=False).returncode == 0
    report["board"] = {
        "boot_id": remote.get(["cat", "/proc/sys/kernel/random/boot_id"]).strip(),
        "uname": remote.get(["uname", "-smr"]).strip(),
        "python_numpy": remote.shell("python3 -c 'import sys, numpy; print(sys.version.split()[0], numpy.__version__)'").stdout.strip(),
        "bchlib_as_xilinx": remote.shell("python3 -c 'import bchlib'", check=False).returncode == 0,
        "free_space": remote.get(["df", "-h", "/home/xilinx"]).strip().splitlines()[-1],
        "frozen_files_sha256": remote.run(["sha256sum", FROZEN_RESEARCH, FROZEN_BIT], check=False).stdout.split(),
        "pl_services": pl_users(remote), "listeners": listeners(remote),
    }
    f = report["board"]["frozen_files_sha256"]
    frozen_ok = len(f) >= 4 and f[0] == RESEARCH_SHA and f[2] == FROZEN_SHA
    report["ok"] = bool(report["sudo_on_board"] and frozen_ok and report["board"]["bchlib_as_xilinx"])
    if not report["ok"]:
        report["why"] = ("needs sudo without a password on the board, the frozen firmware and bitstream at their "
                         "0917 paths, and bchlib in xilinx's site-packages")
    return report


def step_prep(args, ctx):
    """Uploads this batch to the board, checks every SHA-256 there, runs the test suite on the board (Z3)."""
    remote = ctx["remote"](args.board_host, ctx["logs"])
    remote.run(["mkdir", "-p", "-m", "700", REMOTE_DIR + "/module/frozen", REMOTE_DIR + "/out", REMOTE_DIR + "/logs"]
               + [REMOTE_DIR + "/copies/build/" + n for n in sorted(ctx["copies"])])
    module, tools = ctx["module"], ctx["tools"]
    remote.put([module / f for f in MODULE_FILES], REMOTE_DIR + "/module")
    remote.put([module / "frozen" / f for f in FROZEN_FILES], REMOTE_DIR + "/module/frozen")
    remote.put([ctx["copies"][name]["bit"] for name in sorted(ctx["copies"])] + [ctx["challenges_x"], tools / "zybo_board.py"],
               REMOTE_DIR)
    # the same files once more where test_module.py looks for them (two levels above the module
    # directory), so that the allow-list test also runs on the board
    for name in sorted(ctx["copies"]):
        remote.put([ctx["copies"][name]["bit"]], REMOTE_DIR + "/copies/build/" + name)
    expected = dict((REMOTE_DIR + "/module/" + f, sha256_file(module / f)) for f in MODULE_FILES)
    expected.update(dict((REMOTE_DIR + "/module/frozen/" + f, sha256_file(module / "frozen" / f)) for f in FROZEN_FILES))
    for name, (sha, _) in COPIES.items():
        expected[copy_remote(name)] = sha
        expected["%s/copies/build/%s/%s.bit" % (REMOTE_DIR, name, name)] = sha
    expected[X_REMOTE] = X_FILE_SHA
    expected[REMOTE_DIR + "/zybo_board.py"] = sha256_file(tools / "zybo_board.py")
    got = remote.get(["sha256sum"] + sorted(expected)).split()
    actual = dict((got[i + 1], got[i]) for i in range(0, len(got), 2))
    bad = {p: (actual.get(p), s) for p, s in expected.items() if actual.get(p) != s}
    tests = remote.shell("cd %s/module && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_module" % REMOTE_DIR,
                         log_name="tests_on_board.txt", timeout=3600, check=False)
    text = (ctx["logs"] / "tests_on_board.txt").read_text()
    summary = {"utc": utc(), "files_uploaded": len(expected) - len(COPIES), "files_uploaded_for_the_allow_list_test": len(COPIES),
               "uploaded_sha256_ok": not bad,
               "uploaded_sha256_mismatch": bad, "tests_returncode": tests.returncode,
               "tests_last_line": text.strip().splitlines()[-1],
               "tests_ok": bool(tests.returncode == 0 and text.rstrip().endswith("OK"))}
    if summary["tests_ok"]:
        shutil.copy(str(ctx["logs"] / "tests_on_board.txt"), str(ctx["delivery"] / "logs" / "module" / "tests_on_board.txt"))
    if bad:
        raise RuntimeError("SHA-256 mismatch after the upload: %r" % bad)
    if not summary["tests_ok"]:
        raise RuntimeError("the test suite did not pass on the board (logs/boards/prep/tests_on_board.txt)")
    return summary


def enroll(remote, ctx, step, device_id, bit, out_name):
    """One enrollment with module_enroll.py (Z4 or C3): a dry run first (nine reads, nothing written),
    then the real one. The image programs the PL from `bit` itself and refuses to overwrite a file."""
    stop_pl_users(remote)
    common = ["--lanes", LANES, "--t", str(T), "--device-id", device_id, "--k", K_REMOTE,
              "--research", FROZEN_RESEARCH, "--bit", bit]
    out = REMOTE_DIR + "/out/" + out_name
    if remote.shell("test -e %s && echo yes || echo no" % shlex.quote(out)).stdout.strip() == "yes":
        raise RuntimeError("%s already exists on the board: an enrollment is made once" % out_name)
    dry = board_python(remote, "module_enroll.py", *(common + ["--out", out + ".dry_run", "--dry-run"]),
                       log_name="enroll_dry_run_%s.txt" % step, timeout=900)
    dry_summary = json.loads(dry.stdout.strip().splitlines()[-1])
    if dry_summary.get("written") is not None or dry_summary.get("evaluations") != 9:
        raise RuntimeError("the dry run of the enrollment image did not behave as expected: %r" % dry_summary)
    proc = board_python(remote, "module_enroll.py", *(common + ["--out", out]), log_name="enroll_%s.txt" % step, timeout=1800)
    summary = json.loads(proc.stdout.strip().splitlines()[-1])
    text = remote.get(["cat", out])
    digest = remote.get(["sha256sum", out]).split()[0]
    if hashlib.sha256(text.encode()).hexdigest() != digest or summary.get("sha256") != digest:
        raise RuntimeError("the enrollment file changed between writing, hashing and reading")
    return text, {"dry_run": dry_summary, "summary": summary, "sha256": digest, "device_id": device_id, "bit": bit}


def step_z4(args, ctx):
    """Z4: the formal enrollment of board 1 on the frozen bitstream. Made once."""
    remote = ctx["remote"](args.board_host, ctx["logs"])
    text, rec = enroll(remote, ctx, "z4", SERIAL, FROZEN_BIT, "enrollment_%s.json" % SERIAL)
    obj = json.loads(text)
    rec["parameters"] = {"lanes": obj["lanes"], "t": obj["t"], "m": obj["m"], "device_id": obj["device_id"]}
    if rec["parameters"] != {"lanes": [0, 1, 2, 3], "t": T, "m": 13, "device_id": SERIAL}:
        raise RuntimeError("unexpected enrollment parameters: %r" % rec["parameters"])
    dest = ctx["delivery"] / "zybo" / "module" / ("enrollment_%s.json" % SERIAL)
    if dest.exists() and dest.read_text() != text:
        raise RuntimeError("a different %s already exists in the delivery" % dest.name)
    dest.write_text(text)
    rec["utc"] = utc()
    return rec


def step_z5(args, ctx):
    """Z5: c (kdf_s >= 1.0 s) and T_fix (20 measured unlocks of the deployment image)."""
    remote = ctx["remote"](args.board_host, ctx["logs"])
    out = REMOTE_DIR + "/out/calibration.json"
    if (ctx["delivery"] / "zybo" / "module" / "calibration.json").exists():
        raise RuntimeError("calibration.json already exists in the delivery: calibrate once")
    # an earlier attempt that stopped half-way may have left files on the board: the tool refuses to overwrite
    remote.run(["sudo", "-n", "rm", "-f", out, REMOTE_DIR + "/out/calibration_t_fix_service.log"], check=False)
    proc = board_python(remote, "module_calibrate.py", "--device-id", SERIAL, "--out", out,
                        "--enrollment", REMOTE_DIR + "/out/enrollment_%s.json" % SERIAL, "--k", K_REMOTE,
                        "--research", FROZEN_RESEARCH, "--bit", FROZEN_BIT, "--t-fix-trials", "20", "--port", "3049",
                        log_name="calibrate.txt", timeout=3600)
    text = remote.get(["cat", out])
    digest = remote.get(["sha256sum", out]).split()[0]
    if hashlib.sha256(text.encode()).hexdigest() != digest:
        raise RuntimeError("calibration.json changed between reading and hashing")
    obj = json.loads(text)
    (ctx["delivery"] / "zybo" / "module" / "calibration.json").write_text(text)
    (ctx["logs"] / "calibration_t_fix_service.log").write_text(
        remote.run(["cat", REMOTE_DIR + "/out/calibration_t_fix_service.log"], check=False).stdout)
    return {"utc": utc(), "sha256": digest, "stdout": proc.stdout.strip(), "c": obj["c"],
            "min_kdf_s": obj["min_kdf_s"], "median_kdf_s": obj["median_kdf_s"],
            "t_fix_s": obj["t_fix"]["t_fix_s"], "max_request_to_ku_s": obj["t_fix"]["max_request_to_ku_s"],
            "t_fix_trials": len(obj["t_fix"]["unlock_trials"])}


def read_group(remote, ctx, name, bit, challenges, repeats):
    remote.run(["rm", "-rf", REMOTE_DIR + "/out/" + name])
    remote.run(["python3", REMOTE_DIR + "/zybo_board.py", "read", "--bit", bit, "--challenges", challenges,
                "--families", "apuf_lanes", "--repeats", str(repeats), "--label", name,
                "--out", REMOTE_DIR + "/out/" + name], log_name=name + ".log", timeout=3600)
    return fetch(remote, name, ctx["work"])


def group_record(name, dest, challenge_file, challenge_sha, challenges):
    meta = json.loads((dest / "meta.json").read_text())
    arr = np.load(str(dest / "apuf_lanes.npy"), allow_pickle=False)
    if (not meta["complete"] or arr.dtype != np.int8 or arr.ndim != 3 or arr.shape[1:] != (challenges, 4)
            or not bool(((arr == 0) | (arr == 1)).all()) or meta["challenges_raw_sha256"] != challenge_sha
            or len(meta["reads"]) != arr.shape[0] or meta["challenge_file"] != challenge_file
            or meta.get("families") != ["apuf_lanes"]):
        raise RuntimeError("%s is not a complete raw read of the expected challenge file: %r %r" % (
            name, meta.get("error"), arr.shape))
    reads = meta["reads"]
    return {
        "label": name, "bitstream_path": meta["bitstream_path"], "bitstream_sha256": meta["bitstream_sha256"],
        "bitstream_name": meta["bitstream_name"], "families": ["apuf_lanes"], "challenge_file": challenge_file,
        "challenges_raw_sha256": challenge_sha, "challenges": int(arr.shape[1]), "repeats": int(arr.shape[0]),
        "array_file": "reads/%s_apuf_lanes.npy" % name, "array_shape": list(arr.shape), "array_dtype": "int8",
        "array_sha256": sha256_file(dest / "apuf_lanes.npy"), "array_values_are_0_or_1": True,
        "boot_id": meta["boot_id_start"], "boot_id_end": meta["boot_id_end"],
        "board_monotonic_s_first_read_start": reads[0]["read_start_board_monotonic_s"],
        "xadc_start_C": reads[0]["xadc_start_C"], "xadc_end_C": reads[-1]["xadc_end_C"],
        "xadc_vccint_mV_first_read": reads[0]["before"]["xadc_vccint_mV"],
        "xadc_vccint_mV_last_read": reads[-1]["after"]["xadc_vccint_mV"],
        "research_firmware_sha256": meta["research_firmware_sha256"], "tool_sha256": meta["tool"]["sha256"],
        "reads": [dict((k, r[k]) for k in ("index", "repeat_index", "array_row", "xadc_start_C", "xadc_end_C",
                                           "read_start_board_monotonic_s", "read_duration_s", "boot_id",
                                           "bitstream_sha256")) for r in reads],
        "raw_response_processing": meta["raw_response_processing"],
    }


def step_c2(args, ctx):
    """C2 in one boot: frozen K x9; then every copy loaded in turn with K x9 and X x1; then the frozen
    bitstream again. Only apuf_lanes is read; the arrays are delivered byte for byte as the board
    stored them (X x 1 without its single repeat axis)."""
    remote = ctx["remote"](args.board_host, ctx["logs"])
    remote.run(["mkdir", "-p", "-m", "700", REMOTE_DIR + "/out"])
    reads_dir = ctx["delivery"] / "copies" / "reads"
    if (reads_dir / "meta.json").exists():
        raise RuntimeError("copies/reads/meta.json already exists: C2 is one same-boot sequence")
    boot = snapshot(remote)["boot_id"]
    for path, digest in ((K_REMOTE, K_FILE_SHA), (X_REMOTE, X_FILE_SHA)):       # the files on the board
        if remote.get(["sha256sum", path]).split()[0] != digest:
            raise RuntimeError("%s on the board does not have the frozen SHA-256" % path)
    plan = [("frozen_K", FROZEN_BIT, FROZEN_SHA, K_REMOTE, K_RAW_SHA, 9, 4096, "c2_frozen")]
    for name in sorted(COPIES):
        sha = COPIES[name][0]
        plan.append(("%s_K" % name, copy_remote(name), sha, K_REMOTE, K_RAW_SHA, 9, 4096, "c2_%s" % name))
        plan.append(("%s_X" % name, copy_remote(name), sha, X_REMOTE, X_RAW_SHA, 1, 100000, None))
    groups, raw_dirs, host_times, last = [], {}, {}, None
    for name, bit, sha, challenge, challenge_sha, repeats, challenges, tag in plan:
        if tag:                                              # a new bitstream: reload and start the service
            research_on(remote, bit, sha, tag)
        snap = snapshot(remote, bit)
        if not service_ok(snap, bit, sha) or snap["boot_id"] != boot:
            raise RuntimeError("%s: the service does not run on %s in boot %s" % (name, bit, boot))
        host_times[name] = {"start_utc": utc()}
        dest = read_group(remote, ctx, name, bit, challenge, repeats)
        host_times[name]["end_utc"] = utc()
        g = group_record(name, dest, challenge, challenge_sha, challenges)
        if g["boot_id"] != boot or g["boot_id_end"] != boot or g["bitstream_sha256"] != sha:
            raise RuntimeError("%s was not read in boot %s on %s" % (name, boot, sha))
        g["host_time_start_utc"], g["host_time_end_utc"] = host_times[name]["start_utc"], host_times[name]["end_utc"]
        g["research_service_argv"] = snap["research_processes"][0]["argv"]
        raw_dirs[name] = "logs/boards/c2/work/%s/" % name
        groups.append(g)
        print("[{}] {}: shape {} {} C -> {} C".format(utc(), name, g["array_shape"], g["xadc_start_C"], g["xadc_end_C"]),
              flush=True)
    last = research_on(remote, FROZEN_BIT, FROZEN_SHA, "c2_frozen_reloaded")
    if last["boot_id"] != boot:
        raise RuntimeError("the board was rebooted during C2")
    for g in groups:                                         # the board's arrays under the required names
        if g["array_shape"] != [g["repeats"], g["challenges"], 4]:
            raise RuntimeError("unexpected array shape for %s: %r" % (g["label"], g["array_shape"]))
    reads_dir.mkdir(parents=True, exist_ok=True)
    for g in groups:
        src, dst = ctx["work"] / g["label"] / "apuf_lanes.npy", reads_dir / Path(g["array_file"]).name
        arr = np.load(str(src), allow_pickle=False)
        raw_before = hashlib.sha256(arr.tobytes()).hexdigest()
        if g["repeats"] == 1:
            arr = arr[0]                                     # X x 1: the board stores (1, N, 4); (N, 4) is delivered
        np.save(str(dst), arr, allow_pickle=False)           # the same int8 values; no other change
        back = np.load(str(dst), allow_pickle=False)
        if back.tobytes() != arr.tobytes() or hashlib.sha256(back.tobytes()).hexdigest() != raw_before:
            raise RuntimeError("the delivered array differs from the board's array")
        g["array_file_board"] = {"file": "logs/boards/c2/work/%s/apuf_lanes.npy" % g["label"],
                                 "shape": g["array_shape"], "sha256": g["array_sha256"]}
        g["array_shape_board"] = g["array_shape"]
        g["array_shape"] = list(back.shape)
        g["array_values_sha256"] = raw_before               # SHA-256 of the int8 array bytes, before and after
        g["array_sha256"] = sha256_file(dst)
        g["array_file_note"] = ("byte for byte the board's file" if g["repeats"] != 1 else
                                "the board's (1, N, 4) array without its single repeat axis; same %d int8 values" % arr.size)
    meta = {
        "schema": "req_1126.copies.reads/1", "requirement": "C2", "serial": SERIAL, "boot_id": boot,
        "same_boot_for_all_groups": True, "families": ["apuf_lanes"],
        "order": ["frozen_K: frozen bitstream loaded, K x 9"]
                 + ["%s: copy loaded, K x 9; then X x 1 on the same service and PL (offset %s)" % (n, offset_text(n))
                    for n in sorted(COPIES)]
                 + ["frozen bitstream loaded again; research service left running on it"],
        "copies": dict((n, {"bitstream_sha256": COPIES[n][0], "offset": offset_text(n)}) for n in sorted(COPIES)),
        "bitstream_files": "the .bit files of part C1 as delivered in delivery_20261204/copies/build (read from %s; "
                           "SHA-256 of each file checked against the allow-list before every load)" % ctx["copies_dir"],
        "raw_response_processing": "save wire bytes 0..3 in lane order; drop the service's XOR byte; nothing else",
        "challenge_sets": {"K": {"path": K_REMOTE, "raw_sha256": K_RAW_SHA, "file_sha256": K_FILE_SHA},
                           "X": {"path": X_REMOTE, "raw_sha256": X_RAW_SHA, "file_sha256": X_FILE_SHA}},
        "groups": groups,
        "after_reload": {"bitstream_sha256": last["bitstream_sha256"], "bitstream_name": last["bitstream_name"],
                         "fpga_manager_state": last["fpga_manager_state"], "boot_id": last["boot_id"],
                         "research_service_argv": last["research_processes"][0]["argv"]},
        "raw_directories": raw_dirs,
    }
    write_json(reads_dir / "meta.json", meta)
    return {"utc": utc(), "boot_id": boot,
            "groups": [dict((k, g[k]) for k in ("label", "array_shape", "array_sha256", "xadc_start_C", "xadc_end_C",
                                                "host_time_start_utc", "host_time_end_utc")) for g in groups],
            "frozen_reloaded": service_ok(last, FROZEN_BIT, FROZEN_SHA)}


def step_c3(args, ctx):
    """C3: one enrollment of copy 1 (device_id 210251A08870-copy1), then a check that it unlocks on copy1."""
    remote = ctx["remote"](args.board_host, ctx["logs"])
    text, rec = enroll(remote, ctx, "c3", SERIAL + "-copy1", COPY1_REMOTE, "enrollment_copy1.json")
    obj = json.loads(text)
    if (obj["lanes"], obj["t"], obj["m"], obj["device_id"]) != ([0, 1, 2, 3], T, 13, SERIAL + "-copy1"):
        raise RuntimeError("unexpected enrollment parameters for copy1")
    dest = ctx["delivery"] / "copies" / "enrollment_copy1.json"
    if dest.exists() and dest.read_text() != text:
        raise RuntimeError("a different enrollment_copy1.json already exists in the delivery")
    dest.write_text(text)
    cal = json.loads((ctx["delivery"] / "zybo" / "module" / "calibration.json").read_text())
    # the deployment image on copy1 with board 1's c and T_fix (Z5: the copies use the same values)
    stop_pl_users(remote)
    service = shlex.join(BOARD_PY + [REMOTE_DIR + "/module/module_serve.py", "--enrollment",
                                     REMOTE_DIR + "/out/enrollment_copy1.json", "--k", K_REMOTE,
                                     "--iterations", str(cal["c"]), "--t-fix", str(cal["t_fix"]["t_fix_s"]),
                                     "--port", "3043", "--research", FROZEN_RESEARCH, "--bit", COPY1_REMOTE])
    remote.shell("nohup setsid %s >>%s/logs/copy1_serve.log 2>&1 </dev/null &" % (service, REMOTE_DIR))
    end = time.monotonic() + 120
    while time.monotonic() < end and ":3043 " not in remote.get(["ss", "-ltn"]):
        time.sleep(0.5)
    started = time.monotonic()
    ask = ctx.get("client") or CLIENT or client_from_host
    unlock = ask(args, ctx, 3043, json.dumps({"op": "unlock", "passphrase_hex": secrets.token_hex(32)}))
    unlock_arrived = time.monotonic() - started
    lock = ask(args, ctx, 3043, json.dumps({"op": "lock"}))
    log = remote.run(["cat", REMOTE_DIR + "/logs/copy1_serve.log"], check=False).stdout
    stop_pl_users(remote)
    rec["utc"] = utc()
    rec["unlock_check"] = {
        "iterations": cal["c"], "t_fix_s": cal["t_fix"]["t_fix_s"], "unlock_success": unlock.get("success"),
        "unlock_reply_keys": sorted(unlock), "unlock_error": unlock.get("error"), "lock_success": lock.get("success"),
        "host_round_trip_s_including_t_fix": round(unlock_arrived, 3),
        "service_log_events": [json.loads(l)["event"] for l in log.splitlines() if l.startswith("{")],
        "passphrase": "random, used once, not recorded; no derive was sent; the request went over stdin",
    }
    (ctx["logs"] / "copy1_serve.log").write_text(log)
    if rec["unlock_check"]["unlock_success"] is not True or rec["unlock_check"]["lock_success"] is not True:
        raise RuntimeError("the copy1 enrollment did not unlock on copy1: %r" % rec["unlock_check"])
    return rec


def step_seal(args, ctx):
    """After Z4 and C3 the enrollment image must not run again: it leaves the board. The board is left
    with the frozen bitstream loaded and the research service running on it."""
    remote = ctx["remote"](args.board_host, ctx["logs"])
    stop_pl_users(remote)
    paths = [REMOTE_DIR + "/module/module_enroll.py", OLD_DIR + "/module/module_enroll.py"]
    listing = "ls -1 %s 2>/dev/null; true" % " ".join(shlex.quote(p) for p in paths)
    before = remote.shell(listing).stdout.split()
    if before:
        remote.run(["sudo", "-n", "rm", "-f"] + before)
    after = remote.shell(listing).stdout.split()
    if after:
        raise RuntimeError("the enrollment image is still on the board: %r" % after)
    last = research_on(remote, FROZEN_BIT, FROZEN_SHA, "seal")
    return {"utc": utc(), "removed": before, "remaining": after,
            "board_left_with": {"bitstream_sha256": last["bitstream_sha256"], "bitstream_name": last["bitstream_name"],
                                "fpga_manager_state": last["fpga_manager_state"], "boot_id": last["boot_id"],
                                "research_service_argv": last["research_processes"][0]["argv"]}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True, help="delivery directory (delivery_20261204)")
    ap.add_argument("--board-host", default="xilinx@192.168.1.2")
    ap.add_argument("--steps", default="check", help="comma separated: " + ", ".join(STEPS) + ", all")
    ap.add_argument("--yes", action="store_true", help="acknowledge that z4 and c3 are one-time enrollments")
    ap.add_argument("--copies-dir", type=Path, default=None,
                    help="directory holding <copy>/<copy>.bit of part C1; default <delivery>/copies/build. A later "
                         "batch passes the delivery that holds C1 (the files are verified by SHA-256 regardless)")
    args = ap.parse_args()
    delivery = args.out.resolve()
    steps = list(STEPS) if args.steps == "all" else [s for s in args.steps.split(",") if s]
    unknown = [s for s in steps if s not in STEPS]
    if unknown:
        ap.error("unknown steps: %s" % unknown)
    ctx = {"delivery": delivery, "module": delivery / "zybo" / "module", "tools": delivery / "zybo" / "tools",
           "copies": {}, "challenges_x": delivery / "zybo" / "module" / "challenges.npy", "remote": REMOTE_FACTORY}
    copies_dir = (args.copies_dir or delivery / "copies" / "build").resolve()
    ctx["copies_dir"] = copies_dir
    for name, (sha, _) in sorted(COPIES.items()):
        bit = copies_dir / name / (name + ".bit")
        if not bit.exists() or sha256_file(bit) != sha:
            raise SystemExit("%s is missing or is not the C1 copy with SHA-256 %s" % (bit, sha))
        ctx["copies"][name] = {"bit": bit, "sha256": sha}
    if sha256_file(ctx["challenges_x"]) != X_FILE_SHA:
        raise SystemExit("zybo/module/challenges.npy is missing or is not challenge set X")
    status_path = delivery / "logs" / "boards" / "run_status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {
        "schema": "req_1126.boards.run_status/1", "board_host": args.board_host, "steps": {}}
    status["copies_dir"] = str(copies_dir)
    status["copies_sha256_verified"] = dict((n, c["sha256"]) for n, c in sorted(ctx["copies"].items()))
    for step in steps:
        if step in ("z4", "c3") and not args.yes:
            raise SystemExit("%s is a one-time enrollment: rerun with --yes" % step)
        logs = delivery / "logs" / "boards" / step
        logs.mkdir(parents=True, exist_ok=True)
        ctx["logs"], ctx["work"] = logs, logs / "work"
        ctx["work"].mkdir(parents=True, exist_ok=True)
        print("[%s] step %s" % (utc(), step), flush=True)
        started, entry = time.monotonic(), None
        try:
            result = globals()["step_" + step](args, ctx)
            entry = {"utc": utc(), "ok": True, "duration_s": round(time.monotonic() - started, 3), "result": result}
            if step == "check" and not result["ok"]:
                raise RuntimeError("preconditions not met: %s" % result.get("why"))
        except Exception as exc:
            entry = entry or {"result": None}                 # a failed check keeps its report
            entry.update(ok=False, error="%s: %s" % (type(exc).__name__, exc))
        status.setdefault("history", []).append(dict(entry))
        status["steps"][step] = entry
        write_json(status_path, status)
        if not entry["ok"]:
            raise RuntimeError(entry["error"])
        print(json.dumps(entry, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
