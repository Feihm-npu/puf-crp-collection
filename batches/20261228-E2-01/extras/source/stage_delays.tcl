# Delays of the timing model for every race net and stage LUT, in ps.
# Usage: vivado -mode batch -source stage_delays.tcl -tclargs ROUTED_DCP OUT_TSV POSITION...
# A query takes about 70 ms per net in a design with only this kernel, so give
# the few positions to compare. All of them have the same relative routes.
source [file join [file dirname [file normalize [info script]]] race_routes.tcl]
open_checkpoint [lindex $argv 0]
set out [open [lindex $argv 1] w]
puts $out "position\tkind\tfrom\tto\tpin\tfast_min\tfast_max\tslow_min\tslow_max"
set prefix [race_prefix]
set leaves [race_driver_leaves]
foreach position [lrange $argv 2 end] {
    set cells [race_cells $prefix $position $leaves]
    foreach leaf $leaves net [race_nets $cells] {
        foreach delay [get_net_delays -of_objects $net] {
            if {![regexp {\.race/(.*)/([^/]+)$} [get_property TO_PIN $delay] -> cell pin]} {continue}
            set row [list $position net $leaf $cell $pin]
            foreach field {FAST_MIN FAST_MAX SLOW_MIN SLOW_MAX} {lappend row [get_property $field $delay]}
            puts $out [join $row "\t"]
        }
    }
    foreach leaf $leaves cell $cells {
        foreach arc [get_timing_arcs -quiet -of_objects $cell -filter {TYPE == combinational}] {
            regexp {([^/]+)$} [get_property FROM_PIN $arc] -> pin
            set row [list $position lut $leaf $leaf $pin]
            foreach field {DELAY_FAST_MIN_RISE DELAY_FAST_MAX_RISE DELAY_SLOW_MIN_RISE DELAY_SLOW_MAX_RISE} {
                lappend row [expr {round(1000 * [get_property $field $arc])}]
            }
            puts $out [join $row "\t"]
        }
    }
    flush $out
    puts "position $position done"
}
close $out
