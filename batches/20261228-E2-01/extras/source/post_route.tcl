set script_dir [file dirname [info script]]
source [file join $script_dir race_routes.tcl]
source [file join $script_dir race_recipe.tcl]
set positions [race_positions]
set status [report_route_status -return_string]
set status_file [open puf_route_status.rpt w]
puts $status_file $status
close $status_file
if {![regexp {nets with routing errors[. ]*:[[:space:]]+0[[:space:]]} $status]} {
    error "routing has errors; see puf_route_status.rpt"
}

# A fixed route names every node from the driver on, relative to the driver.
# Two nets with the same route tree and the same relative cell position
# therefore use the same relative wires. This returns the tree with its
# branches in a fixed order.
proc race_route_tree {words position} {
    upvar 1 $position i
    set node [lindex $words $i]
    incr i
    set branches {}
    while {$i < [llength $words] && [lindex $words $i] ne "\}"} {
        if {[lindex $words $i] eq "\{"} {
            incr i
            lappend branches [race_route_tree $words i]
            incr i
        } else {
            lappend branches [race_route_tree $words i]
        }
    }
    return [list $node [lsort $branches]]
}
proc race_route_shape {route} {
    set words [regexp -all -inline {[^{}[:space:]]+|[{}]} $route]
    set i [expr {[lindex $words 0] eq "\{"}]
    return [race_route_tree $words i]
}
set prefix [race_prefix]
set leaves [race_driver_leaves]
set shapes {}
foreach leaf $leaves {lappend shapes [race_route_shape $race_route([race_route_kind $leaf])]}
set report [open puf_placement_routes.tsv w]
puts $report "position\tcell\tloc\tbel\tfixed\troute"
for {set p 0} {$p < $positions} {incr p} {
    set cells [race_cells $prefix $p $leaves]
    set nets [race_nets $cells]
    set relative {}
    foreach leaf $leaves shape $shapes loc [get_property LOC $cells] bel [get_property BEL $cells] \
            route [get_property ROUTE $nets] fixed [get_property IS_ROUTE_FIXED $nets] status [get_property ROUTE_STATUS $nets] {
        if {![regexp {^SLICE_X([0-9]+)Y([0-9]+)$} $loc -> x y]} {error "position $p: $leaf is not placed in a slice"}
        if {$leaf eq [lindex $leaves 0]} {set x0 $x; set y0 $y}
        if {$fixed != 1 || $status ne "ROUTED"} {error "position $p: the route of $leaf is not fixed and complete"}
        if {[race_route_shape $route] ne $shape} {error "position $p: the route of $leaf differs from the recipe"}
        lappend relative [list $leaf [expr {$x - $x0}] [expr {$y - $y0}] $bel]
        puts $report "$p\t$leaf\t$loc\t$bel\t$fixed\t$route"
    }
    if {$p == 0} {set reference $relative}
    if {$relative ne $reference} {error "position $p: a race cell is placed differently from position 0"}
}
close $report

set timing [open puf_feedback_timing.tsv w]
puts $timing "stage\tmax_delay_ns\tworst_slack_ns"
foreach stage {8 12 40} {
    set pathfile puf_feedback_stage_${stage}.rpt
    set endpoints [get_pins -of_objects [get_cells -quiet -hier -regexp [format {.*placement\[[0-9]+\]\.race/stage\[%d\]\.(upper|lower)_(straight|cross)$} $stage]] -filter {REF_PIN_NAME == I1}]
    set from [get_cells -quiet -hier -regexp {.*engine/feedback_bit_reg$}]
    set paths [get_timing_paths -quiet -from $from -to $endpoints -max_paths 1]
    set slack ""
    if {[llength $paths]} {set slack [get_property SLACK [lindex $paths 0]]}
    puts $timing "$stage\t40.0\t$slack"
    report_timing -from $from -to $endpoints -max_paths [expr {4 * $positions}] -file $pathfile
}
close $timing
report_timing_summary -file puf_timing_summary.rpt

# Delays of the timing model at position 0. A net query takes about a second in
# the full design, so stage 10 stands for the regular stages. The others are
# next to the clock rows or at the end.
if {[catch {
    set delay_report [open puf_race_delays.tsv w]
    puts $delay_report "cell\tpin\tfast_min_ps\tfast_max_ps\tslow_min_ps\tslow_max_ps"
    foreach leaf $leaves net [race_nets [race_cells $prefix 0 $leaves]] {
        if {[regexp {^stage\[([0-9]+)\]} $leaf -> stage] && [lsearch -exact {10 26 27 55 56 63} $stage] < 0} {continue}
        if {[regexp {^arbiters\[[0-3]\]} $leaf]} {continue}
        foreach delay [get_net_delays -of_objects $net] {
            regexp {\.race/(.*)/([^/]+)$} [get_property TO_PIN $delay] -> cell pin
            set values [list $cell $pin]
            foreach field {FAST_MIN FAST_MAX SLOW_MIN SLOW_MAX} {lappend values [get_property $field $delay]}
            puts $delay_report [join $values "\t"]
        }
    }
    close $delay_report
} message]} {puts "WARNING: race delay report is incomplete: $message"}
