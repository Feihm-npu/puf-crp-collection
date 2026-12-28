# Rows are relative to the first row of a placement. The upper rail starts in
# row 0 and the lower rail is the same layout three rows higher. The launch
# register of both rails sits in row 1. Stages are two rows apart. Two more rows
# are skipped before the stages in race_jumps, so that both rails cross a clock
# row between the same two stages.
set race_rows 136
set race_start_row 92
set race_rail_spacing 3
set race_jumps {27 56}
# Net index on which each arbiter sits, in the order used by race_cell.sv.
set race_arbiter_outputs {25 9 5 16 64}

proc race_positions {} {
    set drivers [get_cells -quiet -hier -regexp {.*placement\[[0-9]+\]\.race/launch_register$}]
    if {![llength $drivers]} {error "missing race placements"}
    return [llength $drivers]
}

# Row of the upper cells of a stage.
proc race_stage_row {stage} {
    global race_jumps
    set row [expr {2 + 2 * $stage}]
    foreach jump $race_jumps {if {$stage >= $jump} {incr row 2}}
    return $row
}

# Return {cell row bel pins} for every placed cell of a position.
proc race_layout {} {
    global race_arbiter_outputs race_rail_spacing
    set trim_pins {I0:A1 I1:A2 I2:A3 I3:A4 I4:A5 I5:A6}
    set layout [list [list launch_register 1 GFF {}]]
    foreach rail {upper lower} {
        set offset [expr {$rail eq "upper" ? 0 : $race_rail_spacing}]
        lappend layout [list launch_${rail}_trim/delay_lut $offset A6LUT $trim_pins]
        for {set s 0} {$s < 64} {incr s} {
            set row [expr {[race_stage_row $s] + $offset}]
            lappend layout [list "stage\[$s\].${rail}_join" $row A6LUT {I0:A5 I1:A6}]
            lappend layout [list "stage\[$s\].${rail}_straight" $row B6LUT {I0:A4 I1:A1}]
            lappend layout [list "stage\[$s\].${rail}_cross" $row C6LUT {I0:A6 I1:A1}]
        }
        # An arbiter sits one row below the stage that drives it.
        for {set a 0} {$a < 5} {incr a} {
            set prefix "arbiters\[$a\].arbiter"
            set row [expr {[race_stage_row [expr {[lindex $race_arbiter_outputs $a] - 1}]] - 1 + $offset}]
            lappend layout [list $prefix/${rail}_buffer $row H6LUT {I0:A6}]
            lappend layout [list "$prefix/trims\[0\].${rail}_trim/delay_lut" $row G6LUT $trim_pins]
            lappend layout [list "$prefix/trims\[1\].${rail}_trim/delay_lut" $row F6LUT $trim_pins]
            if {$rail eq "lower"} {
                lappend layout [list $prefix/arbiter $row HFF {}]
                lappend layout [list $prefix/arrival_lut $row E6LUT {I0:A5 I1:A2}]
                lappend layout [list $prefix/discharge_lut $row E5LUT {I0:A5 I1:A2}]
            }
        }
    }
    return $layout
}

# The hierarchical name in front of placement[p].
proc race_prefix {} {
    set cell [lindex [get_cells -hier -regexp {.*placement\[0\]\.race/launch_register$}] 0]
    if {![regexp {^(.*)placement\[0\]\.race/launch_register$} [get_property NAME $cell] -> prefix]} {
        error "could not identify the race hierarchy"
    }
    return $prefix
}

# The cells of one position, in the order of the given names.
proc race_cells {prefix position leaves} {
    set names {}
    foreach leaf $leaves {lappend names "${prefix}placement\[$position\].race/$leaf"}
    set cells [get_cells -quiet $names]
    if {[llength $cells] != [llength $leaves]} {error "position $position is missing race cells"}
    foreach name $names found [get_property NAME $cells] {
        if {$found ne $name} {error "race cells are out of order at $name"}
    }
    return $cells
}

# Every net between the launch register and an arbiter input, by driver.
proc race_driver_leaves {} {
    set leaves {}
    foreach item [race_layout] {
        set leaf [lindex $item 0]
        if {[regexp {(launch_register|_(straight|cross|join|buffer)|delay_lut)$} $leaf]} {lappend leaves $leaf}
    }
    return $leaves
}

# Name of the fixed route for the net driven by a cell.
proc race_route_kind {leaf} {
    global race_arbiter_outputs race_jumps
    if {$leaf eq "launch_register"} {return launch}
    if {[regexp {/(upper|lower)_buffer$} $leaf -> rail]} {return buffer_$rail}
    if {[string match {*trims\[0\]*} $leaf]} {return trim0}
    if {[string match {*trims\[1\]*} $leaf]} {return [expr {[string match *upper_trim* $leaf] ? "data" : "clock"}]}
    if {[regexp {_straight$} $leaf]} {return straight}
    if {[regexp {\.(upper|lower)_cross$} $leaf -> rail]} {return cross_$rail}
    if {[regexp {^launch_(upper|lower)_trim/} $leaf]} {
        set net 0
    } elseif {[regexp {^stage\[([0-9]+)\]\.(upper|lower)_join$} $leaf -> s]} {
        set net [expr {$s + 1}]
    } else {
        error "unexpected race cell $leaf"
    }
    if {$net == 64} {return end}
    if {[lsearch -exact $race_jumps $net] >= 0} {return rail_jump}
    if {[lsearch -exact $race_arbiter_outputs $net] >= 0} {return rail_tap}
    return rail
}

# The nets driven by the given cells, in the same order.
proc race_nets {cells} {
    set pins [get_pins -quiet -of_objects $cells -filter {DIRECTION == OUT}]
    set nets [get_nets -quiet -of_objects $pins]
    if {[llength $pins] != [llength $cells] || [llength $nets] != [llength $cells]} {
        error "a race cell does not drive exactly one net of its own"
    }
    return $nets
}
