lassign $argv dcp tag outdcp
open_checkpoint $dcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set P system_i/puf_flam_top/inst
proc probes {} {
    global P
    set l {}
    foreach spec {g_oi_apuf\[0\].u_oi_core/bot_p\[11\] g_oi_apuf\[0\].u_oi_core/bot_p\[12\] g_oi_apuf\[0\].u_oi_core/top_p\[12\] g_oi_apuf\[1\].u_oi_core/bot_p\[15\] g_oi_apuf\[1\].u_oi_core/top_p\[15\] g_oi_apuf\[2\].u_oi_core/bot_p\[15\] g_oi_apuf\[2\].u_oi_core/top_p\[15\] g_oi_apuf\[3\].u_oi_core/bot_p\[15\] g_oi_apuf\[3\].u_oi_core/top_p\[15\] oi_launch_r_reg_n_0 g_oi_apuf\[0\].u_oi_core/bot_p\[10\] g_oi_apuf\[1\].u_oi_core/bot_p\[14\]} {
        lappend l [get_nets $P/$spec]
    }
    return $l
}
proc constrain {probe} {
    foreach n $probe {
        set drv ""
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "IN"} { catch { set_max_delay -datapath_only -from $drv -to $p 1000 } } }
    }
}
proc delays {label probe} {
    global tag
    update_timing
    set i 0
    foreach n $probe {
        incr i
        set drv ""
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
        set out {}
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "IN"} { set ps [get_timing_paths -from $drv -to $p -delay_type max -max_paths 1 -nworst 1] ; if {[llength $ps]} { lappend out [get_property DATAPATH_NET_DELAY [lindex $ps 0]] } } }
        puts "SI5 $tag $label net#$i: $out"
    }
    flush stdout
}
set probe [probes]
constrain $probe
delays as-routed $probe
set others [get_nets -hier -filter {NAME !~ *g_oi_apuf* && NAME !~ *oi_launch_r_reg_n_0*}]
route_design -unroute -nets $others
write_checkpoint -force $outdcp
close_design
open_checkpoint $outdcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set probe [probes]
constrain $probe
delays reopened-others-unrouted $probe
puts "SI5-END"
