lassign $argv dcp tag outdcp
open_checkpoint $dcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set P system_i/puf_flam_top/inst
set keep {}
foreach spec {g_oi_apuf\[0\].u_oi_core/bot_p\[11\] oi_launch_r_reg_n_0 g_oi_apuf\[1\].u_oi_core/top_p\[15\] g_oi_apuf\[0\].u_oi_core/bot_p\[10\]} { lappend keep [get_nets $P/$spec] }
set_property IS_ROUTE_FIXED 0 [get_nets -hier]
set all [get_nets -hier]
set others {}
foreach n $all { if {[lsearch -exact $keep $n] < 0} { lappend others $n } }
puts "SI7 $tag total nets [llength $all], keep [llength $keep], unrouting [llength $others]"
route_design -unroute -nets $others
set leaf [get_nets -hier -segments]
puts "SI7 $tag leaf nets: [llength $leaf]; ROUTED: [llength [get_nets $leaf -filter {ROUTE_STATUS == ROUTED}]]; UNROUTED: [llength [get_nets $leaf -filter {ROUTE_STATUS == UNROUTED}]]; CONFLICTS: [llength [get_nets $leaf -filter {ROUTE_STATUS =~ CONFLICTS*}]]"
foreach n $keep { foreach s [get_nets $n -segments] { puts "SI7 $tag keep net [get_property NAME $s] status=[get_property ROUTE_STATUS $s] nodes=[llength [get_nodes -quiet -of_objects $s]]" } }
write_checkpoint -force $outdcp
close_design
open_checkpoint $outdcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set probe {}
foreach spec {g_oi_apuf\[0\].u_oi_core/bot_p\[11\] oi_launch_r_reg_n_0 g_oi_apuf\[1\].u_oi_core/top_p\[15\] g_oi_apuf\[0\].u_oi_core/bot_p\[10\]} { lappend probe [get_nets $P/$spec] }
foreach n $probe { catch { set_max_delay -datapath_only -from [get_pins -leaf -of_objects $n -filter {DIRECTION == OUT}] -to [get_pins -leaf -of_objects $n -filter {DIRECTION == IN}] 1000 } }
update_timing -full
set i 0
foreach n $probe {
    incr i
    set drv [get_pins -leaf -of_objects $n -filter {DIRECTION == OUT}]
    set out {}
    foreach p [get_pins -leaf -of_objects $n -filter {DIRECTION == IN}] { set ps [get_timing_paths -from $drv -to $p -delay_type max -max_paths 1 -nworst 1] ; if {[llength $ps]} { lappend out [get_property DATAPATH_NET_DELAY [lindex $ps 0]] } }
    puts "SI7 $tag fully-isolated net#$i: $out"
}
puts "SI7-END"
