set dcp  /home/fei-zl-share/fei_space/puf_exp/fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
open_checkpoint $dcp
array set rows [list]
foreach t [get_tiles] {
    set ty [get_property TYPE $t] ; set nm [get_property NAME $t]
    if {[regexp {_X[0-9]+Y([0-9]+)$} $nm -> y]} { lappend rows($y) $ty }
}
set fh [open /tmp/opencode/c1/verify/device_rows.tsv w]
foreach y [lsort -integer [array names rows]] {
    set c [dict create]
    foreach ty $rows($y) { dict incr c $ty }
    puts $fh "$y\t[lsort $rows($y)]"
}
close $fh
puts "ROWS-END"
