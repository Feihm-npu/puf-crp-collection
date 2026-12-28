source [file join [file dirname [info script]] race_routes.tcl]
set positions [race_positions]
set prefix [race_prefix]
set monitors [get_cells -quiet -hier -regexp {.*engine/(arrived|discharged)_meta_reg\[[0-9]+\]$}]
if {[llength $monitors] != 2 * $positions} {error "missing first-stage pulse monitor registers"}
set race_sources [get_cells -quiet -hier -regexp {.*(engine/(active_challenge|active_mode|second_pulse|feedback_bit)_reg(\[[0-9]+\])?|/trim_reg\[[0-9]+\]|^trim_reg\[[0-9]+\]|placement\[[0-9]+\]\.race/launch_register)$}]
if {[llength $race_sources] < 64 + 44 + $positions} {error "missing challenge, trim or launch registers"}
set_max_delay -datapath_only -from $race_sources -to $monitors 120.0

# Every chain starts at the same height, so clock rows fall between the same
# stages. Row 92 puts the clock rows at 149/150 and 209/210 into the two gaps
# set by race_jumps, away from the launch and all five arbiters.
set start_y $race_start_row
set region [get_pblocks -quiet pblock_dynamic_region]
set region_sites {}
if {[llength $region]} {
    foreach site [get_sites -of_objects $region -filter {SITE_TYPE == SLICEL}] {dict set region_sites $site 1}
}
set occupied {}
foreach site [get_sites -quiet -filter {IS_USED && SITE_TYPE == SLICEL}] {dict set occupied $site 1}
# The platform's DDR4 controller sits around columns 54 to 87 at this height,
# so those columns are used only when the others run out.
set columns {}
foreach {from to} {168 88 53 0 87 54} {
    for {set x $from} {$x >= $to} {incr x -1} {lappend columns $x}
}
set anchors {}
foreach x $columns {
    if {[llength $anchors] == $positions} {break}
    set site [get_sites -quiet SLICE_X${x}Y$start_y]
    if {![llength $site] || ![string match CLEL_R_* [get_tiles -of_objects $site]]} {continue}
    set free 1
    for {set y $start_y} {$y < $start_y + $race_rows} {incr y} {
        set name SLICE_X${x}Y$y
        if {[dict exists $occupied $name] || ([llength $region] && ![dict exists $region_sites $name])} {
            set free 0
            break
        }
    }
    if {$free} {lappend anchors $x}
}
if {[llength $anchors] != $positions} {
    error "found only [llength $anchors] compatible race columns for $positions placements"
}

create_pblock puf_race_sites
if {[llength $region]} {set_property PARENT $region [get_pblocks puf_race_sites]}
set_property EXCLUDE_PLACEMENT true [get_pblocks puf_race_sites]
set_property IS_SOFT false [get_pblocks puf_race_sites]
set ranges {}
foreach x $anchors {lappend ranges SLICE_X${x}Y${start_y}:SLICE_X${x}Y[expr {$start_y + $race_rows - 1}]}
resize_pblock puf_race_sites -add $ranges

set layout [race_layout]
set leaves {}
foreach item $layout {lappend leaves [lindex $item 0]}
for {set p 0} {$p < $positions} {incr p} {
    set x [lindex $anchors $p]
    set members [race_cells $prefix $p $leaves]
    foreach item $layout cell $members {
        foreach {leaf row bel pins} $item {break}
        set_property BEL $bel $cell
        if {[llength $pins]} {set_property LOCK_PINS $pins $cell}
        set_property LOC SLICE_X${x}Y[expr {$start_y + $row}] $cell
    }
    add_cells_to_pblock puf_race_sites $members
}

# The tap value is sampled after the first pulse and held in this clocked
# register. The driven stage only needs to settle before the second launch.
set feedback [get_cells -quiet -hier -regexp {.*engine/feedback_bit_reg$}]
set feedback_selects [get_pins -of_objects [get_cells -quiet -hier -regexp {.*placement\[[0-9]+\]\.race/stage\[(8|12|40)\]\.(upper|lower)_(straight|cross)$}] -filter {REF_PIN_NAME == I1}]
if {[llength $feedback] != 1 || [llength $feedback_selects] != 12 * $positions} {
    error "missing registered feedback paths"
}
set_max_delay -datapath_only -from $feedback -to $feedback_selects 40.0
