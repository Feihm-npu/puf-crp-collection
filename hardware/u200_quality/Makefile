SOURCE := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
BUILD ?= $(SOURCE)/build
VIVADO ?= /opt/Xilinx/Vivado/2020.2/bin
VITIS ?= /opt/Xilinx/Vitis/2020.2/bin
XRT ?= /opt/xilinx/xrt
PLATFORM ?= /opt/xilinx/platforms/xilinx_u200_xdma_201830_2/xilinx_u200_xdma_201830_2.xpfm

.PHONY: all image host test
all: image host
image: $(BUILD)/puf_quality.xclbin
host: $(BUILD)/collect

$(BUILD):
	mkdir -p "$@"

$(BUILD)/puf_quality.xo: $(wildcard $(SOURCE)/*.sv) $(SOURCE)/kernel.xml $(SOURCE)/package.tcl | $(BUILD)
	cd "$(BUILD)" && "$(VIVADO)/vivado" -mode batch -nojournal -nolog -source "$(SOURCE)/package.tcl"

$(BUILD)/puf_quality.xclbin: $(BUILD)/puf_quality.xo $(SOURCE)/pre_place.tcl $(SOURCE)/post_route.tcl
	cd "$(BUILD)" && XILINX_XRT="$(XRT)" "$(VITIS)/v++" --link --target hw --platform "$(PLATFORM)" \
	  --kernel_frequency 100 --jobs 8 --save-temps \
	  --vivado.prop "run.impl_1.STEPS.PLACE_DESIGN.TCL.PRE=$(SOURCE)/pre_place.tcl" \
	  --vivado.prop "run.impl_1.STEPS.ROUTE_DESIGN.TCL.POST=$(SOURCE)/post_route.tcl" \
	  --output puf_quality.xclbin puf_quality.xo

$(BUILD)/collect: $(SOURCE)/collect.cpp | $(BUILD)
	$(CXX) -std=c++17 -Wall -Wextra -Wpedantic -Werror -O2 -isystem "$(XRT)/include" "$<" \
	  -L"$(XRT)/lib" -Wl,-rpath,"$(XRT)/lib" -lxrt_coreutil -luuid -o "$@"

test: | $(BUILD)
	mkdir -p "$(BUILD)/sim"
	cd "$(BUILD)/sim" && "$(VIVADO)/xvlog" -sv "$(SOURCE)/quality_engine.sv" "$(SOURCE)/test/quality_engine_tb.sv" \
	  && "$(VIVADO)/xelab" quality_engine_tb -s engine_tb && "$(VIVADO)/xsim" engine_tb -runall
