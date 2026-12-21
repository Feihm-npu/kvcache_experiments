import sys, time, json
sys.path.insert(0, "/home/fei-zl-share/fei_space/puf_exp/kvcache_experiments/delivery_20261222/zybo/tools")
import read_device_dna as rd
j = rd.Jtag("ftdi://ftdi:0x6014:210251A08870/1", 1e6)
try:
    j.reset()
    print("IDCODE scan:", j.scan_dr(72))
    for name, pl, dap, n in (("USERCODE 001000", 0x08, 0xF, 72), ("USER1 000010", 0x02, 0xF, 16),
                             ("USER4 100011", 0x23, 0xF, 16), ("HIGHZ 001010", 0x0A, 0xF, 16),
                             ("XSC_DNA 010111", 0x17, 0xF, 72), ("XSC_DNA again", 0x17, 0xF, 72),
                             ("FUSE_CNTL? no", None, None, 0), ("IDCODE 001001", 0x09, 0xF, 72)):
        if pl is None:
            continue
        sent = j.load_ir(pl, dap)
        for _ in range(40):            # extra idle
            j.idle()
        s = j.scan_dr(n)
        print("%-18s tdi=%s  tdo=%s" % (name, sent, s))
        print("   2nd scan:        ", j.scan_dr(n))
    j.reset()
    print("IDCODE scan after reset:", j.scan_dr(72))
finally:
    j.close()
