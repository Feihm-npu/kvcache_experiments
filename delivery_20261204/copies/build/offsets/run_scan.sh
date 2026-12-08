#!/bin/bash
# C1: run the feasibility test (build_copy.tcl up to its VERIFY line) for every candidate offset of scan_offsets.py
source /home/fei-zl-share/tools/2025.2/2025.2/Vivado/settings64.sh >/dev/null 2>&1
DCP=/home/fei-zl-share/fei_space/puf_exp/fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
OUT=/tmp/opencode/c1/build/scan
for dy in $(cat /tmp/opencode/c1/offset/phase1_dy.txt); do
    d=$OUT/dy_$dy
    mkdir -p "$d"
    rm -f "$d/scan_result.txt"
    ( cd "$d" && timeout 1500 vivado -mode batch -notrace -log scan.log -journal scan.jou -source "$OUT/scan_build.tcl" -tclargs "$DCP" "$d" "scan_dy$dy" "$dy" > console.out 2>&1; echo "exit=$?" >> console.out )
    printf "%s\n" "$dy $(grep -h '^VERIFY' "$d/build_log.txt" 2>/dev/null | tail -1 | cut -c1-120) $(grep -h 'exit=' "$d/console.out" | tail -1)"
done
echo SCAN-ALL-DONE
