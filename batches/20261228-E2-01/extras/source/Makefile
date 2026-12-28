SOURCE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BUILD ?= $(SOURCE)/build
VIVADO ?= /opt/Xilinx/Vivado/2020.2/bin
VITIS ?= /opt/Xilinx/Vitis/2020.2/bin
XRT ?= /opt/xilinx/xrt
PLATFORM ?= /opt/xilinx/platforms/xilinx_u200_xdma_201830_2/xilinx_u200_xdma_201830_2.xpfm

.PHONY: all image host test test-engine test-registers test-race-cell
all: image host
image: $(BUILD)/puf_quality.xclbin
host: $(BUILD)/collect

$(BUILD):
	mkdir -p "$@"

$(BUILD)/puf_quality.xo: $(wildcard $(SOURCE)/*.sv) $(SOURCE)/kernel.xml $(SOURCE)/package.tcl | $(BUILD)
	cd "$(BUILD)" && "$(VIVADO)/vivado" -mode batch -nojournal -nolog -source "$(SOURCE)/package.tcl"

$(BUILD)/puf_quality.xclbin: $(BUILD)/puf_quality.xo $(SOURCE)/pre_place.tcl $(SOURCE)/pre_route.tcl $(SOURCE)/race_routes.tcl $(SOURCE)/race_recipe.tcl $(SOURCE)/post_route.tcl
	cd "$(BUILD)" && XILINX_XRT="$(XRT)" "$(VITIS)/v++" --link --target hw --platform "$(PLATFORM)" \
	  --kernel_frequency 100 --jobs 8 --save-temps \
	  --vivado.prop "run.impl_1.STEPS.PLACE_DESIGN.TCL.PRE=$(SOURCE)/pre_place.tcl" \
	  --vivado.prop "run.impl_1.STEPS.ROUTE_DESIGN.TCL.POST=$(SOURCE)/post_route.tcl" \
	  --vivado.prop "run.impl_1.STEPS.ROUTE_DESIGN.TCL.PRE=$(SOURCE)/pre_route.tcl" \
	  --output puf_quality.xclbin puf_quality.xo

$(BUILD)/collect: $(SOURCE)/collect.cpp | $(BUILD)
	$(CXX) -std=c++17 -Wall -Wextra -Wpedantic -Werror -O2 -isystem "$(XRT)/include" "$<" \
	  -L"$(XRT)/lib" -Wl,-rpath,"$(XRT)/lib" -lxrt_coreutil -luuid -o "$@"

# The three simulations are independent: use "make -j3 test" to run them together.
test: test-engine test-registers test-race-cell

test-engine: | $(BUILD)
	mkdir -p "$(BUILD)/sim/engine"
	cd "$(BUILD)/sim/engine" && "$(VIVADO)/xvlog" -sv "$(SOURCE)/quality_engine.sv" "$(SOURCE)/test/quality_engine_tb.sv" \
	  && "$(VIVADO)/xelab" quality_engine_tb -s engine_tb && "$(VIVADO)/xsim" engine_tb -runall

test-registers: | $(BUILD)
	mkdir -p "$(BUILD)/sim/registers"
	cd "$(BUILD)/sim/registers" && "$(VIVADO)/xvlog" -sv "$(SOURCE)/quality_engine.sv" "$(SOURCE)/puf_quality.sv" \
	  "$(SOURCE)/test/registers_tb.sv" \
	  && "$(VIVADO)/xelab" registers_tb -s registers_tb_snapshot && "$(VIVADO)/xsim" registers_tb_snapshot -runall

test-race-cell: | $(BUILD)
	mkdir -p "$(BUILD)/sim/race_cell"
	cd "$(BUILD)/sim/race_cell" && "$(VIVADO)/xvlog" -sv "$(SOURCE)/race_cell.sv" "$(SOURCE)/test/race_cell_tb.sv" \
	  && "$(VIVADO)/xvlog" "$(VIVADO)/../data/verilog/src/glbl.v" \
	  && "$(VIVADO)/xelab" -L unisims_ver --timescale 1ps/1ps race_cell_tb glbl -s race_cell_tb_snapshot \
	  && "$(VIVADO)/xsim" race_cell_tb_snapshot -runall
