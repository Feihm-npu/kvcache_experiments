# Phase 2 of the offset scan: for every candidate of scan_offsets.py, does each routing wire of the moved
# nets exist in its translated tile? A tile of the same type can still lack wires (edges, clock-region
# boundaries, special columns), so this is checked wire by wire.
lassign $argv dcp nodes_file dy_list out_file
open_checkpoint $dcp
set fh [open $nodes_file r]; set nodes [split [string trim [read $fh]] "\n"]; close $fh
foreach nd $nodes {
    lassign [split $nd "/"] tile wire
    dict lappend need $tile $wire
}
set dy_values [split [string trim [read [open $dy_list r]]] " "]
set out [open $out_file w]
puts $out "dY\ttiles\ttiles_missing\twires\twires_missing\tfirst_missing"
foreach dy $dy_values {
    set tiles_missing 0; set wires 0; set missing 0; set first {}
    foreach tile [lsort [dict keys $need]] {
        regexp {_X([0-9]+)Y([0-9]+)$} $tile -> x y
        set target [regsub {_X([0-9]+)Y([0-9]+)$} $tile "_X${x}Y[expr {$y + $dy}]"]
        set have [get_nodes -quiet -of_objects [get_tiles -quiet $target]]
        if {![llength $have]} { incr tiles_missing; continue }
        array set seen [list]
        foreach nd $have { set seen([lindex [split $nd "/"] 1]) 1 }
        foreach wire [dict get $need $tile] {
            incr wires
            if {![info exists seen($wire)]} { incr missing; if {![llength $first]} { lappend first "$tile/$wire" } }
        }
    }
    puts $out "$dy\t[dict size $need]\t$tiles_missing\t$wires\t$missing\t$first"
}
close $out
puts "PHASE2-END"
