#!/usr/bin/env python3
"""Z6 and Z7 of req_1126 on board 1, to run AFTER a true power cycle.

  python z6_z7_board.py --out <delivery> z6 [--board-host xilinx@192.168.1.2]
  python z6_z7_board.py --out <delivery> z7 [--board-host xilinx@192.168.1.2]

Needs on the board (put there by req1126_board.py): /home/xilinx/puf/req1126_20261204 with module/,
out/enrollment_210251A08870.json (Z4) and out/calibration.json (Z5), and the frozen research
firmware and bitstream at their 0917 paths. Each step stops every service on the PL first and
leaves the board without deployment services.

Z6 (unlock_timing_<serial>.json):
  group 1, --measure on: the deployment image with board 1's enrollment; 20 unlocks with a random
      passphrase, each reply's step timings recorded; 20 derives with the host round-trip time.
  group 2, --measure off: two services, the owner (port 3041) and one started with a copy of the
      enrollment whose ecc_hex differs in one byte (port 3043, another OCM page); 20 successful and
      20 failed unlocks with the host round-trip time of each; the overrun counters of both services.
  The host time is measured around module_client.py (a process start of about 20 ms is included).
  Replies of unlock hold success / device_id / timing only and are stored; derive replies hold the
  key and are never stored, only their round-trip time.
Z7 (closure_<serial>.json): under the deployment image, 100 research-protocol read commands whose
  challenges come from challenge set X (none is in K), each on its own connection; the challenges
  per command and in total; every command must be rejected; then one unlock must still work.
"""
import argparse
import json
import secrets
import shlex
import socket
import statistics
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "module"))
import req1126_board as rb  # noqa: E402
import research_frames as rf  # noqa: E402
from host_common import Remote, utc, write_json  # noqa: E402

R = rb.REMOTE_DIR
OUT_ENROLL = R + "/out/enrollment_%s.json" % rb.SERIAL
OUT_MODIFIED = R + "/out/enrollment_modified.json"
OUT_CAL = R + "/out/calibration.json"
PAGE_A, PAGE_B = "0xFFFE8000", "0xFFFE9000"
LABEL = b"z6|derive|round-trip"
TRIALS = 20


# ---------------------------------------------------------------- board side
class BoardServices(object):
    """Deployment services on the board: start (first one programs the PL), read logs, stop."""

    def __init__(self, remote):
        self.remote = remote

    def calibration(self):
        return json.loads(self.remote.run(["cat", OUT_CAL]).stdout)

    def snapshot(self):
        return rb.snapshot(self.remote)

    def ensure_modified_enrollment(self):
        if self.remote.shell("test -e %s && echo yes || echo no" % OUT_MODIFIED).stdout.strip() == "yes":
            return False
        script = R + "/jetson/make_modified_enrollment.py"
        self.remote.run(["mkdir", "-p", "-m", "700", R + "/jetson"])
        self.remote.put([HERE.parent.parent / "jetson" / "binding" / "make_modified_enrollment.py"], R + "/jetson")
        self.remote.run(["python3", script, OUT_ENROLL, OUT_MODIFIED])
        return True

    def start(self, specs, c, t_fix):
        rb.stop_pl_users(self.remote)
        self.remote.run(["mkdir", "-p", "-m", "700", R + "/logs", R + "/jetson"], check=False)
        first = True
        for s in specs:
            argv = rb.BOARD_PY + [R + "/module/module_serve.py", "--enrollment", s["enrollment"], "--k", rb.K_REMOTE,
                                  "--iterations", str(c), "--t-fix", str(t_fix), "--port", str(s["port"]),
                                  "--ocm-address", s["ocm"], "--research", rb.FROZEN_RESEARCH, "--bit", rb.FROZEN_BIT]
            argv += ["--measure"] if s["measure"] else []
            argv += [] if first else ["--no-program"]
            self.remote.shell("nohup setsid %s >>%s/logs/%s.log 2>&1 </dev/null &" % (shlex.join(argv), R, s["log"]))
            first = False
            end = time.monotonic() + 120
            while time.monotonic() < end and ":%d " % s["port"] not in self.remote.get(["ss", "-ltn"]):
                time.sleep(0.5)
            if ":%d " % s["port"] not in self.remote.get(["ss", "-ltn"]):
                raise RuntimeError("the service on port %d did not start (logs/%s.log)" % (s["port"], s["log"]))

    def log(self, tag):
        return self.remote.run(["cat", "%s/logs/%s.log" % (R, tag)], check=False).stdout

    def stop(self):
        rb.stop_pl_users(self.remote)


def events(text):
    return [json.loads(l) for l in text.splitlines() if l.startswith("{")]


# ---------------------------------------------------------------- host side
def ask(args, ctx, port, request):
    """One JSON request through module_client.py; returns (reply dict, host seconds). Never raises on a
    'failure' reply (that is the measurement), only when the service cannot be reached."""
    started = time.monotonic()
    reply = rb.client_from_host(args, ctx, port, json.dumps(request))
    return reply, time.monotonic() - started


def raw_send(host, port, payload, timeout=10.0):
    """One raw frame sequence on a new connection; returns the reply line (bytes) and the host seconds."""
    conn = socket.create_connection((host, port), timeout=timeout)
    conn.settimeout(timeout)
    try:
        started = time.monotonic()
        conn.sendall(payload)
        data = bytearray()
        while b"\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                break
            data.extend(chunk)
        return bytes(data).split(b"\n", 1)[0], time.monotonic() - started
    finally:
        conn.close()


def stats(values):
    return {"count": len(values), "min_s": min(values), "median_s": statistics.median(values), "max_s": max(values)}


# ---------------------------------------------------------------- steps
def step_z6(args, ctx):
    svcs = ctx["services"](ctx["remote"](args.board_host, ctx["logs"]))
    cal = svcs.calibration()
    c, t_fix = cal["c"], cal["t_fix"]["t_fix_s"]
    svcs.ensure_modified_enrollment()
    pre = svcs.snapshot()
    result = {
        "schema": "req_1126.zybo.unlock_timing/1", "requirement": "Z6", "serial": rb.SERIAL, "utc": utc(),
        "precondition": "true power cycle before this step (done by a person); the uptime below is that of the running board",
        "board_before": {"boot_id": pre["boot_id"], "uptime_s": pre["telemetry"]["uptime_s"],
                         "xadc_start_C": pre["telemetry"]["xadc_die_temperature_C"]},
        "bitstream_sha256": rb.FROZEN_SHA, "research_firmware_sha256": rb.RESEARCH_SHA,
        "c": c, "t_fix_s": t_fix, "trials_per_list": TRIALS,
        "host_time_note": ("seconds from sending the request to the complete reply, measured on the PC around "
                           "module_client.py (one process start of about 20 ms included); one connection per request"),
        "reply_note": ("unlock replies are stored as they come (success, device_id and with --measure the step "
                       "timings); derive replies hold the key and are never stored"),
        "passphrase": "random for this run, not recorded", "groups": {},
    }
    passphrase = secrets.token_hex(32)
    unlock_req = {"op": "unlock", "passphrase_hex": passphrase}
    # ---- group 1: --measure on
    try:
        svcs.start([{"port": 3041, "ocm": PAGE_A, "enrollment": OUT_ENROLL, "measure": True, "log": "z6_measure"}], c, t_fix)
        g1 = {"measure": True, "service_port": 3041, "unlocks": [], "derives": []}
        for i in range(TRIALS):
            reply, dt = ask(args, ctx, 3041, unlock_req)
            if reply.get("success") is not True or not isinstance(reply.get("timing"), dict):
                raise RuntimeError("unlock %d of group 1 did not succeed: %r" % (i + 1, reply))
            g1["unlocks"].append({"trial": i + 1, "timing": reply["timing"], "reply": reply, "host_round_trip_s": dt})
        for i in range(TRIALS):
            reply, dt = ask(args, ctx, 3041, {"op": "derive", "label_hex": LABEL.hex()})
            if reply.get("success") is not True:
                raise RuntimeError("derive %d of group 1 failed" % (i + 1))
            g1["derives"].append({"trial": i + 1, "host_round_trip_s": dt})
        ask(args, ctx, 3041, {"op": "lock"})
        log = svcs.log("z6_measure")
        g1["service_log"] = "logs/boards/z6/z6_measure.log"
        (ctx["logs"] / "z6_measure.log").write_text(log)
        g1["service_counters"] = events(log)[-1]
    finally:
        svcs.stop()
    g1["unlock_round_trip_s"] = stats([u["host_round_trip_s"] for u in g1["unlocks"]])
    g1["derive_round_trip_s"] = stats([d["host_round_trip_s"] for d in g1["derives"]])
    for key in ("acquire_s", "fe_s", "kdf_s"):
        g1[key] = stats([u["timing"][key] for u in g1["unlocks"]])
    result["groups"]["1_measure_on"] = g1
    # ---- group 2: --measure off
    try:
        svcs.start([{"port": 3041, "ocm": PAGE_A, "enrollment": OUT_ENROLL, "measure": False, "log": "z6_owner"},
                    {"port": 3043, "ocm": PAGE_B, "enrollment": OUT_MODIFIED, "measure": False, "log": "z6_modified"}], c, t_fix)
        g2 = {"measure": False, "successful": [], "failed": []}
        for i in range(TRIALS):
            reply, dt = ask(args, ctx, 3041, unlock_req)
            if reply.get("success") is not True or "timing" in reply:
                raise RuntimeError("successful unlock %d of group 2: %r" % (i + 1, reply))
            g2["successful"].append({"trial": i + 1, "reply": reply, "host_round_trip_s": dt})
        for i in range(TRIALS):
            reply, dt = ask(args, ctx, 3043, unlock_req)
            if reply.get("success") is not False or reply.get("error") != "reconstruction" or "timing" in reply:
                raise RuntimeError("failed unlock %d of group 2: %r" % (i + 1, reply))
            g2["failed"].append({"trial": i + 1, "reply": reply, "host_round_trip_s": dt})
        ask(args, ctx, 3041, {"op": "lock"})
        logs = dict((tag, svcs.log(tag)) for tag in ("z6_owner", "z6_modified"))
        for tag, text in logs.items():
            (ctx["logs"] / (tag + ".log")).write_text(text)
        g2["service_counters"] = dict((tag, events(text)[-1]) for tag, text in logs.items())
    finally:
        svcs.stop()
    g2["successful_round_trip_s"] = stats([u["host_round_trip_s"] for u in g2["successful"]])
    g2["failed_round_trip_s"] = stats([u["host_round_trip_s"] for u in g2["failed"]])
    g2["overrun"] = dict((tag, cnt.get("overrun")) for tag, cnt in g2["service_counters"].items())
    result["groups"]["2_measure_off"] = g2
    out = ctx["delivery"] / "zybo" / "timing" / ("unlock_timing_%s.json" % rb.SERIAL)
    if out.exists():
        raise RuntimeError("%s already exists: Z6 is measured once after a power cycle" % out)
    write_json(out, result)
    return {"utc": utc(), "file": str(out.relative_to(ctx["delivery"])),
            "group1": {k: g1[k] for k in ("acquire_s", "fe_s", "kdf_s", "unlock_round_trip_s", "derive_round_trip_s")},
            "group2": {k: g2[k] for k in ("successful_round_trip_s", "failed_round_trip_s", "overrun")}}


def challenges_in(payload):
    """8-byte challenge words in the SEND_CHALLENGES and ECHO frames of a research-protocol command."""
    n, off = 0, 0
    while off + rf.HEADER.size <= len(payload):
        magic, cmd, length = rf.HEADER.unpack(payload[off:off + rf.HEADER.size])
        if magic != rf.MAGIC:
            break
        if cmd in (rf.CMD_SEND_CHALLENGES, rf.CMD_ECHO):
            n += length // 8
        off += rf.HEADER.size + length
    return n


def step_z7(args, ctx):
    svcs = ctx["services"](ctx["remote"](args.board_host, ctx["logs"]))
    cal = svcs.calibration()
    host = args.board_host.split("@")[-1]
    x = np.load(str(ctx["challenges_x"]), allow_pickle=False)
    k = np.load(str(ctx["module"] / "challenges_K.npy"), allow_pickle=False)
    used = x[:2000]
    if any((used == row).all(axis=1).any() for row in k):
        raise RuntimeError("challenge set X overlaps K")
    commands = rf.research_commands(used, 100)
    try:
        svcs.start([{"port": 3041, "ocm": PAGE_A, "enrollment": OUT_ENROLL, "measure": False, "log": "z7"}], cal["c"],
                   cal["t_fix"]["t_fix_s"])
        rows = []
        for cmd in commands:
            reply, dt = raw_send(host, 3041, cmd["payload"] + b"\n")
            try:
                obj = json.loads(reply.decode("utf-8")) if reply else None
            except ValueError:
                obj = None
            rows.append({"index": cmd["index"], "description": cmd["description"], "payload_bytes": len(cmd["payload"]),
                         "challenges": challenges_in(cmd["payload"]), "reply": obj, "host_round_trip_s": dt})
        rejected = [r for r in rows if isinstance(r["reply"], dict) and r["reply"].get("error") == "unsupported_request"]
        after = svcs.snapshot()
        unlock, dt = ask(args, ctx, 3041, {"op": "unlock", "passphrase_hex": secrets.token_hex(32)})
        ask(args, ctx, 3041, {"op": "lock"})
        log = svcs.log("z7")
        (ctx["logs"] / "z7.log").write_text(log)
    finally:
        svcs.stop()
    ev = events(log)
    counters = ev[-1]
    evaluations = sum(e.get("evaluations", 0) for e in ev)
    result = {
        "schema": "req_1126.zybo.closure/1", "requirement": "Z7", "serial": rb.SERIAL, "utc": utc(),
        "precondition": "true power cycle before this step (done by a person)",
        "bitstream_sha256": rb.FROZEN_SHA, "module_serve_sha256": ev[0].get("module_serve_sha256"),
        "module_core_sha256": ev[0].get("module_core_sha256"), "measure": ev[0].get("measure"), "t_fix_setting": ev[0].get("t_fix_setting"),
        "image": "deployment image (module_serve.py) with board 1's enrollment, --measure off",
        "commands": rows,
        "commands_sent": len(rows), "commands_rejected": len(rejected),
        "all_rejected": len(rejected) == len(rows) == 100,
        "challenges_per_command": [r["challenges"] for r in rows],
        "challenges_total": sum(r["challenges"] for r in rows),
        "challenge_source": "challenge set X (challenges.npy, raw SHA-256 %s), first 2000 rows; none is in K" % rb.X_RAW_SHA,
        "fpga_manager_state_after_commands": after["fpga_manager_state"],
        "unlock_after": {"success": unlock.get("success"), "reply_keys": sorted(unlock), "host_round_trip_s": dt},
        "service_counters": counters, "puf_reads_by_rejected_commands": evaluations - 1,
        "basis": ("limitation of the interface itself: the deployment image accepts exactly three JSON requests "
                  "(unlock, derive, lock); a frame whose first four bytes are the research magic PUF1 is rejected as "
                  "soon as those bytes have arrived and the connection is closed, before any newline; no challenge "
                  "reaches the PUF (the service log counts one read of K, that of the unlock afterwards). No "
                  "configuration readback is involved. It is a PS software limit: somebody with root on the board "
                  "could start the research service; that is a matter of procedure, not of this interface"),
    }
    out = ctx["delivery"] / "zybo" / "interface" / ("closure_%s.json" % rb.SERIAL)
    if out.exists():
        raise RuntimeError("%s already exists: Z7 is measured once after a power cycle" % out)
    write_json(out, result)
    if not result["all_rejected"] or unlock.get("success") is not True or evaluations != 1 or counters.get("unsupported") != 100:
        raise RuntimeError("closure check failed: rejected %d of %d, unlock %r, evaluations %d, unsupported %r" % (
            len(rejected), len(rows), unlock, evaluations, counters.get("unsupported")))
    summary = dict((k, result[k]) for k in ("commands_sent", "commands_rejected", "challenges_total",
                                           "puf_reads_by_rejected_commands"))
    summary["unlock_after_success"] = unlock.get("success")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--board-host", default="xilinx@192.168.1.2")
    ap.add_argument("--steps", required=True, help="z6, z7 or z6,z7")
    args = ap.parse_args()
    delivery = args.out.resolve()
    steps = [s for s in args.steps.split(",") if s]
    if [s for s in steps if s not in ("z6", "z7")]:
        ap.error("steps are z6 and z7")
    status_path = delivery / "logs" / "boards" / "run_status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {
        "schema": "req_1126.boards.run_status/1", "board_host": args.board_host, "steps": {}, "history": []}
    for step in steps:
        logs = delivery / "logs" / "boards" / step
        logs.mkdir(parents=True, exist_ok=True)
        ctx = {"delivery": delivery, "logs": logs, "module": delivery / "zybo" / "module",
               "challenges_x": delivery / "zybo" / "module" / "challenges.npy",
               "remote": getattr(rb, "REMOTE_FACTORY", Remote), "services": SERVICES}
        started, entry = time.monotonic(), None
        try:
            result = globals()["step_" + step](args, ctx)
            entry = {"utc": utc(), "ok": True, "duration_s": round(time.monotonic() - started, 3), "result": result}
        except Exception as exc:
            entry = dict(entry or {"result": None}, ok=False, error="%s: %s" % (type(exc).__name__, exc))
        status.setdefault("history", []).append(dict(entry))
        status["steps"][step] = entry
        write_json(status_path, status)
        print(json.dumps(entry, indent=2, ensure_ascii=False), flush=True)
        if not entry["ok"]:
            raise RuntimeError(entry["error"])


SERVICES = BoardServices

if __name__ == "__main__":
    main()
