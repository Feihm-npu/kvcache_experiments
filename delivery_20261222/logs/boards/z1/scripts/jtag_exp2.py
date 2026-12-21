import sys, time, json
sys.path.insert(0, "/home/fei-zl-share/fei_space/puf_exp/kvcache_experiments/delivery_20261222/zybo/tools")
import read_device_dna as rd

def load_ir_noidle(j, pl, dap, idle_cycles):
    stream = [(pl >> i) & 1 for i in range(6)] + [(dap >> i) & 1 for i in range(4)]
    head, last = stream[:-1], stream[-1]
    cmds = j.tms([1, 1, 0, 0]) + [rd.BYTES_OUT, 0, sum(head[i] << i for i in range(8))]
    cmds += [rd.BITS_OUT, 0, head[8]]
    cmds += j.tms([1, 1, 0], tdi_last=last)
    j._run(cmds, 0)
    for _ in range(idle_cycles):
        j._run(j.tms([0]), 0)

for khz in (1000, 100):
    j = rd.Jtag("ftdi://ftdi:0x6014:210251A08870/1", khz * 1e3)
    try:
        for idle in (0, 1, 8, 100):
            j.reset()
            load_ir_noidle(j, 0x17, 0xF, idle)
            s = j.scan_dr(200)
            print("%5d kHz idle %3d: %s" % (khz, idle, s[:72]), "zeros at", [i for i, b in enumerate(s) if b == "0"][:12])
        # Capture-DR once, then Shift-DR in several pieces via Pause-DR / Exit2-DR
        j.reset()
        load_ir_noidle(j, 0x17, 0xF, 8)
        j._run(j.tms([1, 0, 0]), 0)
        pieces = []
        for k in range(6):
            cmds = [rd.BYTES_IN, 3, 0] if k < 5 else [rd.BYTES_IN, 0, 0]   # 4 bytes, then 1 byte
            n = 4 if k < 5 else 1
            if k < 5:
                cmds += j.tms([1, 0, 1, 0])     # Exit1, Pause, Exit2, Shift
            else:
                cmds += j.tms([1, 1, 0])        # Exit1, Update, Idle
            data = j._run(cmds, n)
            pieces.append("".join(str((data[i >> 3] >> (i & 7)) & 1) for i in range(8 * n)))
        print("%5d kHz paused scan: %s" % (khz, "".join(pieces)[:72]))
    finally:
        j.close()
