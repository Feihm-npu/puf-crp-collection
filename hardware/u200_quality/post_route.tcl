set report [open puf_placement_routes.tsv w]
puts $report "position\tstage\trole\tloc\tbel\troute"
for {set p 0} {$p < 16} {incr p} {
    set cells [lsort [get_cells -quiet -hier -regexp [format {.*placement\[%d\]\.race/(stage\[[0-9]+\]\.[a-z]+_mux|[a-z]+_arbiter)$} $p]]]
    if {[llength $cells] != 130} {error "position $p expected 130 race cells, found [llength $cells]"}
    foreach cell $cells {
        set name [get_property NAME $cell]
        set s arbiter
        if {![regexp {stage\[([0-9]+)\]\.([a-z]+)_mux$} $name -> s role]} {
            set role [lindex [split $name /] end]
            set s [expr {$role eq "tap_arbiter" ? 21 : 63}]
        }
        set loc [get_property LOC $cell]
        set bel [get_property BEL $cell]
        set out_pin [get_pins -of_objects $cell -filter {DIRECTION == OUT}]
        set net [get_nets -quiet -segments -of_objects $out_pin]
        set pips [lsort -unique [get_pips -quiet -of_objects $net]]
        if {$loc eq "" || $bel eq ""} {error "unplaced cell: $name"}
        puts $report "$p\t$s\t$role\t$loc\t$bel\t[join $pips { }]"
    }
}
close $report
