# C1: same-layout copy of the four arbiter lanes (plus the launch register and its fan-out LUT).
#
#   vivado -mode batch -source build_copy.tcl -tclargs <routed.dcp> <outdir> <name> <DY>
#
#  1. record the original placement, pin mapping and routing of the moved set
#  2. check that every site and every routing node has a counterpart of the same type at (X, Y+DY)
#  3. unroute the design, unplace it, move the cells by (0, +DY) with BEL and LUT pin mapping
#     unchanged and fix them
#  4. re-apply the original route strings of the moved nets (they are written without tile names and
#     are therefore invariant under the translation) and fix them, then place and route the rest
#  5. verify: sites, BELs, pin mappings and routing nodes are exact translations of the originals
#  6. write the bitstream and the routed checkpoint (tables come from extract_tables.tcl)
set t_start [clock seconds]
lassign $argv dcp outdir name DY
file mkdir $outdir
set fh_log [open $outdir/build_log.txt w]
proc log {msg} { global fh_log ; set line "\[[clock format [clock seconds] -format %Y-%m-%dT%H:%M:%S]\] $msg" ; puts $line ; puts $fh_log $line ; flush $fh_log }
log "C1 copy $name: dcp=$dcp outdir=$outdir DY=$DY"
log "Vivado [version]"
open_checkpoint $dcp
log "checkpoint opened: [get_property NAME [current_design]] part=[get_property PART [current_design]]"

set P system_i/puf_flam_top/inst
proc byre {re} { return [get_cells -hier -regexp $re] }
proc nbyre {re} { return [get_nets -hier -regexp $re] }
proc sitepin {p} { set sp "" ; catch { set sp [get_site_pins -of_objects [get_pins $p]] } ; return $sp }
proc ref_of {c} { return [get_property REF_NAME $c] }
proc pinlist {c} { set pins {} ; foreach p [get_pins -of_objects $c] { lappend pins "[get_property REF_PIN_NAME $p]=[get_property DIRECTION $p]:[sitepin $p]" } ; return $pins }
proc tr_site {s dy} { if {![regexp {^(SLICE_X[0-9]+)Y([0-9]+)$} $s -> pre y]} { return "" } ; return "${pre}Y[expr {$y + $dy}]" }
proc tr_node {nd dy} { if {![regexp {^(.+)_X([0-9]+)Y([0-9]+)/(.+)$} $nd -> base x y wire]} { return "" } ; return "${base}_X${x}Y[expr {$y + $dy}]/$wire" }

# ------------------------------------------------------------------ 1. the moved set
set lanes_cells [lsort [byre {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(u_launch_top|u_launch_bot|top_p_inst|bot_p_inst|q_reg)|g_oi_apuf\[[0-3]\]\.u_oi_core/g_stage\[[0-9]+\]\.(u_top_mux|u_bot_mux))$}]]
set launchff [get_cells $P/oi_launch_r_reg]
set launchlut [get_cells $P/oi_launch_r_i_1]
set moved [concat $lanes_cells [list $launchff] [list $launchlut]]
set lane_nets [lsort [nbyre {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(top_p|bot_p)\[[0-9]+\]|g_oi_apuf\[[0-3]\]\.u_oi_core/(top_final|bot_final))$}]]
set launch_out [get_pins -of_objects $launchff -filter {DIRECTION == OUT}]
set launch_net [get_nets -of_objects $launch_out]
set movednets [concat $lane_nets [list $launch_net]]
log "moved cells: [llength $lanes_cells] lane cells + launch register + launch LUT = [llength $moved]; moved nets: [llength $lane_nets] lane nets + 1 launch net = [llength $movednets]"
if {[llength $lanes_cells] != 532 || [llength $lane_nets] != 528} { log "ERROR: unexpected size of the moved set"; exit 2 }

array set o_loc [list]; array set o_bel [list]; array set o_ref [list]; array set o_route [list]; array set o_pins [list]; array set o_leaf [list]
set fh [open $outdir/orig_cells.tsv w]
foreach c $moved {
    set o_loc($c) [get_property LOC $c]; set o_bel($c) [get_property BEL $c]; set o_ref($c) [ref_of $c]
    set o_pins($c) [pinlist $c]
    puts $fh "$c\t$o_ref($c)\t$o_loc($c)\t$o_bel($c)\t[join $o_pins($c) ,]"
}
close $fh
set fh [open $outdir/orig_nets.tsv w]
set fhn [open $outdir/orig_nodes.tsv w]
set o_nodes_total 0
foreach n $movednets {
    set o_route($n) [get_property ROUTE $n] ; set o_status($n) [get_property ROUTE_STATUS $n]
    set o_leaf($n) [lsort [get_pins -leaf -of_objects $n]]
    puts $fh "$n\t[join [get_pins -of_objects $n] ,]\t$o_route($n)\t[get_property ROUTE_STATUS $n]"
    foreach nd [get_nodes -of_objects $n] { puts $fhn "$n\t$nd" ; incr o_nodes_total }
}
close $fh ; close $fhn
array set o_status [list]
log "original: cells=[llength $moved] nets=[llength $movednets] routing nodes=$o_nodes_total"

# ------------------------------------------------------------------ 2. feasibility of the offset
set bad 0
foreach c $moved {
    set s [tr_site $o_loc($c) $DY]
    set os [get_sites -quiet $o_loc($c)] ; set ns [get_sites -quiet $s]
    if {$ns eq "" || [get_property SITE_TYPE $ns] ne [get_property SITE_TYPE $os]} { log "SITE-PROBLEM $c $o_loc($c) -> $s" ; incr bad }
}
set nnode 0 ; array set tiletypes [list]
foreach n $movednets {
    foreach nd [get_nodes -of_objects $n] {
        incr nnode
        if {![regexp {^(.+)_X([0-9]+)Y([0-9]+)/(.+)$} $nd -> base x y wire]} { log "NODE-NOPARSE $nd" ; incr bad ; continue }
        set ot "${base}_X${x}Y${y}" ; set nt "${base}_X${x}Y[expr {$y + $DY}]"
        set otile [get_tiles -quiet $ot] ; set ntile [get_tiles -quiet $nt]
        set tiletypes($ot) [get_property TYPE $otile]
        if {$ntile eq "" || [get_property TYPE $ntile] ne $tiletypes($ot)} { log "TILE-PROBLEM $nd -> $nt" ; incr bad ; continue }
        if {[llength [get_nodes -quiet "$nt/$wire"]] != 1} { log "NODE-MISSING $nd -> $nt/$wire" ; incr bad }
    }
}
log "offset (0,+$DY): sites checked [llength $moved], routing nodes checked $nnode, problems $bad; distinct original tiles [array size tiletypes]"
set fh [open $outdir/orig_tiles.tsv w]
foreach t [lsort [array names tiletypes]] { regexp {^(.+)_X[0-9]+Y[0-9]+$} $t -> obase ; set dy2 [expr {$DY % 50}] ; puts $fh "$t\t$tiletypes($t)" }
close $fh
if {$bad} { log "ERROR: offset is not legal"; exit 3 }
set fh [open $outdir/orig_slice_footprint.txt w]
foreach s [lsort -unique [get_sites -of_objects $moved]] { puts $fh $s }
close $fh
# ------------------------------------------------------------------ 3./4. translate and re-implement
route_design -unroute
log "unrouted"
place_design -unplace
log "unplaced"
set failed 0 ; set nlock 0
foreach c $moved {
    set new [tr_site $o_loc($c) $DY]
    if {[catch { set_property -dict "LOC $new BEL $o_bel($c)" $c } e1]} {
        if {[catch { set_property LOC $new $c } e1a]} { log "LOC-FAIL $c $e1a" ; incr failed ; continue }
        if {[catch { set_property BEL $o_bel($c) $c } e2]} { log "BEL-FAIL $c $e2" ; incr failed }
    }
    # LOCK_PINS is validated against the BEL the LUT sits in, so it is set after LOC and BEL
    if {[string match LUT* $o_ref($c)]} {
        set lp {}
        foreach spec $o_pins($c) {
            # LOCK_PINS names a LUT pin by its position (A1..A6) whatever LUT letter it sits in
            if {[regexp {^([A-Z0-9]+)=IN:SLICE_X[0-9]+Y[0-9]+/([A-Z])([0-9]+)$} $spec -> nm letter num]} { lappend lp "$nm:A$num" }
        }
        if {[catch { set_property LOCK_PINS $lp $c } e3]} { log "LOCKPINS-FAIL $c $e3" ; incr failed ; continue } else { incr nlock }
    }
    set_property IS_LOC_FIXED 1 $c ; set_property IS_BEL_FIXED 1 $c
}
log "moved [llength $moved] cells (LUT pin mappings locked on $nlock), failures $failed"
if {$failed} { log "ERROR: could not move every cell"; exit 4 }
set nfix 0 ; set nrfail 0 ; set nbad 0
foreach n $movednets {
    if {[catch { set_property ROUTE $o_route($n) $n } e4]} { log "ROUTE-FAIL [get_property NAME $n] $e4" ; incr nrfail ; continue }
    set_property IS_ROUTE_FIXED 1 $n ; incr nfix
    # an intra-site net (LUT output straight into the flip-flop of the same slice) has no routing
    if {[get_property ROUTE_STATUS $n] ne $o_status($n)} { incr nbad ; if {$nbad < 8} { log "ROUTE-STATUS-CHANGED [get_property NAME $n] [get_property ROUTE_STATUS $n] (original $o_status($n))" } }
}
log "re-applied the original route strings on $nfix nets, failures $nrfail, status differs from the original: $nbad"
if {$nrfail} { log "ERROR: could not fix every moved net"; exit 5 }
place_design
log "place_design done"
route_design
log "route_design done"

# ------------------------------------------------------------------ 5. verification
set fh [open $outdir/${name}_cells.tsv w]
set vcell 0
foreach c $moved {
    set loc [get_property LOC $c] ; set bel [get_property BEL $c] ; set pins [pinlist $c]
    puts $fh "$c\t[ref_of $c]\t$loc\t$bel\t[join $pins ,]"
    set expect [string map [list "$o_loc($c)/" "$loc/"] $o_pins($c)]
    if {$loc ne [tr_site $o_loc($c) $DY] || $bel ne $o_bel($c) || $pins ne $expect} { log "VERIFY-CELL-MISMATCH $c loc=$loc bel=$bel pins=$pins expected=$expect" ; incr vcell }
}
close $fh
log "cells verified (mismatches): $vcell"
set fh [open $outdir/${name}_nets.tsv w]
set fhn [open $outdir/${name}_nodes.tsv w]
array set now_nodes [list]
foreach n $movednets {
    puts $fh "$n\t[join [get_pins -of_objects $n] ,]\t[get_property ROUTE $n]\t[get_property ROUTE_STATUS $n]"
    set now_nodes($n) [get_nodes -quiet -of_objects $n]
    foreach nd $now_nodes($n) { puts $fhn "$n\t$nd" }
}
close $fh ; close $fhn
set fh [open $outdir/orig_nodes.tsv r]
array set onodes [list]
while {[gets $fh line] >= 0} { lassign [split $line \t] net nd ; lappend onodes($net) $nd }
close $fh
set vnet 0 ; set nnode 0 ; set vfixed 0
foreach n $movednets {
    set orig [expr {[info exists onodes($n)] ? $onodes($n) : {}}]
    set expect [lsort [lmap x $orig { tr_node $x $DY }]]
    set got [lsort $now_nodes($n)]
    incr nnode [llength $got]
    if {$o_status($n) ne "INTRASITE" && ! [get_property IS_ROUTE_FIXED $n]} { incr vfixed }
    if {$got ne $expect || [get_property ROUTE $n] ne $o_route($n)} { log "VERIFY-NET-MISMATCH $n got=$got expected=$expect" ; incr vnet }
    if {[get_property ROUTE_STATUS $n] ne $o_status($n)} { log "VERIFY-NET-STATUS $n [get_property ROUTE_STATUS $n] (original $o_status($n))" ; incr vnet }
}
log "nets verified (mismatches): $vnet; fixed-route flags lost on nets that have routing: $vfixed; routing nodes now: $nnode (original $o_nodes_total)"
set copyslices [lsort -unique [get_sites -of_objects $moved]]
set fh [open $outdir/orig_slice_footprint.txt r] ; set origslices {} ; while {[gets $fh s] >= 0} { lappend origslices $s } ; close $fh
array set cs [list] ; foreach s $copyslices { set cs($s) 1 }
set overlap 0 ; foreach s $origslices { if {[info exists cs($s)]} { incr overlap } }
set fh [open $outdir/${name}_slice_footprint.txt w] ; foreach s $copyslices { puts $fh $s } ; close $fh
set foreign 0
set fh [open $outdir/${name}_foreign_cells_in_copy_slices.txt w]
foreach s $copyslices { foreach c [get_cells -of_objects [get_sites $s]] { if {[lsearch -exact $moved $c] < 0} { incr foreign ; puts $fh "$s\t$c\t[ref_of $c]\t[get_property LOC $c]\t[get_property BEL $c]" } } }
close $fh
log "copy slices [llength $copyslices], original slices [llength $origslices], overlap $overlap, foreign cells inside copy slices $foreign"
report_drc -file $outdir/${name}_drc.rpt
report_timing_summary -file $outdir/${name}_timing_summary.rpt
set unrouted [llength [get_nets -filter {ROUTE_STATUS == UNROUTED || ROUTE_STATUS == CONFLICTS || ROUTE_STATUS == PARTIAL}]]
set fhn2 [open $outdir/${name}_all_route_status.tsv w] ; foreach st {ROUTED INTRASITE NODRIVER UNROUTED CONFLICTS PARTIAL} { puts $fhn2 "$st	[llength [get_nets -quiet -filter "ROUTE_STATUS == $st"]]" } ; close $fhn2
log "nets not fully routed in the whole design: $unrouted"
set vok [expr {$vcell == 0 && $vnet == 0 && $vfixed == 0 && $overlap == 0 && $unrouted == 0}]
log "VERIFY [expr {$vok ? "PASS" : "FAIL"}]"

# ------------------------------------------------------------------ 6. outputs
write_bitstream -force $outdir/${name}.bit
log "bitstream written: $outdir/${name}.bit"
write_checkpoint -force $outdir/${name}_routed.dcp
log "checkpoint written"
log "C1 total time [expr {[clock seconds] - $t_start}] s"
log "C1-BUILD-DONE"
close $fh_log
