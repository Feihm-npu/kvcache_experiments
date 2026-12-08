lassign $argv dcp tag
open_checkpoint $dcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set P system_i/puf_flam_top/inst
set probe {}
foreach spec {g_oi_apuf\[0\].u_oi_core/bot_p\[11\] g_oi_apuf\[0\].u_oi_core/bot_p\[12\] g_oi_apuf\[0\].u_oi_core/top_p\[12\] g_oi_apuf\[1\].u_oi_core/bot_p\[15\] g_oi_apuf\[1\].u_oi_core/top_p\[15\] g_oi_apuf\[2\].u_oi_core/bot_p\[15\] g_oi_apuf\[2\].u_oi_core/top_p\[15\] g_oi_apuf\[3\].u_oi_core/bot_p\[15\] g_oi_apuf\[3\].u_oi_core/top_p\[15\] oi_launch_r_reg_n_0 g_oi_apuf\[0\].u_oi_core/bot_p\[10\]} {
    lappend probe [get_nets $P/$spec]
}
foreach n $probe { catch { set_max_delay -datapath_only -from [get_pins -leaf -of_objects $n -filter {DIRECTION == OUT}] -to [get_pins -leaf -of_objects $n -filter {DIRECTION == IN}] 1000 } }
update_timing -full
set i 0
foreach n $probe {
    incr i
    set drv [get_pins -leaf -of_objects $n -filter {DIRECTION == OUT}]
    set out {}
    foreach p [get_pins -leaf -of_objects $n -filter {DIRECTION == IN}] { set ps [get_timing_paths -from $drv -to $p -delay_type max -max_paths 1 -nworst 1] ; if {[llength $ps]} { lappend out [get_property DATAPATH_NET_DELAY [lindex $ps 0]] } }
    puts "FL $tag before net#$i fixed=[get_property IS_ROUTE_FIXED $n]: $out"
}
set moved [get_nets -hier -regexp {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(top_p|bot_p)\[[0-9]+\]|g_oi_apuf\[[0-3]\]\.u_oi_core/(top_final|bot_final))$}]
lappend moved [get_nets -of_objects [get_pins -of_objects [get_cells $P/oi_launch_r_reg] -filter {DIRECTION == OUT}]]
puts "FL $tag moved nets [llength $moved]; fixed among them: [llength [get_nets $moved -filter {IS_ROUTE_FIXED}]]"
if {[get_property IS_ROUTE_FIXED [lindex $probe 0]]} {
    set_property IS_ROUTE_FIXED 0 $moved
    update_timing -full
    set i 0
    foreach n $probe {
        incr i
        set drv [get_pins -leaf -of_objects $n -filter {DIRECTION == OUT}]
        set out {}
        foreach p [get_pins -leaf -of_objects $n -filter {DIRECTION == IN}] { set ps [get_timing_paths -from $drv -to $p -delay_type max -max_paths 1 -nworst 1] ; if {[llength $ps]} { lappend out [get_property DATAPATH_NET_DELAY [lindex $ps 0]] } }
        puts "FL $tag after-clearing-fixed net#$i: $out"
    }
}
puts "FL-END"
