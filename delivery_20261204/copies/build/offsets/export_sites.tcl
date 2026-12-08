# Export what the offset scan needs from the 0917 routed checkpoint: every SLICE site with its tile and
# tile type, every tile with its type, and the cells / routing tiles of the moved set.
lassign $argv dcp outdir
open_checkpoint $dcp
set fh [open $outdir/slices.tsv w]
foreach s [get_sites -filter {SITE_TYPE =~ SLICE*}] {
    set tile [get_tiles -of_objects $s]
    puts $fh "$s\t[get_property SITE_TYPE $s]\t$tile\t[get_property TYPE $tile]"
}
close $fh
set fh [open $outdir/tiles_all.tsv w]
foreach t [get_tiles] { puts $fh "$t\t[get_property TYPE $t]" }
close $fh
set P system_i/puf_flam_top/inst
set moved [get_cells -hier -regexp {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/.*|oi_launch_r_reg|oi_launch_r_i_1)$}]
set fh [open $outdir/moved_cells.tsv w]
foreach c [lsort $moved] { puts $fh "$c\t[get_property LOC $c]\t[get_property BEL $c]\t[get_property REF_NAME $c]" }
close $fh
set nets [concat [get_nets -hier -regexp {system_i/puf_flam_top/inst/(g_oi_apuf\[[0-3]\]\.u_oi_core/(top_p|bot_p)\[[0-9]+\]|g_oi_apuf\[[0-3]\]\.u_oi_core/(top_final|bot_final))$}] [get_nets -of_objects [get_pins -of_objects [get_cells $P/oi_launch_r_reg] -filter {DIRECTION == OUT}]]]
set fh [open $outdir/moved_nodes.tsv w]
foreach n $nets { foreach nd [get_nodes -quiet -of_objects $n] { puts $fh "$nd" } }
close $fh
puts "OFFSET-EXPORT cells [llength $moved] nets [llength $nets]"
puts "OFFSET-EXPORT-END"
