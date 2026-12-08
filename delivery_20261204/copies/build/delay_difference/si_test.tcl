set dcp  /home/fei-zl-share/fei_space/puf_exp/fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
open_checkpoint $dcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set P system_i/puf_flam_top/inst
proc nbyre {re} { return [get_nets -hier -regexp $re] }
set movednets [concat [lsort [nbyre {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(top_p|bot_p)\[[0-9]+\]|g_oi_apuf\[[0-3]\]\.u_oi_core/(top_final|bot_final))$}]] [list [get_nets -of_objects [get_pins -of_objects [get_cells $P/oi_launch_r_reg] -filter {DIRECTION == OUT}]]]]
# the 13 nets whose delay differed, plus a control
set probe [list [get_nets $P/g_oi_apuf\[0\].u_oi_core/bot_p\[11\]] [get_nets $P/g_oi_apuf\[0\].u_oi_core/top_p\[12\]] [get_nets $P/g_oi_apuf\[1\].u_oi_core/top_p\[15\]] [get_nets $P/g_oi_apuf\[0\].u_oi_core/bot_p\[10\]] [lindex $movednets end]]
foreach n $probe {
    set drv ""
    foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
    foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "IN"} { catch { set_max_delay -datapath_only -from $drv -to $p 1000 } } }
}
proc delays {label} {
    global probe
    update_timing
    set out {}
    foreach n $probe {
        set drv ""
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } }
        foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "IN"} { set ps [get_timing_paths -from $drv -to $p -delay_type max -max_paths 1 -nworst 1] ; if {[llength $ps]} { lappend out "[get_property DATAPATH_NET_DELAY [lindex $ps 0]]" } } }
    }
    puts "SITEST $label: $out"
}
delays as-routed
# isolate: unroute every net that is not in the moved set
set others [get_nets -hier -filter {NAME !~ *g_oi_apuf* && NAME !~ *oi_launch_r_reg_n_0*}]
puts "SITEST unrouting [llength $others] other nets"
route_design -unroute -nets $others
delays others-unrouted
route_design
delays others-rerouted
puts "SITEST-END"
