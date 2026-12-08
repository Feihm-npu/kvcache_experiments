lassign $argv dcp tag
open_checkpoint $dcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set P system_i/puf_flam_top/inst
set probe [list [get_nets $P/g_oi_apuf\[0\].u_oi_core/bot_p\[11\]] [get_nets $P/g_oi_apuf\[0\].u_oi_core/bot_p\[10\]] [get_nets $P/g_oi_apuf\[3\].u_oi_core/top_p\[15\]] [get_nets $P/oi_launch_r_reg_n_0]]
foreach n $probe {
    set drv ""
    foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
    foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "IN"} { catch { set_max_delay -datapath_only -from $drv -to $p 1000 } } }
}
proc delays {label} {
    global probe tag
    update_timing
    set out {}
    foreach n $probe {
        set drv ""
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "IN"} { set ps [get_timing_paths -from $drv -to $p -delay_type max -max_paths 1 -nworst 1] ; if {[llength $ps]} { lappend out [get_property DATAPATH_NET_DELAY [lindex $ps 0]] } } }
    }
    puts "SI4 $tag $label: $out"
    flush stdout
}
delays as-routed
set others [get_nets -hier -filter {NAME !~ *g_oi_apuf* && NAME !~ *oi_launch_r_reg_n_0*}]
update_timing -full
delays as-routed-full-update
route_design -unroute -nets $others
update_timing -full
delays others-unrouted-full
puts "SI4-END"
