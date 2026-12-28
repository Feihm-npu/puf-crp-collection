set source_dir [file dirname [file normalize [info script]]]
set part xcu200-fsgd2104-2-e
create_project -force packaging ./packaging -part $part
add_files [glob $source_dir/*.sv]
set_property top puf_quality [current_fileset]
update_compile_order -fileset sources_1

ipx::package_project -root_dir ./ip -vendor user.org -library kernel -taxonomy /KernelIP -import_files
set core [ipx::current_core]
set_property name puf_quality $core
set_property sdx_kernel true $core
set_property sdx_kernel_type rtl $core
ipx::associate_bus_interfaces -busif s_axi_control -clock ap_clk $core
set map [ipx::get_memory_maps s_axi_control -of_objects $core]
set block [ipx::get_address_blocks -of_objects $map]
set_property range 4096 $block
set_property supported_families {} $core
set_property auto_family_support_level level_2 $core
ipx::update_checksums $core
ipx::save_core $core
package_xo -force -xo_path ./puf_quality.xo -kernel_name puf_quality -ip_directory ./ip -kernel_xml $source_dir/kernel.xml
