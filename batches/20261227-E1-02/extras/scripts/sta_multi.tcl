# STA of the puf_orig_multi image from its routed checkpoint (read-only).
#   vivado -mode batch -nojournal -nolog -notrace -source sta_multi.tcl -tclargs DCP OUT SHARD NSHARDS
# Per shard: cells_<shard>.tsv (site/BEL/pin map), netdelays_<shard>.tsv (routed delay of every arc of the rail, tap and launch nets,
# four corners, ps, get_net_delays) and four forced timing paths per core (<core>_{straight_top,straight_bot,cross_a,cross_b}_{max,min}.rpt),
# which together contain every rail LUT arc.  Stored-tap register C->Q and select net: report_timing from the C pin of the
# top-level register tap<k>_q_reg[placement], which drives the select of stage b (two launches per measurement).
lassign $argv DCP OUT SHARD NSH
open_checkpoint $DCP
set P system_i/puf/inst
set cf [open $OUT/cells_$SHARD.tsv w]; puts $cf "core\tcell\tref\tsite\tbel\tpins"
set nf [open $OUT/netdelays_$SHARD.tsv w]; puts $nf "core\tnet\tto_pin\tslow_max_ps\tslow_min_ps\tfast_max_ps\tfast_min_ps"
proc rpt {f args} { if {[catch {report_timing -max_paths 1 -nworst 1 -input_pins -no_header -file $f {*}$args} m]} { puts "STAERR $f $m" } }
proc core {name base launch n arb fb} {
    global cf nf OUT
    foreach c [lsort [get_cells -hier -filter "NAME =~ $base/* && IS_PRIMITIVE && REF_NAME != VCC && REF_NAME != GND"]] {
        set pm {}
        foreach bp [get_bel_pins -quiet -of $c] { lappend pm [file tail $bp]=[join [lmap q [get_pins -quiet -of $bp] {file tail $q}] +] }
        puts $cf "$name\t[string range $c [string length $base/] end]\t[get_property REF_NAME $c]\t[get_property LOC $c]\t[get_property BEL $c]\t$pm"
    }
    set nets [get_nets -quiet -of [get_pins -quiet -of [get_cells -hier -filter "NAME =~ $base/* && (REF_NAME =~ LUT* || REF_NAME == FDCE)"] -filter {DIRECTION == OUT}]]
    foreach s $nets {
        foreach d [get_net_delays -quiet -of_objects $s] {
            set to [get_property TO_PIN $d]
            puts $nf "$name\t[file tail $s]\t$to\t[get_property SLOW_MAX $d]\t[get_property SLOW_MIN $d]\t[get_property FAST_MAX $d]\t[get_property FAST_MIN $d]"
        }
    }
    set t [list -through [get_pins $base/u_launch_top/I0]]; set b [list -through [get_pins $base/u_launch_bot/I0]]; set ca $b; set cb $t
    for {set i 0} {$i < $n} {incr i} {
        if {!$fb} { set sb "" ; set o I0; set x I1 } elseif {$i in {40 12 8}} { set sb g_fb_switch. ; set o I1; set x I2 } else { set sb g_switch. ; set o I0; set x I1 }
        set T $base/g_stage\[$i\].${sb}u_top_mux; set B $base/g_stage\[$i\].${sb}u_bot_mux
        lappend t -through [get_pins $T/$o]; lappend b -through [get_pins $B/$o]
        if {$i % 2 == 0} { lappend ca -through [get_pins $T/$x]; lappend cb -through [get_pins $B/$x] } else { lappend ca -through [get_pins $B/$x]; lappend cb -through [get_pins $T/$x] }
    }
    foreach dt {max min} {
        # n is even: the crossing path that enters on the bottom rail (cross_a) ends on the bottom rail, cross_b on the top rail
        foreach {pn thr e} [list straight_top $t D straight_bot $b C cross_a $ca C cross_b $cb D] { rpt $OUT/${name}_${pn}_$dt.rpt -delay_type $dt -from $launch {*}$thr -to [get_pins $base/$arb/$e] }
        if {$fb} { foreach {tap st} {tap1 40 tap2 12 tap3 8} { foreach r {top bot} {
            rpt $OUT/${name}_sel_${tap}_${r}_$dt.rpt -delay_type $dt -from [get_pins $::P/${tap}_q_reg\[[scan [string range $name 6 end] %d]\]/C] -through [get_pins $base/g_stage\[$st\].g_fb_switch.u_${r}_mux/I0]
        } } }
    }
}
set L0 [get_pins $P/u_fsm0/launch_reg/C]; set L1 [get_pins $P/u_fsm1/launch_reg/C]
if {$SHARD == 0} { report_timing -delay_type max -through [get_nets $P/challenge_q*] -from [get_clocks] -max_paths 1 -file $OUT/challenge_path.rpt
  foreach k {0 1} { report_timing -delay_type max -from [get_pins $P/u_fsm$k/arb_clr_reg/C] -to [get_pins -hier -filter "REF_PIN_NAME == CLR && NAME =~ $P/g_pos*"] -max_paths 1 -no_header -file $OUT/arb_clr${k}_max.rpt } }
set J {}
for {set k 0} {$k < 32} {incr k} { lappend J [list pos64_[format %02d $k] $P/g_pos64\[$k\].u_chain $L0 64 final_q_reg 1] }
for {set k 0} {$k < 64} {incr k} { lappend J [list pos16_[format %02d $k] $P/g_pos16\[$k\].u_core16 $L1 16 q_reg 0] }
set lim [expr {[info exists ::env(STA_LIMIT)] ? $::env(STA_LIMIT) : [llength $J]}]; set done 0
for {set j $SHARD} {$j < [llength $J]} {incr j $NSH} { core {*}[lindex $J $j]; if {[incr done] >= $lim} break }
close $cf; close $nf; puts STA_OK
