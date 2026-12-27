# Build the Z7010 E1/E2 image built the way of the 2026-09-17 image (bd/build_ff.tcl), without touching the
# original project: same board, same block design (ps7 + PUF AXI4-Lite slave at 0x40000000, FCLK0 100 MHz),
# same default synthesis / implementation settings, same packaging of the RTL as a user IP.
#
#   vivado -mode batch -source bd/build_multi.tcl -log build_multi.log -journal build_multi.jou
#
# Output: /home/fei-zl-share/fei_space/puf_exp/fpga/build_multi_2pass/
#   multi/multi.runs/impl_1/system_wrapper.bit, system_wrapper_routed.dcp, ... ; multi_hw.xsa
set PROJ_DIR  /home/fei-zl-share/fei_space/puf_exp/fpga/build_multi_2pass
set PROJ_NAME multi
set RTL_DIR   /home/fei-zl-share/fei_space/puf_exp/fpga/orig_multi_2pass/rtl
set ORIG_RTL  /home/fei-zl-share/fei_space/puf_exp/fpga/rtl
set IP_ROOT   $PROJ_DIR/ip_repo/puf_orig_multi_1.0
set PART      xc7z010clg400-1
set BOARD     digilentinc.com:zybo-z7-10:1.2
set N64       32
set N16       64

create_project -force pkg $PROJ_DIR/pkg -part $PART
add_files -norecurse [list $RTL_DIR/puf_orig_multi.v $RTL_DIR/puf_orig_chain64.v $RTL_DIR/puf_orig_fsm.v $ORIG_RTL/apuf_core.v]
set_property top puf_orig_multi [current_fileset]
update_compile_order -fileset sources_1
ipx::package_project -root $IP_ROOT -vendor user -library ip -version 1.0 -import_files -force
set_property name puf_orig_multi [ipx::current_core]
set_property display_name "Z7010 E1/E2 PUF placements (configurable 64-stage chain x N64, apuf_core(16) x N16)" [ipx::current_core]
set_property description "Plain-RTL APUF / feed-forward APUF placements of the 2026-09-17 image style behind one AXI4-Lite slave" [ipx::current_core]
set_property taxonomy {/UserIP} [ipx::current_core]
ipx::create_xgui_files [ipx::current_core]
ipx::update_checksums [ipx::current_core]
ipx::save_core [ipx::current_core]
close_project

create_project -force $PROJ_NAME $PROJ_DIR/$PROJ_NAME -part $PART
set_property board_part $BOARD [current_project]
set_property target_language Verilog [current_project]
set_property ip_repo_paths $IP_ROOT [current_project]
update_ip_catalog

create_bd_design "system"
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7:5.5 ps7]
apply_bd_automation -rule xilinx.com:bd_rule:processing_system7 \
    -config {make_external "FIXED_IO, DDR" apply_board_preset "1"} $ps
set_property -dict [list \
    CONFIG.PCW_USE_M_AXI_GP0 {1} \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ {100} \
] $ps

set puf [create_bd_cell -type ip -vlnv user:ip:puf_orig_multi:1.0 puf]
set_property -dict [list CONFIG.N64 $N64 CONFIG.N16 $N16] $puf
apply_bd_automation -rule xilinx.com:bd_rule:axi4 \
    -config {Master "/ps7/M_AXI_GP0" Clk_auto {1}} \
    [get_bd_intf_pins puf/S_AXI]
assign_bd_address
set mas_seg [get_bd_addr_segs ps7/Data/SEG_puf_reg0 -quiet]
puts "PUF_BASEADDR=[get_property OFFSET $mas_seg] RANGE=[get_property RANGE $mas_seg]"
validate_bd_design
save_bd_design

make_wrapper -files [get_files system.bd] -top
add_files -norecurse $PROJ_DIR/$PROJ_NAME/$PROJ_NAME.srcs/sources_1/bd/system/hdl/system_wrapper.v
update_compile_order -fileset sources_1

launch_runs synth_1 -jobs 8
wait_on_run synth_1
if {[get_property STATUS [get_runs synth_1]] ne "synth_design Complete!"} { error "synth failed" }

launch_runs impl_1 -jobs 8
wait_on_run impl_1
set impl_status [get_property STATUS [get_runs impl_1]]
puts "IMPL_STATUS=$impl_status"
if {[string first "route_design Complete" $impl_status] < 0} { error "impl failed: $impl_status" }

launch_runs impl_1 -to_step write_bitstream -jobs 8
wait_on_run impl_1
set bit [glob -nocomplain -directory $PROJ_DIR/$PROJ_NAME/${PROJ_NAME}.runs/impl_1 system_wrapper.bit]
if {[llength $bit] == 0} { error "bitstream not found under impl_1" }
puts "BITSTREAM=[lindex $bit 0]"
write_hw_platform -fixed -include_bit -force $PROJ_DIR/${PROJ_NAME}_hw.xsa
puts "BUILD_DONE_OK"
