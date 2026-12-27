# STA of the 2026-09-17 Zybo image (system_wrapper_apuf_ff_20260917.bit) from its routed checkpoint.
# Read-only: opens the checkpoint, writes tables and timing reports into $OUT, never saves the design.
#
#   vivado -mode batch -nojournal -nolog -notrace -source sta_orig.tcl
#
# Per core (4 APUF lanes g_oi_apuf[0..3].u_oi_core, 4 FF lanes g_ff_apuf[0..3].u_ff_core, the shared
# APUF u_core): every cell with its site, every net with its route, and forced timing paths
# (max = slow corner, min = fast corner, -input_pins -nets):
#   worst_D / worst_C      launch -> arbiter D / C, path chosen by the tool (slowest rail mix)
#   straight_top/bot       launch buffer -> stage i top/bot LUT input I0 (bit = 0, straight) -> arbiter D / C
#   cross_a / cross_b      launch buffer -> alternating rails through input I1 (bit = 1, cross) -> arbiter C / D
# FF lanes only:
#   tap_*                  the same four paths, ending at the tap arbiter feed_q_reg after stage 15
#   sel_top / sel_bot      feed_q_reg/C -> feed_q_reg/Q -> g_stage[32].u_top_mux/I2 resp. u_bot_mux/I2
# The FF select paths need a clock on feed_q_reg/C, so a generated clock (same period as the launch clock)
# is created on every feed_q_reg/C; it changes nothing else because no other path is constrained by it.
set DCP /home/fei-zl-share/fei_space/puf_exp/fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
set OUT [file normalize [file join [file dirname [info script]] out]]
file mkdir $OUT
open_checkpoint $DCP

set fh [open [file join $OUT design_info.txt] w]
puts $fh "checkpoint=$DCP"
puts $fh "dcp_sha256=see extras/rtl/build_manifest.json"
puts $fh "checkpoint_version=[get_property DCP_VERSION [current_design]]"
puts $fh "part=[get_property PART [current_design]]"
foreach c [all_clocks] { puts $fh "clock $c period=[get_property PERIOD $c] waveform=[get_property WAVEFORM $c]" }
puts $fh "generated_clocks_created_on_feed_q_reg/C: tap0..tap3 (divide_by 1 of clk_fpga_0 through ff_launch_r_reg/C, only to make feed_q_reg/C a launch point)"
close $fh

# ---- cores ----------------------------------------------------------------------------------------------
set T system_i/puf_flam_top/inst
set cores {}
foreach k {0 1 2 3} { lappend cores [list apuf_lane$k $T/g_oi_apuf\[$k\].u_oi_core $T/oi_launch_r_reg/C q_reg 0] }
foreach k {0 1 2 3} { lappend cores [list ff_lane$k $T/g_ff_apuf\[$k\].u_ff_core $T/ff_launch_r_reg/C final_q_reg 1] }
lappend cores [list apuf_shared $T/u_core $T/launch_r_reg/C q_reg 0]

set cells_fh [open [file join $OUT cells.tsv] w]
puts $cells_fh "core\tcell\tref_name\tloc\tbel\tinit"
set nets_fh [open [file join $OUT nets.tsv] w]
puts $nets_fh "core\tnet\tdriver\tloads\tsegment\troute"

proc pin_short {p} { string map {"system_i/puf_flam_top/inst/" ""} $p }

foreach entry $cores {
    lassign $entry name base launch arb isff
    puts "** core $name"
    # ---- cells and nets
    foreach c [lsort [get_cells -hier -quiet -filter "NAME =~ ${base}/*"]] {
        set init ""
        if {[string match LUT* [get_property REF_NAME $c]]} { catch {set init [get_property INIT $c]} }
        puts $cells_fh "$name\t[pin_short $c]\t[get_property REF_NAME $c]\t[get_property LOC $c]\t[get_property BEL $c]\t$init"
    }
    foreach n [lsort [get_nets -hier -quiet -filter "NAME =~ ${base}/*"]] {
        set drv [get_pins -quiet -leaf -of $n -filter {DIRECTION == OUT}]
        set loads [get_pins -quiet -leaf -of $n -filter {DIRECTION == IN}]
        set segs [get_nets -quiet -segments $n]
        if {[llength $segs] == 0} { set segs [list $n] }
        foreach s $segs {
            puts $nets_fh "$name\t[pin_short $n]\t[pin_short $drv]\t[lmap l $loads {pin_short $l}]\t[pin_short $s]\t[get_property ROUTE $s]"
        }
    }
    # ---- generated clock for the FF select paths
    if {$isff} {
        create_generated_clock -quiet -name tap$name -source [get_pins $launch] -divide_by 1 [get_pins $base/feed_q_reg/C]
    }
    # ---- forced paths
    set st_top [list -through [get_pins $base/u_launch_top/I0]]
    set st_bot [list -through [get_pins $base/u_launch_bot/I0]]
    set cr_a $st_bot
    set cr_b $st_top
    for {set i 0} {$i < 64} {incr i} {
        lappend st_top -through [get_pins $base/g_stage\[$i\].u_top_mux/I0]
        lappend st_bot -through [get_pins $base/g_stage\[$i\].u_bot_mux/I0]
        if {$i % 2 == 0} {
            lappend cr_a -through [get_pins $base/g_stage\[$i\].u_top_mux/I1]
            lappend cr_b -through [get_pins $base/g_stage\[$i\].u_bot_mux/I1]
        } else {
            lappend cr_a -through [get_pins $base/g_stage\[$i\].u_bot_mux/I1]
            lappend cr_b -through [get_pins $base/g_stage\[$i\].u_top_mux/I1]
        }
    }
    set paths {}
    lappend paths [list worst_D [list -from [get_pins $launch] -to [get_pins $base/$arb/D]]]
    lappend paths [list worst_C [list -from [get_pins $launch] -to [get_pins $base/$arb/C]]]
    lappend paths [list straight_top [concat [list -from [get_pins $launch] -to [get_pins $base/$arb/D]] $st_top]]
    lappend paths [list straight_bot [concat [list -from [get_pins $launch] -to [get_pins $base/$arb/C]] $st_bot]]
    lappend paths [list cross_a [concat [list -from [get_pins $launch] -to [get_pins $base/$arb/C]] $cr_a]]
    lappend paths [list cross_b [concat [list -from [get_pins $launch] -to [get_pins $base/$arb/D]] $cr_b]]
    if {$isff} {
        set tt [lrange $st_top 0 33]      ;# -through u_launch_top/I0 + stages 0..15 (2 list elements each)
        set tb [lrange $st_bot 0 33]
        set ta [lrange $cr_a 0 33]
        set tb2 [lrange $cr_b 0 33]
        lappend paths [list tap_worst_D [list -from [get_pins $launch] -to [get_pins $base/feed_q_reg/D]]]
        lappend paths [list tap_worst_C [list -from [get_pins $launch] -to [get_pins $base/feed_q_reg/C]]]
        lappend paths [list tap_straight_top [concat [list -from [get_pins $launch] -to [get_pins $base/feed_q_reg/D]] $tt]]
        lappend paths [list tap_straight_bot [concat [list -from [get_pins $launch] -to [get_pins $base/feed_q_reg/C]] $tb]]
        lappend paths [list tap_cross_a [concat [list -from [get_pins $launch] -to [get_pins $base/feed_q_reg/C]] $ta]]
        lappend paths [list tap_cross_b [concat [list -from [get_pins $launch] -to [get_pins $base/feed_q_reg/D]] $tb2]]
        lappend paths [list sel_top [list -from [get_pins $base/feed_q_reg/C] -to [get_pins $base/$arb/D] -through [get_pins $base/g_stage\[32\].u_top_mux/I2]]]
        lappend paths [list sel_bot [list -from [get_pins $base/feed_q_reg/C] -to [get_pins $base/$arb/D] -through [get_pins $base/g_stage\[32\].u_bot_mux/I2]]]
    }
    foreach p $paths {
        lassign $p pname args
        foreach corner {max min} {
            set f [file join $OUT ${name}_${pname}_${corner}.rpt]
            set rc [catch {report_timing -max_paths 1 -nworst 1 -input_pins -nets -delay_type $corner -file $f {*}$args} msg]
            if {$rc} {
                set fh2 [open $f w]; puts $fh2 "ERROR $msg"; close $fh2
                puts "!! $name $pname $corner: $msg"
            }
        }
    }
}
close $cells_fh
close $nets_fh
puts "** STA done -> $OUT"
