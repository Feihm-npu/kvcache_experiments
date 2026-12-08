# Slews at the clock and reset pins of the launch register, and the routes that reach them.
lassign $argv dcp tag
open_checkpoint $dcp
set ff system_i/puf_flam_top/inst/oi_launch_r_reg
set fh [open /tmp/opencode/c1/verify/slews_$tag.txt w]
foreach pin [list C R] {
    set p [get_pins $ff/$pin]
    set props [report_property -return_string $p]
    foreach line [split $props "\n"] { if {[regexp -nocase {slew|capacit|DELAY|MAX_DELAY} $line]} { puts $fh "$pin $line" } }
    set n [get_nets -of_objects $p]
    puts $fh "$pin net=[get_property NAME $n] route=[get_property ROUTE $n]"
}
foreach a [get_timing_arcs -of_objects [get_cells $ff]] {
    puts $fh "arc [get_property FROM_PIN $a] -> [get_property TO_PIN $a] ([get_property TYPE $a]) slow_max_rise=[get_property DELAY_SLOW_MAX_RISE $a] slow_max_fall=[get_property DELAY_SLOW_MAX_FALL $a] fast_min_rise=[get_property DELAY_FAST_MIN_RISE $a]"
}
close $fh
puts "SLEWS-END"
