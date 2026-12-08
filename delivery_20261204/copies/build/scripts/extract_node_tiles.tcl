# Node tiles (tile and type of every routing node of the moved set) for one routed checkpoint.
#   vivado -mode batch -source extract_node_tiles.tcl -tclargs <routed.dcp> <outdir> <prefix>
# The same code as in extract_tables.tcl; used to write <prefix>_tiles.tsv without re-running the
# delay extraction.
lassign $argv dcp outdir prefix
open_checkpoint $dcp
set P system_i/puf_flam_top/inst
proc nbyre {re} { return [get_nets -hier -regexp $re] }
set movednets [concat [lsort [nbyre {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(top_p|bot_p)\[[0-9]+\]|g_oi_apuf\[[0-3]\]\.u_oi_core/(top_final|bot_final))$}]] [list [get_nets -of_objects [get_pins -of_objects [get_cells $P/oi_launch_r_reg] -filter {DIRECTION == OUT}]]]]
array set seen [list]
foreach n $movednets { foreach nd [get_nodes -quiet -of_objects $n] { set seen([lindex [split $nd "/"] 0]) 1 } }
set fh [open $outdir/${prefix}_tiles.tsv w]
foreach t [lsort [array names seen]] { puts $fh "$t\t[get_property TYPE [get_tiles $t]]" }
close $fh
puts "NODE-TILES-END"
