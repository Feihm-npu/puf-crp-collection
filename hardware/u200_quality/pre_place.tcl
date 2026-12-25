# Install the same relative cell footprint at each position. Routing is audited
# separately because relative placement alone does not guarantee matched wires.
set monitors [get_cells -quiet -hier -regexp {.*engine/(arrived|discharged)_meta_reg\[[0-9]+\]$}]
if {[llength $monitors] != 32} {error "expected 32 first-stage pulse monitor registers"}
set race_drivers [get_cells -quiet -hier -regexp {.*engine/(challenge|launch|use_feedback|second_pulse|feedback_bit)_reg(\[[0-9]+\])?$}]
if {[llength $race_drivers] < 80} {error "missing challenge or launch driver registers"}
# The measurement controller waits 16 cycles at 100 MHz before inspecting
# the synchronized levels. Reserve 40 ns for the synchronizer and margin.
set_max_delay -datapath_only -from $race_drivers -to $monitors 120.0

for {set p 0} {$p < 16} {incr p} {
    set macro puf_race_$p
    set elements {}
    set cells [get_cells -quiet -hier -regexp [format {.*placement\[%d\]\.race/stage\[[0-9]+\]\.[a-z]+_mux$} $p]]
    if {[llength $cells] != 128} {error "position $p expected 128 LUTs, found [llength $cells]"}
    foreach cell $cells {
        regexp {stage\[([0-9]+)\]\.([a-z]+)_mux$} [get_property NAME $cell] -> s track
        lappend elements $cell X0Y$s
        set_property BEL [expr {$track eq "upper" ? "A6LUT" : "B6LUT"}] $cell
        set_property LOCK_PINS {I0:A1 I1:A2 I2:A3} $cell
    }
    foreach {leaf y} {tap_arbiter 21 final_arbiter 63} {
        set arbiter [get_cells -quiet -hier -regexp [format {.*placement\[%d\]\.race/%s$} $p $leaf]]
        if {[llength $arbiter] != 1} {error "position $p missing $leaf"}
        lappend elements [lindex $arbiter 0] X0Y$y
        set_property BEL AFF $arbiter
    }
    create_macro $macro
    update_macro $macro $elements
}
