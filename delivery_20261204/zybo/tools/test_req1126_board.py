#!/usr/bin/env python3
"""Host tests of req1126_board.py against a simulated board (no hardware, no network):

  python3 -m unittest -v test_req1126_board

The simulated board speaks the same command surface as the real one over SSH (the Remote interface
of host_common): a file table, research and deployment services, and the outputs of zybo_board.py
and of the module images. What is tested is the runner: the order of the steps, every guard, the
placement and integrity of the delivered files and the metadata. The board-side programs themselves
are tested by module/test_module.py (45 tests).
"""
import contextlib
import hashlib
import io
import json
import shlex
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "module"))
import req1126_board as rb  # noqa: E402
import module_core as core  # noqa: E402
import module_enroll  # noqa: E402

REAL_MODULE = HERE.parent / "module"
REAL_COPY = dict((n, HERE.parent.parent / "copies" / "build" / n / (n + ".bit")) for n in rb.COPIES)
NAMES = dict([(rb.FROZEN_SHA, "frozen")] + [(sha, n) for n, (sha, _) in rb.COPIES.items()])
ALLOWED = frozenset(NAMES)


class Proc(object):
    def __init__(self, returncode, stdout, stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def options(argv):
    """--name value pairs and --flags from an argv list."""
    out, i = {}, 0
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            out[argv[i]] = argv[i + 1]
            i += 2
        else:
            out[argv[i]] = None
            i += 1
    return out


def npy_bytes(arr):
    buf = io.BytesIO()
    np.save(buf, arr, allow_pickle=False)
    return buf.getvalue()


class FakeBoard(object):
    """Files, services and outputs of a Zybo that follows the requirement."""

    def __init__(self, k_file, x_file):
        self.files, self.dirs, self.services = {}, {}, []
        self.boot_id, self.pid = "00000000-fake-boot-0000-0000-000000000001", 100
        self.k_file, self.x_file = Path(k_file), Path(x_file)
        self.reads, self.requests, self.hooks = [], [], {}
        self.dry_runs = self.enrollments = self.calibrations = 0
        self.files["/proc/sys/kernel/random/boot_id"] = self.boot_id.encode()

    # ---- helpers
    def sha(self, path):
        return hashlib.sha256(self.files[path]).hexdigest() if path in self.files else None

    def research(self):
        return [s for s in self.services if s["kind"] == "research"]

    def snapshot(self, bit):
        sha = self.hooks.get("snapshot_sha", {}).get(bit) or self.sha(bit)
        operating = bool(self.services) and self.hooks.get("pl_off") is None
        return {"boot_id": self.boot_id, "eth0_mac": "00:0a:35:00:1e:53",
                "fpga_manager_state": "operating" if operating else "unknown",
                "bitstream_path": bit, "bitstream_sha256": sha,
                "bitstream_name": NAMES.get(sha),
                "bitstream_in_allow_list": sha in ALLOWED,
                "research_firmware_sha256": rb.RESEARCH_SHA,
                "research_processes": [{"pid": s["pid"], "argv": s["argv"]} for s in self.research()],
                "telemetry": {"uptime_s": 65.0, "board_monotonic_s": 66.0, "xadc_die_temperature_C": 40.0}}

    def read(self, opts):
        bit = opts["--bit"]
        if len(self.research()) != 1 or self.research()[0]["argv"][self.research()[0]["argv"].index("--bit") + 1] != bit:
            return 1, "", "check_service: the service does not run on that bitstream"
        if self.hooks.get("read_fails") == opts["--label"]:
            return 1, "", "research service error"
        k = opts["--challenges"] == rb.K_REMOTE
        src = self.k_file if k else self.x_file
        n = int(np.load(str(src), allow_pickle=False, mmap_mode="r").shape[0])
        raw_sha = hashlib.sha256(np.ascontiguousarray(np.load(str(src), allow_pickle=False)).tobytes()).hexdigest()
        repeats = int(opts["--repeats"])
        rng = np.random.RandomState(abs(hash(opts["--label"])) % (2 ** 31))
        arr = rng.randint(0, 2, (repeats, n, 4)).astype(np.int8)
        sha = self.sha(bit)
        reads = [{"index": i, "repeat_index": i, "family": "apuf_lanes", "array_row": i, "challenges": n,
                  "bitstream_sha256": sha, "bitstream_name": NAMES.get(sha),
                  "boot_id": self.boot_id, "xadc_start_C": 40.0 + 0.1 * i, "xadc_end_C": 40.2 + 0.1 * i,
                  "read_start_board_monotonic_s": 70.0 + i, "read_duration_s": 0.5,
                  "before": {"xadc_vccint_mV": 1000.0}, "after": {"xadc_vccint_mV": 999.0}} for i in range(repeats)]
        meta = {"kind": "research_mode_raw_lanes", "label": opts["--label"], "challenge_file": opts["--challenges"],
                "challenges_raw_sha256": raw_sha, "families": ["apuf_lanes"], "repeats_requested": repeats,
                "bitstream_path": bit, "bitstream_sha256": sha, "bitstream_name": NAMES.get(sha),
                "research_firmware_sha256": rb.RESEARCH_SHA, "tool": {"path": "zybo_board.py", "sha256": "00" * 32},
                "boot_id_start": self.boot_id, "boot_id_end": self.boot_id, "complete": True,
                "array_shape": {"apuf_lanes": list(arr.shape)},
                "raw_response_processing": "save wire bytes 0..3 in lane order; drop the service's XOR byte",
                "reads": reads}
        meta = self.hooks.get("meta", lambda m, label: m)(meta, opts["--label"])
        self.dirs[opts["--out"]] = {"apuf_lanes.npy": npy_bytes(arr), "meta.json": json.dumps(meta).encode(),
                                    "board_before.json": b"{}", "board_after.json": b"{}"}
        self.reads.append((opts["--label"], bit, opts["--challenges"], repeats))
        return 0, "", ""

    # ---- the command surface
    def command(self, argv):
        if argv[0] == "mkdir":
            return 0, "", ""
        if argv[0] == "rm":
            for p in (argv[2:] if argv[1].startswith("-") else argv[1:]):
                self.files.pop(p, None)
                self.dirs.pop(p, None)
            return 0, "", ""
        if argv[0] == "sha256sum":
            missing = [p for p in argv[1:] if p not in self.files]
            text = "".join("%s  %s\n" % (self.sha(p), p) for p in argv[1:] if p in self.files)
            return (1 if missing else 0), text, "".join("sha256sum: %s: No such file\n" % p for p in missing)
        if argv[0] == "cat":
            return (0, self.files[argv[1]].decode(), "") if argv[1] in self.files else (1, "", "cat: no such file")
        if argv[0] == "true":
            return 0, "", ""
        if argv[0] == "kill":
            self.services = [s for s in self.services if s.get("stuck") and "-KILL" not in argv]
            return 0, "", ""
        if argv[0] == "ss":
            return 0, "State Recv-Q Send-Q Local\n" + "".join(
                "LISTEN 0 4 0.0.0.0:%d 0.0.0.0:*\n" % s["port"] for s in self.services), ""
        if argv[0] == "uname":
            return 0, "Linux 4.19.0-xilinx armv7l\n", ""
        if argv[0] == "df":
            return 0, "Filesystem Size Used Avail Use% Mounted on\n/dev/mmcblk0p2 14G 5G 8G 39% /\n", ""
        if argv[0] == "python3" and len(argv) > 1 and argv[1] == rb.REMOTE_DIR + "/zybo_board.py":
            opts = options(argv[3:])
            if argv[2] == "snapshot":
                return 0, json.dumps(self.snapshot(opts["--bit"])) + "\n", ""
            if argv[2] == "read":
                return self.read(opts)
        return 127, "", "fake board: unknown command %r" % argv

    def shell(self, command):
        if command.startswith("for p in /proc/"):
            return 0, "".join("%d %s\n" % (s["pid"], " ".join(s["argv"])) for s in self.services), ""
        parts = shlex.split(command)
        if parts[:4] == ["sudo", "-n", "sh", "-c"] and "nohup setsid python3" in parts[4]:
            inner = shlex.split(parts[4].rstrip("&"))
            bit = inner[inner.index("--bit") + 1]
            self.pid += 1
            self.services.append({"kind": "research", "port": 3040, "pid": self.pid,
                                  "argv": inner + ["--port", "3040", "--base", "0x40000000"]})
            return 0, "", ""
        if parts[:2] == ["nohup", "setsid"] and "module_serve.py" in command:
            inner = parts[2:]
            self.pid += 1
            self.services.append({"kind": "serve", "port": int(inner[inner.index("--port") + 1]), "pid": self.pid, "argv": inner})
            self.files[rb.REMOTE_DIR + "/logs/copy1_serve.log"] = (
                '{"event": "startup", "measure": false, "t_fix_setting": 2.4}\n{"event": "listening", "port": 3043}\n').encode()
            return 0, "", ""
        if command.startswith("cd ") and "-m unittest" in command:
            return 0, "test stuff ... ok\n" + "-" * 70 + "\nRan 45 tests in 600.000s\n\nOK\n", ""
        if command.startswith("test -e "):
            path = shlex.split(command)[2]
            return 0, ("yes" if path in self.files else "no") + "\n", ""
        if command.startswith("ls -1 "):
            return 0, "".join("%s\n" % p for p in shlex.split(command)[2:] if p in self.files), ""
        if command.startswith("python3 -c 'import sys, numpy"):
            return 0, "3.6.5 1.13.3\n", ""
        if command.startswith("python3 -c 'import bchlib"):
            return 0, "", ""
        if parts[:len(rb.BOARD_PY)] == rb.BOARD_PY:
            script, flags = Path(parts[len(rb.BOARD_PY)]).name, parts[len(rb.BOARD_PY) + 1:]
            opts = options(flags)
            if script == "module_enroll.py":
                return self.enroll(opts, "--dry-run" in flags)
            if script == "module_calibrate.py":
                return self.calibrate(opts)
        return 127, "", "fake board: unknown shell command %r" % command

    def enroll(self, opts, dry):
        out = opts["--out"]
        lanes = [int(x) for x in opts["--lanes"].split(",")]
        t = int(opts["--t"])
        if dry:
            self.dry_runs += 1
            return 0, json.dumps({"written": None, "dry_run": True, "lanes": lanes, "t": t,
                                  "seconds_per_read": [0.5] * 9, "evaluations": 9, "backend": "mmio"}) + "\n", ""
        if out in self.files:
            return 2, "", json.dumps({"event": "error", "detail": "refusing to overwrite " + out}) + "\n"
        fields, _ = module_enroll.enroll(core.SimSource(7, 0), lanes, t, opts["--device-id"])
        text = json.dumps(fields, indent=2, sort_keys=True) + "\n"
        self.files[out] = text.encode()
        self.enrollments += 1
        digest = hashlib.sha256(text.encode()).hexdigest()
        return 0, json.dumps({"written": out, "sha256": digest, "device_id": opts["--device-id"], "lanes": lanes,
                              "t": t, "m": 13, "ecc_bytes": len(fields["ecc_hex"]) // 2,
                              "seconds_per_read": [0.5] * 9, "evaluations": 9, "backend": "mmio"}) + "\n", ""

    def calibrate(self, opts):
        out = opts["--out"]
        if out in self.files:
            return 1, "", "refusing to overwrite " + out
        trials = int(opts["--t-fix-trials"])
        obj = {"schema": "req_1126.zybo.calibration/1", "c": 4049, "min_kdf_s": 1.083, "median_kdf_s": 1.085,
               "t_fix": {"t_fix_s": 2.4, "max_request_to_ku_s": 1.97, "unlock_trials": [{"trial": i + 1} for i in range(trials)]}}
        self.files[out] = (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()
        self.files[out.replace(".json", "_t_fix_service.log")] = b'{"event": "startup"}\n'
        self.calibrations += 1
        return 0, json.dumps({"c": 4049, "t_fix_s": 2.4}) + "\n", ""


class FakeRemote(object):
    def __init__(self, board):
        self.board, self.log_dir = board, None

    def __call__(self, host, log_dir):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        return self

    def run(self, argv, log_name=None, timeout=60, check=True, sudo=False):
        argv = [str(a) for a in argv]
        if argv[:2] == ["sudo", "-n"]:
            argv = argv[2:]
        rc, out, err = self.board.command(argv)
        if check and rc:
            raise RuntimeError("remote command failed ({}): {}\n{}".format(rc, shlex.join(argv), (out + err)[-2000:]))
        return Proc(rc, out, err)

    def get(self, argv, timeout=60, sudo=False, log_name=None):          # the signature of host_common.Remote.get
        return self.run(argv, timeout=timeout, sudo=sudo, log_name=log_name).stdout

    def shell(self, command, log_name=None, timeout=60, check=True):
        rc, out, err = self.board.shell(command)
        if log_name == "tests_on_board.txt":
            (self.log_dir / log_name).write_text(out)
        if check and rc:
            raise RuntimeError("remote shell command failed ({}): {}\n{}".format(rc, command, (out + err)[-2000:]))
        return Proc(rc, out, err)

    def put(self, sources, destination_dir, timeout=120):
        for s in sources:
            self.board.files[destination_dir + "/" + Path(s).name] = Path(s).read_bytes()

    def get_dir(self, remote_dir, local_dir, timeout=600):
        name = remote_dir.rsplit("/", 1)[-1]
        dest = Path(local_dir) / name
        dest.mkdir(parents=True, exist_ok=True)
        for fname, data in self.board.dirs[remote_dir].items():
            (dest / fname).write_bytes(data)
        return dest


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.delivery = Path(self.tmp.name) / "delivery_20261204"
        for sub in ("zybo/module/frozen", "zybo/tools", "logs/module") + tuple("copies/build/" + n for n in rb.COPIES):
            (self.delivery / sub).mkdir(parents=True)
        for f in rb.MODULE_FILES:
            shutil.copy(str(REAL_MODULE / f), str(self.delivery / "zybo" / "module" / f))
        shutil.copy(str(REAL_MODULE / "challenges.npy"), str(self.delivery / "zybo" / "module" / "challenges.npy"))
        for f in rb.FROZEN_FILES:
            shutil.copy(str(REAL_MODULE / "frozen" / f), str(self.delivery / "zybo" / "module" / "frozen" / f))
        shutil.copy(str(HERE / "zybo_board.py"), str(self.delivery / "zybo" / "tools" / "zybo_board.py"))
        for name, bit in REAL_COPY.items():
            shutil.copy(str(bit), str(self.delivery / "copies" / "build" / name / (name + ".bit")))
        self.board = FakeBoard(self.delivery / "zybo" / "module" / "challenges_K.npy",
                               self.delivery / "zybo" / "module" / "challenges.npy")
        self.board.files.update({rb.FROZEN_RESEARCH: (REAL_MODULE / "frozen" / "puf_server.py").read_bytes(),
                                 rb.FROZEN_BIT: (REAL_MODULE / "frozen" / "system_wrapper_apuf_ff_20260917.bit").read_bytes()})
        self.remote = FakeRemote(self.board)

        def client(args, ctx, port, request):
            req = json.loads(request)
            self.board.requests.append((port, req["op"], sorted(req)))
            if req["op"] == "unlock":
                self.board.files[rb.REMOTE_DIR + "/logs/copy1_serve.log"] += b'{"event": "unlock_ok", "unlock_ok": 1}\n'
                return {"success": True, "device_id": "210251A08870-copy1"}
            self.board.files[rb.REMOTE_DIR + "/logs/copy1_serve.log"] += b'{"event": "lock", "lock": 1}\n'
            return {"success": True, "device_id": "210251A08870-copy1"}

        self.client = client
        self.saved = (rb.REMOTE_FACTORY, rb.CLIENT, rb.ssh_ok)
        rb.REMOTE_FACTORY, rb.CLIENT, rb.ssh_ok = self.remote, client, (lambda host, timeout=4: True)

    def tearDown(self):
        rb.REMOTE_FACTORY, rb.CLIENT, rb.ssh_ok = self.saved
        self.tmp.cleanup()

    def run_steps(self, steps, yes=True):
        argv = sys.argv
        sys.argv = ["req1126_board.py", "--out", str(self.delivery), "--steps", steps] + (["--yes"] if yes else [])
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rb.main()
        finally:
            sys.argv = argv

    def status(self):
        return json.loads((self.delivery / "logs" / "boards" / "run_status.json").read_text())

    def test_all_steps_in_order_and_the_delivered_files(self):
        self.run_steps("all")
        st = self.status()
        self.assertEqual([s["utc"] and s.get("error") for s in st["history"]], [None] * 7)   # every attempt succeeded
        self.assertEqual(sorted(st["steps"]), sorted(rb.STEPS))
        self.assertTrue(all(s["ok"] for s in st["steps"].values()), st)
        self.assertEqual(len(st["history"]), 7)
        # ---- board side: what was done, in which order
        order = ["frozen_K"] + sum([[n + "_K", n + "_X"] for n in sorted(rb.COPIES)], [])
        self.assertEqual([r[0] for r in self.board.reads], order)
        self.assertEqual([r[2] for r in self.board.reads], [rb.X_REMOTE if l.endswith("_X") else rb.K_REMOTE for l in order])
        self.assertEqual([r[3] for r in self.board.reads], [1 if l.endswith("_X") else 9 for l in order])
        self.assertEqual([r[1] for r in self.board.reads][1:], sum([[rb.copy_remote(n)] * 2 for n in sorted(rb.COPIES)], []))
        self.assertEqual((self.board.dry_runs, self.board.enrollments, self.board.calibrations), (2, 2, 1))
        self.assertNotIn(rb.REMOTE_DIR + "/module/module_enroll.py", self.board.files)     # seal
        self.assertEqual(len(self.board.services), 1)
        self.assertIn(rb.FROZEN_BIT, self.board.services[0]["argv"])                           # frozen bitstream reloaded
        self.assertEqual([(p, o) for p, o, _ in self.board.requests], [(3043, "unlock"), (3043, "lock")])
        # ---- delivered files
        reads = self.delivery / "copies" / "reads"
        shapes = {"frozen_K_apuf_lanes.npy": (9, 4096, 4)}
        shapes.update(dict(sum([[(n + "_K_apuf_lanes.npy", (9, 4096, 4)), (n + "_X_apuf_lanes.npy", (100000, 4))]
                                 for n in sorted(rb.COPIES)], [])))
        meta = json.loads((reads / "meta.json").read_text())
        self.assertEqual([g["label"] for g in meta["groups"]], order)
        for name, shape in shapes.items():
            arr = np.load(str(reads / name), allow_pickle=False)
            self.assertEqual((arr.shape, arr.dtype), (shape, np.int8), name)
            self.assertTrue(((arr == 0) | (arr == 1)).all())
        self.assertEqual([g["bitstream_sha256"] for g in meta["groups"]],
                         [rb.FROZEN_SHA] + sum([[rb.COPIES[n][0]] * 2 for n in sorted(rb.COPIES)], []))
        self.assertTrue(meta["same_boot_for_all_groups"] and meta["after_reload"]["bitstream_sha256"] == rb.FROZEN_SHA)
        self.assertEqual([g["array_shape"] for g in meta["groups"]], [[9, 4096, 4]] + sum(
            [[[9, 4096, 4], [100000, 4]] for _ in rb.COPIES], []))
        for g in meta["groups"]:
            if g["label"].endswith("_X"):
                self.assertEqual(g["array_file_board"]["shape"], [1, 100000, 4])
        self.assertEqual(sorted(meta["copies"]), sorted(rb.COPIES))
        work = self.delivery / "logs" / "boards" / "c2" / "work"
        for g in meta["groups"]:
            dst = reads / Path(g["array_file"]).name
            self.assertEqual(g["array_sha256"], hashlib.sha256(dst.read_bytes()).hexdigest())
            self.assertEqual(len(g["reads"]), g["repeats"])
            self.assertLessEqual(g["host_time_start_utc"], g["host_time_end_utc"])
            board_arr = np.load(str(work / g["label"] / "apuf_lanes.npy"), allow_pickle=False)
            if g["repeats"] == 1:
                board_arr = board_arr[0]
            self.assertEqual(np.load(str(dst), allow_pickle=False).tobytes(), board_arr.tobytes())   # same values
        self.assertEqual(meta["challenge_sets"]["X"], {"path": rb.X_REMOTE, "raw_sha256": rb.X_RAW_SHA,
                                                       "file_sha256": rb.X_FILE_SHA})
        z4 = json.loads((self.delivery / "zybo" / "module" / ("enrollment_%s.json" % rb.SERIAL)).read_text())
        core.validate_enrollment(z4)
        self.assertEqual((z4["lanes"], z4["t"], z4["m"], z4["device_id"]), ([0, 1, 2, 3], 64, 13, rb.SERIAL))
        c3 = json.loads((self.delivery / "copies" / "enrollment_copy1.json").read_text())
        core.validate_enrollment(c3)
        self.assertEqual(c3["device_id"], rb.SERIAL + "-copy1")
        cal = json.loads((self.delivery / "zybo" / "module" / "calibration.json").read_text())
        self.assertEqual((cal["c"], cal["t_fix"]["t_fix_s"]), (4049, 2.4))
        check = st["steps"]["c3"]["result"]["unlock_check"]
        self.assertEqual((check["unlock_success"], check["lock_success"], check["iterations"], check["t_fix_s"]),
                         (True, True, 4049, 2.4))
        self.assertEqual(check["unlock_reply_keys"], ["device_id", "success"])       # no timing (Z3.3)
        self.assertTrue((self.delivery / "logs" / "module" / "tests_on_board.txt").exists())
        self.assertEqual(st["steps"]["seal"]["result"]["removed"], [rb.REMOTE_DIR + "/module/module_enroll.py"])
        self.assertEqual(st["steps"]["seal"]["result"]["board_left_with"]["bitstream_sha256"], rb.FROZEN_SHA)

    def test_guards(self):
        with self.assertRaises(SystemExit):                          # enrollments need --yes
            self.run_steps("z4", yes=False)
        self.assertFalse((self.delivery / "logs" / "boards").exists())
        self.run_steps("prep,z4")
        with self.assertRaises(RuntimeError) as ctx:                 # an enrollment is made once
            self.run_steps("z4")
        self.assertIn("already exists", str(ctx.exception))
        self.assertEqual(self.board.enrollments, 1)
        self.run_steps("z5")
        with self.assertRaises(RuntimeError) as ctx:                 # and so is the calibration (delivery side)
            self.run_steps("z5")
        self.assertIn("calibrate once", str(ctx.exception))
        self.run_steps("c2")
        with self.assertRaises(RuntimeError) as ctx:                 # C2 is one same-boot sequence
            self.run_steps("c2")
        self.assertIn("one same-boot sequence", str(ctx.exception))
        self.assertEqual(len(self.board.reads), 1 + 2 * len(rb.COPIES))

    def test_a_failing_step_is_recorded_and_nothing_is_delivered(self):
        self.board.hooks["read_fails"] = sorted(rb.COPIES)[0] + "_X"
        self.run_steps("prep,z4,z5")
        with self.assertRaises(RuntimeError) as ctx:
            self.run_steps("c2")
        self.assertIn(sorted(rb.COPIES)[0] + "_X", str(ctx.exception))
        st = self.status()
        self.assertIs(st["steps"]["c2"]["ok"], False)
        self.assertFalse((self.delivery / "copies" / "reads").exists())
        self.assertTrue((self.delivery / "zybo" / "module" / "calibration.json").exists())     # earlier steps stay

    def test_a_service_on_a_bitstream_outside_the_allow_list_stops_c2(self):
        self.board.hooks["snapshot_sha"] = {rb.copy_remote(sorted(rb.COPIES)[0]): "00" * 32}
        self.run_steps("prep,z4,z5")
        with self.assertRaises(RuntimeError) as ctx:
            self.run_steps("c2")
        self.assertIn("does not run on", str(ctx.exception))
        self.assertEqual([r[0] for r in self.board.reads], ["frozen_K"])            # nothing was read on the copy

    def test_check_reports_an_unreachable_board(self):
        rb.ssh_ok = lambda host, timeout=4: False
        with self.assertRaises(RuntimeError) as ctx:
            self.run_steps("all")
        self.assertIn("preconditions not met", str(ctx.exception))
        st = self.status()
        self.assertIs(st["steps"]["check"]["ok"], False)
        self.assertIn("powered off", st["steps"]["check"]["result"]["why"])
        self.assertEqual(len(st["history"]), 1)
        self.assertEqual(self.board.services, [])


if __name__ == "__main__":
    unittest.main()
