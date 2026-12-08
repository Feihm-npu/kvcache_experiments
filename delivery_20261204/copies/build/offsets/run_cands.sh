#!/bin/bash
# C1: full build (bitstream, routed checkpoint) and delay tables for every remaining legal offset,
# so that the copies can be chosen by their modelled delay deviation from the original design.
source /home/fei-zl-share/tools/2025.2/2025.2/Vivado/settings64.sh >/dev/null 2>&1
DCP=/home/fei-zl-share/fei_space/puf_exp/fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
B=/tmp/opencode/c1/build
OUT=$B/cand
export DCP B OUT
for dy in 34 35 36 37 38 39 40 41 42 43 44 45 46 47 48 49 51 52 53 54 55 56 57 58 59 60 61; do echo $dy; done | xargs -P 3 -I{} bash -c '
  dy={}; d=$OUT/dy_$dy; mkdir -p $d
  timeout 1800 vivado -mode batch -notrace -log $d/vivado.log -journal $d/vivado.jou -source $B/build_copy.tcl -tclargs $DCP $d c$dy $dy > $d/console.out 2>&1
  if grep -q "VERIFY PASS" $d/build_log.txt; then
    timeout 1800 vivado -mode batch -notrace -log $d/extract.log -journal $d/extract.jou -source $B/extract_tables.tcl -tclargs $d/c${dy}_routed.dcp $OUT/tables c$dy > $d/extract.out 2>&1
    echo "$dy build=$(grep -c "VERIFY PASS" $d/build_log.txt) tables=$(grep -c "C1-EXTRACT-DONE" $d/extract.out)"
  else
    echo "$dy BUILD-FAILED"
  fi'
echo CANDS-ALL-DONE
