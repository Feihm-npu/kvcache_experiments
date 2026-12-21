#!/usr/bin/env python3
"""Dry run of the J1 helper scripts against fake services (no board, no root):

  python3 -m unittest -v test_binding_tools

board_deploy.sh is run with PUF_DIR, RESEARCH and MODULE_PY pointing at a temporary directory in
which module_serve.py is a stand-in that only listens on its port. Checked: the command line each
service receives, sequential start (the first programs the PL, the later ones pass --no-program),
stop, restart, and every failure exit code. make_modified_enrollment.py is checked on an enrollment
made with the simulator. switch_to_copy1.sh and start_owner_modified.sh are only parsed (they need
SSH to the board).
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAKE_SERVE = r'''import socket, sys
port = int(sys.argv[sys.argv.index("--port") + 1])
open(sys.argv[sys.argv.index("--k") + 1] + ".argv", "a").write(" ".join(sys.argv[1:]) + "\n")
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", port)); s.listen(4)
while True:
    c, _ = s.accept(); c.close()
'''


def port_open(port):
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
        return True
    except OSError:
        return False


class BoardDeploy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "module").mkdir()
        (d / "out").mkdir()
        (d / "out" / "calibration.json").write_text(json.dumps({"c": 5, "t_fix": {"t_fix_s": 0.1}}))
        (d / "out" / "e1.json").write_text('{"device_id": "a"}')
        (d / "out" / "e2.json").write_text('{"device_id": "b"}')
        (d / "bit.bin").write_text("bit")
        (d / "module" / "challenges_K.npy").write_text("x")
        (d / "module" / "challenges_K.npy.argv").write_text("")
        (d / "research.py").write_text("x")
        (d / "module" / "module_serve.py").write_text(FAKE_SERVE)
        self.d = d
        self.env = dict(os.environ, PUF_DIR=str(d), RESEARCH=str(d / "research.py"), MODULE_PY=sys.executable, WAIT_S="6")
        self.p1, self.p2 = 30410, 30412
        for p in (self.p1, self.p2):
            self.assertFalse(port_open(p), "port %d is in use" % p)

    def tearDown(self):
        subprocess.run(["bash", str(HERE / "board_deploy.sh"), "stop"], env=self.env, stdout=subprocess.DEVNULL)
        self.tmp.cleanup()

    def deploy(self, *args):
        return subprocess.run(["bash", str(HERE / "board_deploy.sh")] + list(args), env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=120)

    def argv_log(self):
        return (self.d / "module" / "challenges_K.npy.argv").read_text()

    def test_start_status_restart_stop(self):
        bit = str(self.d / "bit.bin")
        r = self.deploy("start", bit, "%d=0xFFFE8000=%s" % (self.p1, self.d / "out" / "e1.json"),
                        "%d=0xFFFE9000=%s" % (self.p2, self.d / "out" / "e2.json"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(port_open(self.p1) and port_open(self.p2))
        first, second = self.argv_log().splitlines()
        self.assertIn("--port %d --ocm-address 0xFFFE8000 --research %s --bit %s" % (self.p1, self.d / "research.py", bit), first)
        self.assertNotIn("--no-program", first)                      # the first service programs the PL
        self.assertIn("--port %d --ocm-address 0xFFFE9000" % self.p2, second)
        self.assertTrue(second.endswith("--no-program"))              # the later ones reuse the PL
        for line in (first, second):
            self.assertIn("--iterations 5 --t-fix 0.1", line)        # c and T_fix from calibration.json
        self.assertEqual(len(self.deploy("status").stdout.split()) - 2, 2)            # "pl services:" + two pids
        r = self.deploy("start", bit, "%d=0xFFFE9000=%s" % (self.p2, self.d / "out" / "e2.json"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(port_open(self.p1))                           # the old services are gone
        self.assertEqual(len(self.deploy("status").stdout.split()) - 2, 1)
        self.assertEqual(self.deploy("stop").stdout.strip(), "stopped")
        self.assertEqual(self.deploy("status").stdout.strip(), "pl services:")

    def test_failure_exit_codes(self):
        bit, out = str(self.d / "bit.bin"), str(self.d / "out")
        self.assertEqual(self.deploy("start", bit, "%d=0xFFFE8000=%s" % (self.p1, out + "/missing.json")).returncode, 2)
        self.assertEqual(self.deploy("start", str(self.d / "nope.bin"), "%d=0xFFFE8000=%s" % (self.p1, out + "/e1.json")).returncode, 2)
        self.assertEqual(self.deploy("start", bit, "%d=%s" % (self.p1, out + "/e1.json")).returncode, 2)
        (self.d / "module" / "module_serve.py").write_text("import sys\nsys.exit(3)\n")
        started = time.monotonic()
        r = self.deploy("start", bit, "%d=0xFFFE8000=%s" % (self.p1, out + "/e1.json"))
        self.assertEqual(r.returncode, 1)                              # a service that does not listen
        self.assertLess(time.monotonic() - started, 30)
        self.assertIn("did not start", r.stderr)
        self.assertEqual(self.deploy("status").stdout.strip(), "pl services:")

    def test_second_service_failing_leaves_the_first_and_reports_it(self):
        (self.d / "module" / "module_serve.py").write_text(
            "import sys\nif '--no-program' in sys.argv: sys.exit(3)\n" + FAKE_SERVE)
        r = self.deploy("start", str(self.d / "bit.bin"), "%d=0xFFFE8000=%s" % (self.p1, self.d / "out" / "e1.json"),
                        "%d=0xFFFE9000=%s" % (self.p2, self.d / "out" / "e2.json"))
        self.assertEqual(r.returncode, 1)
        self.assertTrue(port_open(self.p1) and not port_open(self.p2))
        self.assertEqual(self.deploy("stop").returncode, 0)


class ModifiedEnrollment(unittest.TestCase):
    def test_one_byte_of_ecc_changes(self):
        tmp = tempfile.TemporaryDirectory()
        d = Path(tmp.name)
        sys.path.insert(0, str(HERE.parent.parent / "zybo" / "module"))
        try:
            import module_core as core
            import module_enroll
            fields, _ = module_enroll.enroll(core.SimSource(7, 0), [0, 1, 2, 3], 8, "devX")
            src, dst = d / "e.json", d / "e_modified.json"
            src.write_text(json.dumps(fields))
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            r = subprocess.run([sys.executable, str(HERE / "make_modified_enrollment.py"), str(src), str(dst)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
            a, b = json.loads(src.read_text()), json.loads(dst.read_text())
            self.assertEqual([k for k in a if a[k] != b[k]], ["ecc_hex"])
            self.assertEqual(sum(x != y for x, y in zip(bytes.fromhex(a["ecc_hex"]), bytes.fromhex(b["ecc_hex"]))), 1)
            self.assertEqual(json.loads(r.stdout)["other_fields_unchanged"], True)
            r = subprocess.run([sys.executable, str(HERE / "make_modified_enrollment.py"), str(src), str(dst)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, env=env)
            self.assertEqual(r.returncode, 2)                         # never overwrites
        finally:
            tmp.cleanup()

    def test_jetson_scripts_parse(self):
        for name in ("switch_to_copy1.sh", "start_owner_modified.sh", "board_deploy.sh"):
            r = subprocess.run(["bash", "-n", str(HERE / name)], stderr=subprocess.PIPE)
            self.assertEqual(r.returncode, 0, name)
        text = (HERE / "switch_to_copy1.sh").read_text()
        self.assertIn("3041=0xFFFE8000=$D/out/enrollment_copy1.json", text)
        self.assertIn("3043=0xFFFE9000=$D/out/enrollment_210251A08870.json", text)
        self.assertIn("$D/copy1.bit", text)
        for name, port, device in (("owner", 3041, "210251A08870"), ("modified", 3043, "210251A08870"),
                                   ("other", 3041, "210251A08870-copy1"), ("moved", 3043, "210251A08870")):
            cfg = json.loads((HERE / (name + ".json")).read_text())
            self.assertEqual((cfg["device_id"], cfg["command"][-1], cfg["command"][1]), (device, str(port), "module_client.py"), name)


if __name__ == "__main__":
    unittest.main()
