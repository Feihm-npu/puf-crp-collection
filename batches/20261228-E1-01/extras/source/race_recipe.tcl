# Fixed routes for one placement in FIXED_ROUTE notation. Node names are relative
# to the driver, so each string is valid in every CLEL_R column and row.

# Stage output to both gates of the next stage, two rows up.
set race_route(rail) { CLE_CLE_L_SITE_0_A_O INT_NODE_SDQ_0_INT_OUT1 NN2_E_BEG0 INT_NODE_IMUX_31_INT_OUT0 { IMUX_E20 } IMUX_E23 }

# The same route with one arbiter buffer, one row down.
set race_route(rail_tap) { CLE_CLE_L_SITE_0_A_O { INODE_E_1_FT1 IMUX_E47 } INT_NODE_SDQ_0_INT_OUT1 NN2_E_BEG0 INT_NODE_IMUX_31_INT_OUT0 { IMUX_E20 } IMUX_E23 }

# The same connection across a clock row, four rows up.
set race_route(rail_jump) { CLE_CLE_L_SITE_0_A_O INT_NODE_SDQ_0_INT_OUT1 NN2_E_BEG0 INT_NODE_SDQ_44_INT_OUT0 NN2_E_BEG0 INT_NODE_IMUX_31_INT_OUT0 { IMUX_E20 } IMUX_E23 }

# Last stage to the arbiter buffer.
set race_route(end) { CLE_CLE_L_SITE_0_A_O INODE_E_1_FT1 IMUX_E47 }

# Straight gate to the join LUT of the same rail.
set race_route(straight) { CLE_CLE_L_SITE_0_B_O INT_NODE_IMUX_8_INT_OUT1 IMUX_E26 }

# Crossing gates to the join LUT of the other rail, three rows up and three rows
# down. The upper rail takes its short wire first and the lower rail its long
# one, so the two never switch in the same rows at the same time.
set race_route(cross_upper) { CLE_CLE_L_SITE_0_C_O INT_NODE_SDQ_1_INT_OUT1 NN1_E_BEG1 INT_NODE_SDQ_4_INT_OUT1 NN2_E_BEG1 INT_NODE_IMUX_1_INT_OUT1 IMUX_E18 }
set race_route(cross_lower) { CLE_CLE_L_SITE_0_C_O INT_NODE_SDQ_1_INT_OUT0 SS2_E_BEG0 INT_NODE_SDQ_22_INT_OUT0 SS1_E_BEG0 INT_NODE_IMUX_11_INT_OUT0 IMUX_E18 }

# Launch register to the trim LUTs of both rails, one row down and two rows up.
set race_route(launch) { CLE_CLE_L_SITE_0_GQ { INT_NODE_SDQ_24_INT_OUT0 SS1_E_BEG4 { INT_NODE_IMUX_14_INT_OUT0 IMUX_E10 } INT_NODE_IMUX_15_INT_OUT1 { IMUX_E8 } BYPASS_E8 INT_NODE_IMUX_5_INT_OUT1 { IMUX_E24 } IMUX_E22 } INT_NODE_SDQ_26_INT_OUT0 NN2_E_BEG4 { INT_NODE_IMUX_16_INT_OUT0 { IMUX_E10 } BYPASS_E10 INT_NODE_IMUX_9_INT_OUT1 { IMUX_E24 } IMUX_E22 } INT_NODE_IMUX_15_INT_OUT1 IMUX_E8 }

# Arbiter buffers to the first trim LUTs and the pulse monitors.
set race_route(buffer_upper) { CLE_CLE_L_SITE_0_H_O { INT_NODE_SDQ_40_INT_OUT1 SS1_E_BEG7 INODE_E_54_FT0 IMUX_E0 } INT_NODE_SDQ_40_INT_OUT0 { INT_INT_SDQ_75_INT_OUT0 INT_NODE_GLOBAL_9_INT_OUT1 INT_NODE_IMUX_27_INT_OUT1 { IMUX_E14 } BYPASS_E14 { INT_NODE_IMUX_17_INT_OUT1 IMUX_E32 } INT_NODE_IMUX_18_INT_OUT1 IMUX_E36 } NN2_E_BEG6 INT_NODE_SDQ_39_INT_OUT0 NN1_E_BEG6 INT_NODE_IMUX_20_INT_OUT0 IMUX_E42 }
set race_route(buffer_lower) { CLE_CLE_L_SITE_0_H_O { INT_NODE_SDQ_40_INT_OUT1 SS1_E_BEG7 INODE_E_54_FT0 { IMUX_E0 } BYPASS_E1 INT_NODE_IMUX_7_INT_OUT1 IMUX_E4 } INT_NODE_SDQ_40_INT_OUT0 INT_INT_SDQ_75_INT_OUT0 INT_NODE_GLOBAL_9_INT_OUT1 INT_NODE_IMUX_27_INT_OUT1 { IMUX_E14 } BYPASS_E14 { INT_NODE_IMUX_17_INT_OUT1 IMUX_E32 } INT_NODE_IMUX_18_INT_OUT1 IMUX_E36 }

# First to second trim LUT.
set race_route(trim0) { CLE_CLE_L_SITE_0_G_O INT_NODE_IMUX_17_INT_OUT0 { BYPASS_E12 { INT_NODE_IMUX_13_INT_OUT1 { BYPASS_E6 INT_NODE_IMUX_1_INT_OUT0 BYPASS_E4 INT_NODE_IMUX_0_INT_OUT0 IMUX_E3 } IMUX_E5 } INT_NODE_IMUX_13_INT_OUT0 BYPASS_E9 INT_NODE_IMUX_24_INT_OUT0 IMUX_E45 } IMUX_E41 }

# Second trim LUTs to the data and clock pins of the arbiter.
set race_route(data) { CLE_CLE_L_SITE_0_F_O INT_NODE_SDQ_35_INT_OUT1 NN1_E_BEG6 INT_NODE_SDQ_35_INT_OUT1 NN2_E_BEG6 INT_NODE_IMUX_24_INT_OUT1 BYPASS_E11 }
set race_route(clock) { CLE_CLE_L_SITE_0_F_O INT_NODE_SDQ_35_INT_OUT0 INT_INT_SDQ_34_INT_OUT1 INT_NODE_SDQ_82_INT_OUT0 INT_INT_SDQ_6_INT_OUT0 INT_NODE_GLOBAL_6_INT_OUT0 CTRL_E5 }
