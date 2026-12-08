#!/usr/bin/env python3
"""PC test of z6_z7_board.py against the real deployment image run with the simulated PUF on loopback
(no board):  python3 -m unittest -v test_z6_z7_board

The step code is unchanged; only the service layer is replaced: services run here with --backend sim
on 127.0.0.1:3041 / 3043 (ports that must be free on the PC)."""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "module"))
import z6_z7_board as zz  # noqa: E402
import module_core as core  # noqa: E402
import module_enroll  # noqa: E402

REAL_MODULE = HERE.parent / "module"


class LocalServices(object):
    """The BoardServices interface, on this PC: module_serve.py with --backend sim."""

    calibration_values = {"c": 30, "t_fix": {"t_fix_s": 0.25}}

    def __init__(self, remote):
        self.procs, self.logs, self.next = [], {}, 0

    def calibration(self):
        return json.loads(json.dumps(self.calibration_values))

    def snapshot(self):
        return {"boot_id": "pc", "telemetry": {"uptime_s": 1.0, "xadc_die_temperature_C": 20.0}, "fpga_manager_state": "unknown"}

    def ensure_modified_enrollment(self):
        return False

    def start(self, specs, c, t_fix):
        self.stop()
        d = Path(tempfile.mkdtemp())
        fields, _ = module_enroll.enroll(core.SimSource(7, 0), [0, 1, 2, 3], 8, "boardX")
        owner, modified = d / "e.json", d / "m.json"
        owner.write_text(json.dumps(fields))
        mod = json.loads(json.dumps(fields))
        ecc = bytearray(bytes.fromhex(mod["ecc_hex"]))
        ecc[0] ^= 0x55
        mod["ecc_hex"] = bytes(ecc).hex()
        modified.write_text(json.dumps(mod))
        for i, s in enumerate(specs):
            log = open(str(d / (s["log"] + ".log")), "wb")
            argv = [sys.executable, str(REAL_MODULE / "module_serve.py"), "--enrollment",
                    str(modified if s["enrollment"] == zz.OUT_MODIFIED else owner), "--k", str(REAL_MODULE / "challenges_K.npy"),
                    "--iterations", str(c), "--t-fix", str(t_fix), "--port", str(s["port"]), "--backend", "sim",
                    "--sim-seed", "7", "--sim-flip", "0", "--secret-store", "memory", "--host", "127.0.0.1"]
            if s["measure"]:
                argv.append("--measure")
            proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=log, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            self.procs.append(proc)
            self.logs[s["log"]] = str(d / (s["log"] + ".log"))
            import socket
            end = time.monotonic() + 60
            while time.monotonic() < end:
                try:
                    socket.create_connection(("127.0.0.1", s["port"]), timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("local service on %d did not start" % s["port"])

    def log(self, tag):
        for _ in range(100):                       # the stop below comes first; wait for the flushed file
            if Path(self.logs[tag]).exists() and "stopped" in Path(self.logs[tag]).read_text():
                break
            time.sleep(0.05)
        return Path(self.logs[tag]).read_text()

    def stop(self):
        for proc in self.procs:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
        self.procs = []


class Z6Z7(unittest.TestCase):
    def setUp(self):
        import socket
        for port in (3041, 3043):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                raise unittest.SkipTest("port %d is in use" % port)
            except OSError:
                pass
        self.tmp = tempfile.TemporaryDirectory()
        self.delivery = Path(self.tmp.name) / "delivery"
        self.saved = zz.SERVICES
        zz.SERVICES = LocalServices
        self.args = zz.argparse.Namespace(out=self.delivery, board_host="xilinx@127.0.0.1")
        self.ctx = {"delivery": self.delivery, "logs": self.delivery / "logs" / "step", "module": REAL_MODULE,
                    "challenges_x": REAL_MODULE / "challenges.npy", "remote": (lambda host, log_dir: None), "services": LocalServices}
        self.ctx["logs"].mkdir(parents=True)

    def tearDown(self):
        zz.SERVICES = self.saved
        self.tmp.cleanup()

    def test_z6_two_groups(self):
        res = zz.step_z6(self.args, self.ctx)
        obj = json.loads((self.delivery / "zybo" / "timing" / ("unlock_timing_%s.json" % zz.rb.SERIAL)).read_text())
        g1, g2 = obj["groups"]["1_measure_on"], obj["groups"]["2_measure_off"]
        self.assertEqual((len(g1["unlocks"]), len(g1["derives"])), (20, 20))
        self.assertEqual((len(g2["successful"]), len(g2["failed"])), (20, 20))
        for u in g1["unlocks"]:
            self.assertEqual(sorted(u["reply"]), ["device_id", "success", "timing"])
            self.assertEqual(sorted(u["reply"]["timing"]), ["acquire_s", "fe_s", "kdf_s"])
        for u in g2["successful"]:
            self.assertEqual(u["reply"], {"success": True, "device_id": "boardX"})          # no timing (Z3.3)
        for u in g2["failed"]:
            self.assertEqual(u["reply"], {"success": False, "device_id": "boardX", "error": "reconstruction"})
        self.assertEqual(g2["service_counters"]["z6_owner"]["overrun"], 0)
        self.assertEqual(g2["service_counters"]["z6_modified"]["overrun"], 0)
        self.assertEqual(g2["service_counters"]["z6_modified"]["unlock_failed"], 20)
        for u in g1["unlocks"] + g2["successful"] + g2["failed"]:
            self.assertGreaterEqual(u["host_round_trip_s"] + 0.003, obj["t_fix_s"])        # fixed reply time
        text = json.dumps(obj)
        for d in g1["derives"]:
            self.assertNotIn("key", json.dumps(d))                                        # no key material stored
        self.assertNotIn("key_hex", text)
        self.assertEqual(res["group2"]["overrun"], {"z6_owner": 0, "z6_modified": 0})

    def test_z6_refuses_to_overwrite(self):
        zz.step_z6(self.args, self.ctx)
        with self.assertRaises(RuntimeError):
            zz.step_z6(self.args, self.ctx)

    def test_z7_closure(self):
        res = zz.step_z7(self.args, self.ctx)
        obj = json.loads((self.delivery / "zybo" / "interface" / ("closure_%s.json" % zz.rb.SERIAL)).read_text())
        self.assertEqual((obj["commands_sent"], obj["commands_rejected"], obj["all_rejected"]), (100, 100, True))
        self.assertEqual(obj["challenges_total"], sum(obj["challenges_per_command"]))
        self.assertGreater(obj["challenges_total"], 0)
        for r in obj["commands"]:
            self.assertEqual(r["reply"], {"success": False, "device_id": "boardX", "error": "unsupported_request"})
        self.assertIs(obj["unlock_after"]["success"], True)
        self.assertEqual(obj["service_counters"]["unsupported"], 100)
        self.assertEqual(obj["puf_reads_by_rejected_commands"], 0)
        self.assertIn("PUF1", obj["basis"])
        self.assertEqual(res["unlock_after_success"], True)


if __name__ == "__main__":
    unittest.main()
