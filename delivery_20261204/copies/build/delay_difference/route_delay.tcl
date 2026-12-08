lassign $argv dcp tag
open_checkpoint $dcp
set_msg_config -id {Constraints 18-515} -limit 1
set_msg_config -id {Constraints 18-514} -limit 1
set P system_i/puf_flam_top/inst
set n [get_nets $P/g_oi_apuf\[0\].u_oi_core/bot_p\[11\]]
set drv "" ; set load ""
foreach p [get_pins -leaf -of_objects $n] { if {[get_property DIRECTION $p] eq "OUT"} { set drv $p } else { set load $p } }
catch { set_max_delay -datapath_only -from $drv -to $load 1000 }
update_timing
puts "RD-$tag report_timing -route -input_pins:"
puts [report_timing -from $drv -to $load -delay_type max -max_paths 1 -nworst 1 -input_pins -route -return_string]
puts "RD-END"
