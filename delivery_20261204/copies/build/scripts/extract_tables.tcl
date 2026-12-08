# Tables of the moved set for one routed checkpoint (original or copy).
#
#   vivado -mode batch -source extract_tables.tcl -tclargs <routed.dcp> <outdir> <prefix>
#
# Writes <prefix>_cells.tsv, <prefix>_nets.tsv, <prefix>_nodes.tsv, <prefix>_net_delays.tsv,
# <prefix>_cell_delays.tsv, <prefix>_drc.rpt, <prefix>_timing_summary.rpt.
#
# Net delay: for every driver pin -> load pin pair of a moved net, the slow-corner maximum delay of a
#   datapath-only timing path between exactly those two pins (set_max_delay -datapath_only), so it is
#   the routing delay alone.  Cell delay: every timing arc of a moved cell from the timing engine
#   (DELAY_SLOW_MAX_RISE / DELAY_SLOW_MAX_FALL).
# The timing constraints added here are for this analysis only.
lassign $argv dcp outdir prefix
file mkdir $outdir
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set fh_log [open $outdir/${prefix}_extract_log.txt w]
proc log {msg} { global fh_log ; set line "\[[clock format [clock seconds] -format %Y-%m-%dT%H:%M:%S]\] $msg" ; puts $line ; puts $fh_log $line ; flush $fh_log }
log "tables for $prefix from $dcp"
open_checkpoint $dcp
log "checkpoint opened: [get_property NAME [current_design]]"
set P system_i/puf_flam_top/inst
proc byre {re} { return [get_cells -hier -regexp $re] }
proc nbyre {re} { return [get_nets -hier -regexp $re] }
proc sitepin {p} { set sp "" ; catch { set sp [get_site_pins -of_objects [get_pins $p]] } ; return $sp }
proc pinlist {c} { set pins {} ; foreach p [get_pins -of_objects $c] { lappend pins "[get_property REF_PIN_NAME $p]=[get_property DIRECTION $p]:[sitepin $p]" } ; return $pins }

set moved [concat [lsort [byre {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(u_launch_top|u_launch_bot|top_p_inst|bot_p_inst|q_reg)|g_oi_apuf\[[0-3]\]\.u_oi_core/g_stage\[[0-9]+\]\.(u_top_mux|u_bot_mux))$}]] [list [get_cells $P/oi_launch_r_reg] [get_cells $P/oi_launch_r_i_1]]]
set launch_net [get_nets -of_objects [get_pins -of_objects [get_cells $P/oi_launch_r_reg] -filter {DIRECTION == OUT}]]
set movednets [concat [lsort [nbyre {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(top_p|bot_p)\[[0-9]+\]|g_oi_apuf\[[0-3]\]\.u_oi_core/(top_final|bot_final))$}]] [list $launch_net]]
log "cells [llength $moved], nets [llength $movednets]"

set fh [open $outdir/${prefix}_cells.tsv w]
foreach c $moved { puts $fh "$c\t[get_property REF_NAME $c]\t[get_property LOC $c]\t[get_property BEL $c]\t[get_property NAME [get_tiles -of_objects [get_sites [get_property LOC $c]]]]\t[join [pinlist $c] ,]" }
close $fh
set fh [open $outdir/${prefix}_nets.tsv w]
set fhn [open $outdir/${prefix}_nodes.tsv w]
array set leaf [list]
set nnodes 0
foreach n $movednets {
    set leaf($n) [lsort [get_pins -leaf -of_objects $n]]
    puts $fh "$n\t[join [get_pins -of_objects $n] ,]\t[get_property ROUTE $n]\t[get_property ROUTE_STATUS $n]\t[get_property IS_ROUTE_FIXED $n]"
    set nds [get_nodes -quiet -of_objects $n]
    foreach nd $nds { puts $fhn "$n\t$nd\t[get_property COST_CODE_NAME $nd]" ; incr nnodes }
}
close $fh ; close $fhn
log "routing nodes: $nnodes"
# the tile of every routing node, with its type (the tile a node belongs to is the tile in its name;
# get_tiles -of_objects <node> would add neighbouring tiles far from the net)
array set seen [list]
foreach n $movednets { foreach nd [get_nodes -quiet -of_objects $n] { set seen([lindex [split $nd "/"] 0]) 1 } }
set fh [open $outdir/${prefix}_tiles.tsv w]
foreach t [lsort [array names seen]] { puts $fh "$t\t[get_property TYPE [get_tiles $t]]" }
close $fh
log "node tiles: [array size seen]"

set pairs 0
foreach n $movednets {
    set drv ""
    foreach p $leaf($n) { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
    foreach p $leaf($n) { if {[get_property DIRECTION $p] eq "IN"} { catch { set_max_delay -datapath_only -from $drv -to $p 1000 } ; incr pairs } }
}
update_timing
set fh [open $outdir/${prefix}_net_delays.tsv w]
set missing 0
foreach n $movednets {
    set drv ""
    foreach p $leaf($n) { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
    foreach p $leaf($n) {
        if {[get_property DIRECTION $p] eq "IN"} {
            set ps [get_timing_paths -from $drv -to $p -delay_type max -max_paths 1 -nworst 1]
            if {[llength $ps]} { set path [lindex $ps 0] ; puts $fh "$n\t$drv\t$p\t[get_property CORNER $path]\t[get_property DELAY_TYPE $path]\t[get_property DATAPATH_NET_DELAY $path]" } else { puts $fh "$n\t$drv\t$p\tNONE\t\t" ; incr missing }
        }
    }
}
close $fh
log "net delay rows: $pairs (no path found: $missing)"
set fh [open $outdir/${prefix}_cell_delays.tsv w]
set narcs 0
foreach c $moved {
    foreach a [get_timing_arcs -of_objects $c] { puts $fh "$c\t[get_property FROM_PIN $a]\t[get_property TO_PIN $a]\t[get_property TYPE $a]\t[get_property DELAY_SLOW_MAX_RISE $a]\t[get_property DELAY_SLOW_MAX_FALL $a]" ; incr narcs }
}
close $fh
log "cell arc rows: $narcs"
report_drc -file $outdir/${prefix}_drc.rpt
report_timing_summary -file $outdir/${prefix}_timing_summary.rpt
log "C1-EXTRACT-DONE"
close $fh_log
