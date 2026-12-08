lassign $argv dcp tag
open_checkpoint $dcp
puts "DM-BEGIN $tag"
puts [report_delay_model -all -return_string]
puts "DM-END"
