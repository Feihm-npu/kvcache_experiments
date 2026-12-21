#!/usr/bin/env python3
"""Z1 (req_1126): read the Device DNA of board 1 over JTAG, through the board's own Digilent JTAG-SMT2.

  python3 read_device_dna.py [--url ftdi://ftdi:0x6014:210251A08870/1] [--repeat 5] [--khz 1000]
                            [--out device_dna.json] [--board-host xilinx@192.168.1.2]

Needs pyftdi (pip install pyftdi) and an unused FTDI interface: the kernel driver ftdi_sio must not hold
the JTAG-SMT2 while the tool runs, and no hw_server or Vivado hardware manager may have it.

Batch 2026-12-22: the tool of the 2026-12-04 batch had never read a powered chip. On the powered board its
IDCODE scan came out one bit late (pyftdi's JtagEngine) and it would have sent the two instructions in the
wrong order (the TAP nearest TDO takes the first instruction bits, not the TAP nearest TDI). This version
drives MPSSE directly, one explicit TMS path at a time, and checks itself before it reads the DNA:

  1. Test-Logic-Reset, Shift-DR: the stream must start with the PL IDCODE (0x13722093 / 0x03722093, the
     version nibble is not compared) followed by the ARM DAP IDCODE 0x4ba00477. This fixes the TDO order
     (PL nearest TDO, DAP nearest TDI) and the bit alignment.
  2. Both TAPs to BYPASS (PL 111111, DAP 1111): Shift-DR must give zeros (two one-bit registers).
  3. PL to IDCODE (001001), DAP BYPASS: Shift-DR must give the PL IDCODE again, then zero. This proves
     that the instruction bits reach the right TAP in the right order.
  4. PL to XSC_DNA (010111), DAP BYPASS: DATAREG, 57 bits, shifted out LSB first, then the DAP's bypass
     bit and zeros. Read --repeat times; reported only when every reading is the same and is neither all
     zeros nor all ones.

With no powered chip on the cable TDO stays at one level: the IDCODE check fails and the status is "no_tap".
The only things sent are Test-Logic-Reset, instruction loads of BYPASS / IDCODE / XSC_DNA and data-register
scans; the configuration of the PL and the running PS are not touched.
"""
import argparse
import json
import subprocess
import sys
import time

try:
    from pyftdi.ftdi import Ftdi
except ImportError:
    sys.stderr.write("pyftdi is needed: pip install pyftdi\n")
    sys.exit(2)

DAP_IDCODE = 0x4BA00477
PL_MASK, PL_IDCODE = 0x0FFFFFFF, 0x03722093            # XC7Z010; the version nibble (bits 31-28) is not compared
IR_LEN = {"pl": 6, "dap": 4}
PL_BYPASS, PL_IDCODE_IR, PL_XSC_DNA = 0x3F, 0x09, 0x17
DAP_BYPASS = 0xF
DNA_BITS = 57
# MPSSE commands (FTDI AN_135), LSB first, negative clock: TDI/TMS change on the falling edge, TDO is read
# on the rising edge, which is what a TAP needs
TMS_OUT = 0x4B            # clock bits out on TMS, no read; TDI during these clocks is bit 7 of the data byte
BITS_OUT = 0x1B           # clock up to 8 bits out on TDI, TMS low
BYTES_OUT = 0x19          # clock bytes out on TDI, TMS low
BYTES_IN = 0x2C           # clock bytes in on TDO, TDI/TMS low
SEND_IMMEDIATE = 0x87
TCK, TDI, TDO, TMS = 0x01, 0x02, 0x04, 0x08


class Jtag(object):
    def __init__(self, url, hz):
        self.ftdi = Ftdi()
        self.ftdi.open_mpsse_from_url(url, direction=TCK | TDI | TMS, frequency=hz)
        self.ftdi.set_latency_timer(2)
        self.ftdi.purge_buffers()
        self.commands = []                                  # every MPSSE byte sent, for the record

    def close(self):
        if self.ftdi.is_connected:
            self.ftdi.close()

    def _run(self, cmds, nread):
        self.commands.append(cmds)
        self.ftdi.write_data(bytes(cmds) + bytes([SEND_IMMEDIATE]))
        data = self.ftdi.read_data_bytes(nread, 4)
        if len(data) != nread:
            raise IOError("short read from the FTDI: %d of %d bytes" % (len(data), nread))
        return data

    @staticmethod
    def tms(bits, tdi_last=0):
        """One TMS command: bits[0] is clocked first."""
        if not 0 < len(bits) <= 8:
            raise ValueError("a TMS command takes 1 to 8 bits")
        byte = sum(int(b) << i for i, b in enumerate(bits)) | (int(bool(tdi_last)) << 7)
        return [TMS_OUT, len(bits) - 1, byte]

    def reset(self):                                        # Test-Logic-Reset, then Run-Test-Idle
        self._run(self.tms([1] * 5) + self.tms([0]), 0)

    def scan_dr(self, nbits):
        """From Run-Test-Idle: Capture-DR, Shift-DR, read nbits of TDO (TDI low), Exit1, Update, Idle.
        Returns the bit string as it left TDO (first bit first)."""
        nbytes = (nbits + 7) // 8
        cmds = self.tms([1, 0, 0]) + [BYTES_IN, nbytes - 1, 0] + self.tms([1, 1, 0])
        data = self._run(cmds, nbytes)
        return "".join(str((data[i >> 3] >> (i & 7)) & 1) for i in range(nbits))

    def load_ir(self, pl_ir, dap_ir):
        """Instruction register of both TAPs. The chain is TDI -> DAP (4 bits) -> PL (6 bits) -> TDO, so the
        stream is the PL instruction first, each instruction LSB first (checked by step 3 above)."""
        stream = [(pl_ir >> i) & 1 for i in range(IR_LEN["pl"])] + [(dap_ir >> i) & 1 for i in range(IR_LEN["dap"])]
        head, last = stream[:-1], stream[-1]
        cmds = self.tms([1, 1, 0, 0])                       # Select-DR, Select-IR, Capture-IR, Shift-IR
        whole, rest = len(head) // 8, len(head) % 8
        if whole:                                           # whole bytes first, each LSB first
            cmds += [BYTES_OUT, whole - 1, 0] + [sum(head[8 * j + i] << i for i in range(8)) for j in range(whole)]
        if rest:                                            # then the remaining 1..7 bits
            bits = head[8 * whole:]
            cmds += [BITS_OUT, len(bits) - 1, sum(b << i for i, b in enumerate(bits))]
        cmds += self.tms([1, 1, 0], tdi_last=last)          # Exit1-IR, Update-IR, Idle with the last bit
        self._run(cmds, 0)
        self._run(self.tms([0] * 8), 0)                     # eight cycles in Run-Test-Idle after Update-IR
        return "".join(str(b) for b in stream)

    def idle(self):
        self._run(self.tms([0]), 0)


def pyftdi_version():
    try:
        import importlib.metadata
        return importlib.metadata.version("pyftdi")
    except Exception:
        return "unknown"


def to_int(bits):
    return sum(int(b) << i for i, b in enumerate(bits))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="ftdi://ftdi:0x6014:210251A08870/1")
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--khz", type=float, default=1000.0)
    ap.add_argument("--out", default=None)
    ap.add_argument("--board-host", default=None, help="if given: boot_id and uptime of the board are recorded")
    args = ap.parse_args()
    result = {"schema": "req_1126.zybo.device_dna/2", "requirement": "Z1",
              "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "url": args.url, "tck_hz": int(args.khz * 1e3),
              "tool": {"file": "zybo/tools/read_device_dna.py", "batch": "2026-12-22", "pyftdi": pyftdi_version()},
              "instruction": "XSC_DNA (010111), DATAREG 57 bits, LSB first", "steps": [], "status": None}
    if args.board_host:
        try:
            ssh = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", args.board_host,
                                  "echo boot_id=$(cat /proc/sys/kernel/random/boot_id); "
                                  "echo uptime_s=$(cut -d' ' -f1 /proc/uptime); "
                                  "echo fpga=$(cat /sys/class/fpga_manager/fpga0/state)"],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
            fields = dict(l.split("=", 1) for l in ssh.stdout.decode().split() if "=" in l)
            result["board"] = {"host": args.board_host, "ssh_returncode": ssh.returncode,
                               "boot_id": fields.get("boot_id"), "uptime_s": float(fields["uptime_s"]) if "uptime_s" in fields else None,
                               "fpga_manager_state": fields.get("fpga")}
        except Exception as exc:                            # the board record is a convenience, not a precondition
            result["board"] = {"host": args.board_host, "error": "%s: %s" % (type(exc).__name__, exc)}
    jtag = None
    try:
        jtag = Jtag(args.url, args.khz * 1e3)
        dev = jtag.ftdi.usb_dev
        result["ftdi"] = {"idVendor": "0x%04X" % dev.idVendor, "idProduct": "0x%04X" % dev.idProduct,
                          "usb_path": list(jtag.ftdi.usb_path), "ic": jtag.ftdi.ic_name,
                          "serial": args.url.split(":")[3].split("/")[0] if args.url.count(":") >= 3 else None}
        # ---- 1. the chain, in TDO order
        jtag.reset()
        stream = jtag.scan_dr(72)
        step = {"step": 1, "what": "IDCODE scan after Test-Logic-Reset (72 bits, TDO order)", "tdo": stream}
        result["steps"].append(step)
        pl_idcode = to_int(stream[0:32])
        ok = (pl_idcode & PL_MASK) == PL_IDCODE and to_int(stream[32:64]) == DAP_IDCODE and set(stream[64:]) == {"0"}
        step.update(pl_idcode="0x%08X" % pl_idcode, dap_idcode="0x%08X" % to_int(stream[32:64]), ok=ok,
                    order=["pl (XC7Z010) nearest TDO", "dap (ARM Cortex-A9) nearest TDI"])
        if not ok:
            result["status"] = "no_tap"
            result["why"] = ("the JTAG chain does not start with the XC7Z010 and DAP IDCODEs: the board is off, or "
                             "another process holds the cable, or the stream is misaligned (see steps[0].tdo)")
        else:
            # ---- 2. both TAPs in BYPASS
            sent = jtag.load_ir(PL_BYPASS, DAP_BYPASS)
            s2 = jtag.scan_dr(72)
            ok2 = set(s2) == {"0"}
            result["steps"].append({"step": 2, "what": "both TAPs BYPASS (PL 111111, DAP 1111): Shift-DR must be zeros",
                                    "tdi": sent, "tdo": s2, "ok": ok2})
            # ---- 3. PL IDCODE, DAP BYPASS: the instruction bits must land on the right TAP in the right order
            sent = jtag.load_ir(PL_IDCODE_IR, DAP_BYPASS)
            s3 = jtag.scan_dr(72)
            ok3 = to_int(s3[0:32]) == pl_idcode and set(s3[32:]) == {"0"}
            result["steps"].append({"step": 3, "what": "PL IDCODE (001001), DAP BYPASS: Shift-DR must repeat the PL IDCODE, then zeros",
                                    "tdi": sent, "tdo": s3, "ok": ok3})
            if not (ok2 and ok3):
                result["status"] = "error"
                result["why"] = "the instruction register did not take the instructions as expected (steps 2 and 3)"
            else:
                # ---- 4. the Device DNA
                sent = jtag.load_ir(PL_XSC_DNA, DAP_BYPASS)
                readings = []
                for _ in range(args.repeat):
                    s = jtag.scan_dr(64)
                    dna_bits = s[0:DNA_BITS]
                    readings.append({"tdo": s, "dna_tdo_bits": dna_bits, "value": to_int(dna_bits),
                                     "dap_bypass_bit": s[DNA_BITS], "tail": s[DNA_BITS + 1:]})
                    jtag.idle()
                values = set(r["value"] for r in readings)
                value = readings[0]["value"]
                same = len(values) == 1
                plain = value in (0, (1 << DNA_BITS) - 1)
                tails_ok = all(r["dap_bypass_bit"] == "0" and set(r["tail"]) <= {"0"} for r in readings)
                result["steps"].append({"step": 4, "what": "PL XSC_DNA (010111), DAP BYPASS: DATAREG 57 bits then the bypass bit",
                                        "tdi": sent, "readings": readings, "identical": same,
                                        "all_zeros_or_ones": plain, "bypass_and_tail_zero": tails_ok})
                jtag.reset()                             # IR back to IDCODE on both TAPs, Run-Test-Idle
                if same and not plain and tails_ok:
                    result.update(status="read", device_dna_bits=DNA_BITS, device_dna_hex="%015X" % value,
                                  device_dna_binary=format(value, "057b"), readings=len(readings))
                else:
                    result["status"] = "inconsistent"
                    result["why"] = "the repeated readings differ, the register holds no data, or the bits after it are not zeros"
    except Exception as exc:
        result.update(status="error", why="%s: %s" % (type(exc).__name__, exc))
        if jtag is not None:
            result["commands_sent"] = len(jtag.commands)
    finally:
        if jtag is not None:
            result["mpsse_commands"] = jtag.commands
            jtag.close()
    result["mpsse_commands"] = result.pop("mpsse_commands", [])
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
    print(text, end="")
    return 0 if result["status"] in ("read", "no_tap") else 1


if __name__ == "__main__":
    sys.exit(main())
