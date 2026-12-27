# Build the expanded single-board experiment image without overwriting build/.
set PROJ_DIR  /home/fei-zl-share/fei_space/puf_exp/fpga/build_ff
set PROJ_NAME puf_variants
set RTL_DIR   /home/fei-zl-share/fei_space/puf_exp/fpga/rtl
set IP_ROOT   $PROJ_DIR/ip_repo/puf_flam_top_1.0
set PART      xc7z010clg400-1
set BOARD     digilentinc.com:zybo-z7-10:1.2

create_project -force pkg $PROJ_DIR/pkg -part $PART
add_files -norecurse [glob $RTL_DIR/*.v]
set_property top puf_flam_top [current_fileset]
update_compile_order -fileset sources_1
ipx::package_project -root $IP_ROOT -vendor user -library ip -version 1.1 -import_files -force
set_property name puf_flam_top [ipx::current_core]
set_property display_name "PUF Variants AXI4-Lite" [ipx::current_core]
set_property description "APUF, XOR APUF, feed-forward APUF, 4x4 PUF, and TP-DOA" [ipx::current_core]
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

set puf [create_bd_cell -type ip -vlnv user:ip:puf_flam_top:1.1 puf_flam_top]
apply_bd_automation -rule xilinx.com:bd_rule:axi4 \
    -config {Master "/ps7/M_AXI_GP0" Clk_auto {1}} \
    [get_bd_intf_pins puf_flam_top/S_AXI]
assign_bd_address
set mas_seg [get_bd_addr_segs ps7/Data/SEG_puf_flam_top_reg0 -quiet]
puts "PUF_BASEADDR=[get_property OFFSET $mas_seg] RANGE=[get_property RANGE $mas_seg]"
validate_bd_design
save_bd_design

make_wrapper -files [get_files system.bd] -top
add_files -norecurse $PROJ_DIR/$PROJ_NAME/$PROJ_NAME.srcs/sources_1/bd/system/hdl/system_wrapper.v
update_compile_order -fileset sources_1

launch_runs synth_1 -jobs 4
wait_on_run synth_1
if {[get_property STATUS [get_runs synth_1]] ne "synth_design Complete!"} { error "synth failed" }

launch_runs impl_1 -jobs 4
wait_on_run impl_1
set impl_status [get_property STATUS [get_runs impl_1]]
puts "IMPL_STATUS=$impl_status"
if {[string first "route_design Complete" $impl_status] < 0} { error "impl failed: $impl_status" }

launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
set bit [glob -nocomplain -directory $PROJ_DIR/$PROJ_NAME/${PROJ_NAME}.runs/impl_1 system_wrapper.bit]
if {[llength $bit] == 0} { error "bitstream not found under impl_1" }
puts "BITSTREAM=[lindex $bit 0]"
write_hw_platform -fixed -include_bit -force $PROJ_DIR/puf_variants_hw.xsa
puts "BUILD_DONE_OK"
