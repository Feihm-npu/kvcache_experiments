#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Z5 (req_1126): calibrate c and T_fix of board 1 (the copies use the same c and T_fix).

  python3 module_calibrate.py --device-id 210251A08870 --out calibration.json \
      --enrollment enrollment.json --k challenges_K.npy --research puf_server.py --bit <frozen bitstream> \
      [--target-s 1.0] [--margin 1.08] [--trials 10] [--t-fix-trials 20] [--port 3049]

(1) c, the KDF iteration count that makes unlock's kdf_s at least --target-s (1.0 s) on this board.
    Runs the service's own unlock_key() (module_core) with throw-away random roots; nothing here
    touches the PUF or an enrollment. c is raised until every one of --trials runs takes at least
    --target-s seconds.

(2) T_fix, the fixed unlock reply time of Z3.2. Needs --enrollment (the board's enrollment.json),
    --k, --research and --bit. The deployment image (module_serve.py) is started once on
    127.0.0.1:--port with --measure, --iterations c and --t-fix 0.001, so that every reply goes out
    as soon as k_u is computed (each calibration unlock therefore counts as `overrun` in that
    throw-away service's log, which is expected), then --t-fix-trials (20) successful unlocks are
    requested, one connection each, the way module_client and the Jetson do it. For every unlock the time from the arrival of the request to the moment
    k_u is computed is acquire_s + fe_s + kdf_s as the service reports them. T_fix is the maximum
    of those times, times 1.2, rounded up to 0.1 s. A final lock request clears k_u.

    The tool only ever sends unlock and lock. It never sends derive, so no key exists, and it
    records no passphrase, root or key. Run it as root on the board (the service needs /dev/mem).
    --kdf-only runs part (1) alone.

Test-only: --backend sim / replay start the service without the PL (never on a deployed board).
"""
import argparse
import json
import math
import os
import platform
import secrets
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import module_core as core  # noqa: E402

SCHEMA = "req_1126.zybo.calibration/1"
T_FIX_FACTOR = 1.2
T_FIX_STEP_S = 0.1


def log(event, **fields):
    rec = {"board_monotonic_s": time.monotonic(), "event": event}
    rec.update(fields)
    sys.stderr.write(json.dumps(rec, sort_keys=True) + "\n")
    sys.stderr.flush()


def run_kdf(iterations):
    root = bytearray(secrets.token_bytes(32))
    try:
        t0 = time.monotonic()
        z = core.unlock_key(root, b"calibration passphrase", iterations)
        dt = time.monotonic() - t0
        core.zero([z])
        return dt
    finally:
        core.zero([root])


def calibrate_c(args):
    """Part (1): c so that every one of --trials KDF runs takes at least --target-s seconds."""
    probes = [run_kdf(2000) / 2000.0 for _ in range(5)]
    per_iteration = min(probes)
    c = max(1, int(args.target_s * args.margin / per_iteration) + 1)
    history = []
    for attempt in range(6):
        seconds = [run_kdf(c) for _ in range(args.trials)]
        history.append({"c": c, "kdf_s": seconds, "min_s": min(seconds), "median_s": statistics.median(seconds)})
        if min(seconds) >= args.target_s:
            break
        c = int(c * 1.1) + 1
    else:
        raise SystemExit("could not reach the target on this board")
    return {
        "c": c, "target_kdf_s": args.target_s, "margin": args.margin, "trials": args.trials,
        "kdf_s": seconds, "min_kdf_s": min(seconds), "median_kdf_s": statistics.median(seconds),
        "max_kdf_s": max(seconds), "seconds_per_iteration_us": per_iteration * 1e6,
        "probe_seconds_per_iteration_us": [p * 1e6 for p in probes],
        "history": [{k: v for k, v in h.items() if k != "kdf_s"} for h in history],
        "method": ("module_core.unlock_key with 32-byte random throw-away roots and a fixed calibration "
                   "passphrase, c chosen so that the minimum of the trials is at or above the target; the "
                   "same code path the deployment service runs for every unlock"),
    }


def wait_for_port(port, proc, timeout=60.0):
    deadline = time.monotonic() + timeout
    while True:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1.0).close()
            return
        except OSError:
            if proc.poll() is not None:
                raise SystemExit("the deployment service exited before listening (see its log)")
            if time.monotonic() > deadline:
                raise SystemExit("the deployment service did not listen within %s s" % timeout)
            time.sleep(0.1)


def exchange(port, obj, timeout=120.0):
    """One request over a new connection -> (reply, seconds from send to the complete reply)."""
    conn = socket.create_connection(("127.0.0.1", port), timeout=10.0)
    conn.settimeout(timeout)
    try:
        payload = json.dumps(obj).encode() + b"\n"
        started = time.monotonic()
        conn.sendall(payload)
        data = bytearray()
        while b"\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data.extend(chunk)
        return json.loads(bytes(data).split(b"\n", 1)[0]), time.monotonic() - started
    finally:
        conn.close()


def round_up(value, step):
    """value rounded up to a multiple of step, robust against binary rounding (1.2 * 2.05 -> 2.5, not 2.6)."""
    return math.ceil(value / step - 1e-9) * step


def calibrate_t_fix(args, c, service_log_path):
    """Part (2): T_fix from --t-fix-trials successful unlocks of the deployment image started with --measure."""
    argv = [sys.executable, str(HERE / "module_serve.py"), "--enrollment", args.enrollment, "--k", args.k,
            "--iterations", str(c), "--t-fix", "0.001", "--measure", "--backend", args.backend,
            "--host", "127.0.0.1", "--port", str(args.port), "--ocm-address", args.ocm_address]
    if args.backend == "mmio":
        argv += ["--research", args.research, "--bit", args.bit]
    else:                                             # test backends: no OCM page, no PL, no root
        argv += ["--secret-store", "memory"]
        if args.backend == "replay":
            argv += ["--replay-apuf", args.replay_apuf, "--replay-ff", args.replay_ff,
                     "--replay-count", str(args.replay_count)]
        else:
            argv += ["--sim-seed", args.sim_seed, "--sim-flip", args.sim_flip]
    passphrase = secrets.token_bytes(32)                 # exists only in this process and the service
    trials = []
    with open(str(service_log_path), "wb") as service_log:
        proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=service_log)
        try:
            wait_for_port(args.port, proc)
            for index in range(args.t_fix_trials):
                reply, round_trip = exchange(args.port, {"op": "unlock", "passphrase_hex": passphrase.hex()})
                timing = reply.get("timing") if isinstance(reply, dict) else None
                if reply.get("success") is not True or not isinstance(timing, dict):
                    raise SystemExit("unlock %d of the T_fix calibration did not succeed; stop and check the "
                                     "enrollment, the bitstream and the PL" % (index + 1))
                to_ku = timing["acquire_s"] + timing["fe_s"] + timing["kdf_s"]
                trials.append({"trial": index + 1, "acquire_s": timing["acquire_s"], "fe_s": timing["fe_s"],
                               "kdf_s": timing["kdf_s"], "request_to_ku_s": to_ku,
                               "host_round_trip_s": round_trip})
                log("t_fix_trial", **trials[-1])
            reply, _ = exchange(args.port, {"op": "lock"})
            if reply.get("success") is not True:
                raise SystemExit("the final lock request did not succeed")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    worst = max(t["request_to_ku_s"] for t in trials)
    t_fix = round_up(worst * T_FIX_FACTOR, T_FIX_STEP_S)
    return {
        "t_fix_s": t_fix, "trials": args.t_fix_trials, "factor": T_FIX_FACTOR, "round_up_s": T_FIX_STEP_S,
        "max_request_to_ku_s": worst, "unlock_trials": trials,
        "kdf_s_in_unlock": [t["kdf_s"] for t in trials],
        "min_kdf_s_in_unlock": min(t["kdf_s"] for t in trials),
        "method": ("deployment image (module_serve.py) started once with --measure --iterations c; one unlock "
                   "per new connection; request_to_ku_s = acquire_s + fe_s + kdf_s from the reply, i.e. from "
                   "the start of the read of K to the moment k_u is computed (parsing the request line before "
                   "that takes well under a millisecond); T_fix = the maximum of request_to_ku_s over the "
                   "trials, times 1.2, rounded up to 0.1 s; host_round_trip_s is measured by this tool from "
                   "sending the request to the complete reply and is not used for T_fix"),
        "service_log": Path(service_log_path).name, "backend": args.backend,
        "enrollment_sha256": core.sha256_file(args.enrollment),
        "bitstream_sha256": core.sha256_file(args.bit) if args.backend == "mmio" else None,
        "iterations": c,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--target-s", type=float, default=1.0)
    ap.add_argument("--margin", type=float, default=1.08)
    ap.add_argument("--trials", type=int, default=10)
    ap.add_argument("--kdf-only", action="store_true", help="part (1) only (no --enrollment needed)")
    ap.add_argument("--enrollment", default=None, help="the board's enrollment.json (part 2)")
    ap.add_argument("--k", default=None, help="frozen K (part 2)")
    ap.add_argument("--research", default=None, help="frozen puf_server.py (part 2)")
    ap.add_argument("--bit", default=None, help="frozen bitstream or a C1 copy (part 2)")
    ap.add_argument("--t-fix-trials", type=int, default=20)
    ap.add_argument("--port", type=int, default=3049, help="loopback port of the calibration service")
    ap.add_argument("--ocm-address", default="0xFFFE8000")
    ap.add_argument("--backend", choices=("mmio", "sim", "replay"), default="mmio",
                    help="sim/replay are test-only: no PL, no root")
    ap.add_argument("--replay-apuf", default=None)
    ap.add_argument("--replay-ff", default=None)
    ap.add_argument("--replay-count", type=int, default=40)
    ap.add_argument("--sim-seed", default="1")
    ap.add_argument("--sim-flip", default="0.0")
    args = ap.parse_args()
    if args.out.exists():
        raise SystemExit("refusing to overwrite " + str(args.out))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    part2 = not args.kdf_only
    if part2:
        needed = ["enrollment", "k"] + (["research", "bit"] if args.backend == "mmio" else
                                        ["replay_apuf", "replay_ff"] if args.backend == "replay" else [])
        for name in needed:
            if getattr(args, name) is None:
                raise SystemExit("--%s is needed for the T_fix part (or pass --kdf-only)"
                                 % name.replace("_", "-"))
        if args.t_fix_trials < 1:
            raise SystemExit("--t-fix-trials must be positive")
        if args.backend == "mmio":
            digest, _ = core.check_bitstream(args.bit)            # the allow-list, before anything is started
            core.validate_enrollment(json.loads(Path(args.enrollment).read_text(encoding="utf-8")))
    log("start", part1=True, part2=part2, device_id=args.device_id, backend=args.backend)
    result = {
        "schema": SCHEMA, "requirement": "Z5", "device_id": args.device_id,
        "module_core_sha256": core.sha256_file(str(HERE / "module_core.py")),
        "module_serve_sha256": core.sha256_file(str(HERE / "module_serve.py")) if part2 else None,
        "module_calibrate_sha256": core.sha256_file(str(__file__)),
        "environment": {"python": sys.version.split()[0], "machine": platform.machine(),
                        "kernel": platform.release(), "hostname": platform.node(), "euid": os.geteuid()},
    }
    result.update(calibrate_c(args))
    log("c_calibrated", c=result["c"], min_kdf_s=result["min_kdf_s"])
    if part2:
        service_log = args.out.parent / (args.out.stem + "_t_fix_service.log")
        result["t_fix"] = calibrate_t_fix(args, result["c"], service_log)
        result["note_t_fix"] = ("T_fix in seconds: every unlock reply is sent this long after the request; "
                                "start the deployment services of this board and of the copies with "
                                "--iterations %d --t-fix %s" % (result["c"], result["t_fix"]["t_fix_s"]))
    result["note_c"] = "c must be the same for board 1 and the copies"
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    args.out.write_text(text)
    print(json.dumps({"device_id": args.device_id, "c": result["c"], "min_kdf_s": result["min_kdf_s"],
                      "median_kdf_s": result["median_kdf_s"], "max_kdf_s": result["max_kdf_s"],
                      "seconds_per_iteration_us": result["seconds_per_iteration_us"],
                      "t_fix_s": result.get("t_fix", {}).get("t_fix_s")}, sort_keys=True))


if __name__ == "__main__":
    main()
