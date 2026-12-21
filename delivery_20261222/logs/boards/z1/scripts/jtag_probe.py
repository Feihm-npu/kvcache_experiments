#!/usr/bin/env python3
"""Probe of the JTAG chain of board 1 through its JTAG-SMT2 with raw MPSSE commands (no state machine helper).

Reads the IDCODE scan with the negative-clock and the positive-clock read commands, 72 bits each, and prints the
bit stream so that the position of the two IDCODEs in the stream can be seen. Only Test-Logic-Reset, Shift-DR
scans of the ID register and a return to Run-Test/Idle are issued: no instruction is written, nothing is updated.
"""
import sys
import time

from pyftdi.ftdi import Ftdi

URL = "ftdi://ftdi:0x6014:210251A08870/1"
TCK, TDI, TMS = 0x01, 0x02, 0x08
DIRECTION = TCK | TDI | TMS


def open_ftdi(freq):
    f = Ftdi()
    f.open_mpsse_from_url(URL, direction=DIRECTION, frequency=freq)
    f.set_latency_timer(2)
    f.purge_buffers()
    return f


def xfer(f, cmds, nread):
    f.write_data(bytes(cmds) + bytes([Ftdi.SEND_IMMEDIATE]))
    data = f.read_data_bytes(nread, 4)
    if len(data) != nread:
        raise SystemExit("short read: %d of %d" % (len(data), nread))
    return data


def bits_of(data, n):
    return "".join(str((data[i >> 3] >> (i & 7)) & 1) for i in range(n))


def find(stream, value, width):
    hits = []
    pattern = format(value, "0%db" % width)[::-1]            # LSB first
    for off in range(0, len(stream) - width + 1):
        if stream[off:off + width] == pattern:
            hits.append(off)
    return hits


def scan(freq, read_cmd):
    f = open_ftdi(freq)
    try:
        tms = lambda n, byte: [Ftdi.WRITE_BITS_TMS_NVE, n - 1, byte]
        cmds = []
        cmds += tms(5, 0x1F)              # Test-Logic-Reset
        cmds += tms(4, 0x02)              # TLR -> RTI -> Select-DR -> Capture-DR -> Shift-DR (TMS 0,1,0,0)
        nbits = 72
        if read_cmd in (Ftdi.READ_BITS_NVE_LSB, Ftdi.READ_BITS_PVE_LSB):
            cmds += [read_cmd, nbits - 1]
            nread = (nbits + 7) // 8
        else:
            cmds += [read_cmd, 8, 0]      # 9 bytes
            nread = 9
        cmds += tms(3, 0x03)              # Exit1-DR -> Update-DR -> RTI (TMS 1,1,0)
        data = xfer(f, cmds, nread)
        return bits_of(data, nbits)
    finally:
        f.close()


def main():
    for freq in (100e3, 1e6, 2.5e6):
        for name, cmd in (("bytes NVE", Ftdi.READ_BYTES_NVE_LSB), ("bytes PVE", Ftdi.READ_BYTES_PVE_LSB)):
            try:
                stream = scan(freq, cmd)
            except (Exception, SystemExit) as exc:
                print("%8.0f Hz %-10s ERROR %s: %s" % (freq, name, type(exc).__name__, exc))
                continue
            print("%8.0f Hz %-10s %s  PL@%s DAP@%s" % (freq, name, stream[:72], find(stream, 0x13722093, 32),
                                                       find(stream, 0x4BA00477, 32)))
            time.sleep(0.2)


if __name__ == "__main__":
    main()
