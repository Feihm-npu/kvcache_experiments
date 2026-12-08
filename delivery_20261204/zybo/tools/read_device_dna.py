#!/usr/bin/env python3
"""Z1 (req_1126): read the Device DNA of board 1 over JTAG, through the board's own Digilent JTAG-SMT2.

  python3 read_device_dna.py [--url ftdi://ftdi:0x6014:210251A08870/1] [--repeat 3] [--out device_dna.json]

Needs pyftdi (pip install pyftdi) and an unused FTDI interface: the kernel driver ftdi_sio must not
be bound to the JTAG-SMT2 (on this build host a udev rule unbinds it), and no hw_server or Vivado
hardware manager may hold it.

Chain of a Zynq-7000: the ARM Cortex-A9 DAP (IDCODE 0x4ba00477, 4-bit instruction register) and
the PL TAP (IDCODE 0x03722093 for XC7Z010, versions with the version nibble set occur, 6-bit
instruction register). The order of the two TAPs is taken from the IDCODE scan.

Device DNA: the 57-bit DATAREG that the 7-series JTAG instruction XSC_DNA (010111) addresses
(Vivado's device description data/xicom/zynq.cfg: BSDL_REGISTER_ACCESS = ("DATAREG", 57, "XSC_DNA");
the BSDL of xc7z010 lists "DATAREG[57] (XSC_DNA)"). The DAP is put into BYPASS (1111). The bits
leave the register LSB first; the JSON holds the TDO bit string as read and the 57-bit value as
15 hex digits (MSB first), which is the way iMPACT and Vivado print a Device DNA.

The register is read --repeat times and the result is only reported as "read" when every reading is
the same and is neither all zeros nor all ones. With no powered chip on the cable TDO stays at one
level: the IDCODE check fails and the status is "no_tap".
"""
import argparse
import json
import sys
import time

try:
    from pyftdi.ftdi import Ftdi
    from pyftdi.jtag import JtagEngine
    from pyftdi.bits import BitSequence
except ImportError:
    sys.stderr.write("pyftdi is needed: pip install pyftdi\n")
    sys.exit(2)

DAP_IDCODES = (0x4BA00477, 0x4BA00477)
PL_MASK, PL_IDCODE = 0x0FFFFFFF, 0x03722093            # the version nibble (bits 31-28) is not compared
IR_LEN = {"dap": 4, "pl": 6}
DAP_BYPASS, PL_XSC_DNA = 0xF, 0x17
DNA_BITS = 57


def to_int(bs):
    out = 0
    for i, bit in enumerate(bs):
        out |= int(bool(bit)) << i
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="ftdi://ftdi:0x6014:210251A08870/1")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    result = {"schema": "req_1126.zybo.device_dna/1", "requirement": "Z1", "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "url": args.url, "instruction": "XSC_DNA (010111), DATAREG 57 bits", "status": None}
    eng = JtagEngine(trst=False, frequency=100e3)
    try:
        eng.configure(url=args.url)
        eng.reset()                                     # Test-Logic-Reset: every TAP loads its IDCODE
        eng.go_idle()
        idcode_bits = eng.read_dr(64)                  # two TAPs in the chain
        idcodes = [to_int(idcode_bits[0:32]), to_int(idcode_bits[32:64])]
        result["idcodes_tdo_order"] = ["0x%08X" % v for v in idcodes]
        kinds = ["pl" if v & PL_MASK == PL_IDCODE else "dap" if v in DAP_IDCODES else None for v in idcodes]
        result["taps_tdo_order"] = kinds
        if None in kinds or sorted(kinds) != ["dap", "pl"]:
            result["status"] = "no_tap"
            result["why"] = ("the JTAG chain does not hold a powered Zynq (IDCODEs 0x%08X, 0x%08X): the board is off "
                             "or another process holds the cable" % tuple(idcodes))
        else:
            # TDI order is the reverse of TDO order: the TAP nearest TDI takes the first instruction bits
            tdi_order = kinds[::-1]
            ir_value, shift = 0, 0                        # the first bits shifted in reach the TAP nearest TDI
            for kind in tdi_order:
                ir_value |= (DAP_BYPASS if kind == "dap" else PL_XSC_DNA) << shift
                shift += IR_LEN[kind]
            ir = BitSequence(ir_value, length=shift)
            result["instruction_register_tdi_order"] = tdi_order
            readings = []
            for _ in range(args.repeat):
                eng.go_idle()
                eng.write_ir(ir)
                for _ in range(8):                      # TCK cycles in Run-Test-Idle after Update-IR
                    eng.write_tms(BitSequence("0"))
                dr = eng.read_dr(1 + DNA_BITS)         # the DAP is in bypass: 1 bit
                if kinds[0] == "pl":                   # TAP nearest TDO first
                    dna_bits, bypass = dr[0:DNA_BITS], dr[DNA_BITS]
                else:
                    bypass, dna_bits = dr[0:1], dr[1:1 + DNA_BITS]
                value = to_int(dna_bits)
                readings.append({"tdo_bits": "".join(str(int(bool(b))) for b in dna_bits), "value": value})
            same = len(set(r["value"] for r in readings)) == 1
            value = readings[0]["value"]
            plain = value in (0, (1 << DNA_BITS) - 1)
            result.update(readings=readings, identical=same, all_zeros_or_ones=plain)
            if same and not plain:
                result.update(status="read", device_dna_bits=DNA_BITS,
                              device_dna_hex="%015X" % value, device_dna_binary=format(value, "057b"))
            else:
                result["status"] = "inconsistent"
                result["why"] = "the repeated readings differ or the register holds no data"
    except Exception as exc:
        result.update(status="error", why="%s: %s" % (type(exc).__name__, exc))
    finally:
        try:
            eng.close()
        except Exception:
            pass
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
    print(text, end="")
    return 0 if result["status"] in ("read", "no_tap") else 1


if __name__ == "__main__":
    sys.exit(main())
