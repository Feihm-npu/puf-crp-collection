#!/bin/bash
# Behavioural simulation of the Z7010 E1/E2 design with the delay model (PUF_SIM): ./run_sim.sh [N64] [N16]
set -u
source /home/fei-zl-share/tools/2025.2/2025.2/Vivado/settings64.sh >/dev/null 2>&1
R=/home/fei-zl-share/fei_space/puf_exp/fpga/orig_multi_2pass
n64=${1:-4}; n16=${2:-4}
W=${SIM_DIR:?set SIM_DIR}; rm -rf "$W"; mkdir -p "$W"; cd "$W"
xvlog -d PUF_SIM $R/rtl/puf_orig_chain64.v $R/rtl/puf_orig_fsm.v $R/rtl/puf_orig_multi.v $R/../rtl/apuf_core.v $R/sim/tb_multi.v $XILINX_VIVADO/data/verilog/src/glbl.v > xvlog.log 2>&1 || { grep -E "ERROR" xvlog.log | head; exit 1; }
xelab tb glbl -s tb_multi -L unisims_ver -generic_top "N64=$n64" -generic_top "N16=$n16" > xelab.log 2>&1 || { grep -E "ERROR" xelab.log | head; exit 1; }
xsim tb_multi -runall > xsim.log 2>&1
grep -E "^(TB-|ERROR|\$finish)" xsim.log | tail -12
