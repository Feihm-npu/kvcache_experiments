# C1 step 1: does the 0917 routed checkpoint regenerate the frozen bitstream?
set dcp  /home/fei-zl-share/fei_space/puf_exp/fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
set out  /tmp/opencode/c1/verify/regen_from_routed_dcp
open_checkpoint $dcp
puts "C1 Vivado [version -short]  part [get_property PART [current_design]]  design [get_property NAME [current_design]]"
puts "C1 cells=[llength [get_cells -hier *]] nets=[llength [get_nets -hier *]] placed-cells=[llength [get_cells -hier -filter {LOC != \"\"}]]"
write_bitstream -force $out
puts "C1 wrote $out.bit"
puts "C1-VERIFY-DONE"
