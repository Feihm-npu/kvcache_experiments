set dcp  /home/fei-zl-share/fei_space/puf_exp/fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
open_checkpoint $dcp
set fh [open /tmp/opencode/c1/verify/tile_rows.tsv w]
foreach x {8 9 10 11 12 13 14} {
    foreach t [get_tiles -quiet -filter "NAME =~ *_X${x}Y*"] {
        set nm [get_property NAME $t]
        if {![regexp {_X[0-9]+Y([0-9]+)$} $nm -> y]} { continue }
        puts $fh "$x\t$y\t$nm\t[get_property TYPE $t]"
    }
}
close $fh
puts "ROWS-END"
