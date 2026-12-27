// =============================================================================
// puf_flam_top.v - PUF AXI4-Lite peripheral for Zybo Z7-10
//
// Register map, 32-bit words by offset:
//   0x00 CHALLENGE_LO RW  challenge[31:0]
//   0x04 CHALLENGE_HI RW  challenge[63:32]
//   0x08 CTRL         W   [0]=start shared APUF; R [0]=busy
//   0x0C RESP         R   [0]=resp [1]=done
//   0x10 CFG          RW  [7:0]=clr [15:8]=launch [23:16]=settle
//   0x14 RAW_DBG      R   [0]=top_out [1]=bot_out
//   0x18 PUF4X4_C0    RW  challenge bits [31:0]
//   0x1C PUF4X4_C1    RW  challenge bits [63:32]
//   0x20 PUF4X4_C2    RW  challenge bits [95:64]
//   0x24 PUF4X4_C3    RW  challenge bits [119:96]
//   0x28 PUF4X4_CTRL  W   [0]=start; R [0]=busy
//   0x2C PUF4X4_RESP  R   [5:0]=pair responses [6]=xor [7]=done
//   0x30 OI_CTRL      W   [0]=start [3:2]=lane/core select; R [0]=busy
//   0x34 OI_RESP      R   [0]=selected resp [1]=done [5:2]=all core resp
//   0x38 TPDOA_CTRL   W   [0]=start; R [0]=busy
//   0x3C TPDOA_RESP   R   [0]=resp [1]=done [2]=dut_dbg [3]=ref_dbg
//   0x40 FF_CTRL      W   [0]=start; R [0]=busy
//   0x44 FF_RESP      R   [3:0]=four FF-APUF responses [4]=xor [5]=done
// =============================================================================
`timescale 1ns/1ps
`default_nettype none

module puf_flam_top #(
    parameter integer C_S_AXI_ADDR_WIDTH = 7,
    parameter integer N_STAGES           = 64
) (
    input  wire                              S_AXI_ACLK,
    input  wire                              S_AXI_ARESETN,
    input  wire [C_S_AXI_ADDR_WIDTH-1:0]     S_AXI_AWADDR,
    input  wire                              S_AXI_AWVALID,
    output wire                              S_AXI_AWREADY,
    input  wire [31:0]                       S_AXI_WDATA,
    input  wire [3:0]                        S_AXI_WSTRB,
    input  wire                              S_AXI_WVALID,
    output wire                              S_AXI_WREADY,
    output wire [1:0]                        S_AXI_BRESP,
    output wire                              S_AXI_BVALID,
    input  wire                              S_AXI_BREADY,
    input  wire [C_S_AXI_ADDR_WIDTH-1:0]     S_AXI_ARADDR,
    input  wire                              S_AXI_ARVALID,
    output wire                              S_AXI_ARREADY,
    output wire [31:0]                       S_AXI_RDATA,
    output wire [1:0]                        S_AXI_RRESP,
    output wire                              S_AXI_RVALID,
    input  wire                              S_AXI_RREADY
);

    reg [N_STAGES-1:0] challenge_q;
    reg [119:0] puf4x4_challenge_q;
    reg [7:0] cfg_clr    = 8'd4;
    reg [7:0] cfg_launch = 8'd8;
    reg [7:0] cfg_settle = 8'd8;

    reg start_pulse;
    reg start4_pulse;
    reg start_oi_pulse;
    reg start_tpdoa_pulse;
    reg start_ff_pulse;
    reg [1:0] oi_sel_q;

    reg resp_q, done_q;
    reg [5:0] puf4x4_resp_q;
    reg puf4x4_done_q;
    reg oi_resp_q;
    reg [3:0] oi_resp_all_q;
    reg oi_done_q;
    reg tpdoa_resp_q;
    reg tpdoa_done_q;
    reg [3:0] ff_resp_q;
    reg ff_done_q;

    wire top_dbg, bot_dbg;
    wire resp_wire;
    wire [5:0] puf4x4_resp_wire;
    wire [3:0] puf4x4_path_dbg;
    wire [3:0] oi_resp_wire;
    wire [3:0] oi_top_dbg;
    wire [3:0] oi_bot_dbg;
    wire tpdoa_resp_wire;
    wire tpdoa_dut_dbg;
    wire tpdoa_ref_dbg;
    wire [3:0] ff_resp_wire;
    wire [3:0] ff_feed_resp_wire;

    localparam S_IDLE=2'd0, S_CLR=2'd1, S_LAUNCH=2'd2, S_SETTLE=2'd3;
    reg [1:0] state;
    reg [15:0] cyc;
    reg arb_clr_r, launch_r, busy;

    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            state <= S_IDLE; arb_clr_r <= 1'b0; launch_r <= 1'b0;
            busy <= 1'b0; done_q <= 1'b0; resp_q <= 1'b0; cyc <= 16'd0;
        end else begin
            case (state)
                S_IDLE: if (start_pulse) begin
                    busy <= 1'b1; done_q <= 1'b0; arb_clr_r <= 1'b1; cyc <= 16'd0; state <= S_CLR;
                end
                S_CLR: begin
                    if (cyc >= {8'd0, cfg_clr}) begin
                        arb_clr_r <= 1'b0; launch_r <= 1'b1; cyc <= 16'd0; state <= S_LAUNCH;
                    end else cyc <= cyc + 1'b1;
                end
                S_LAUNCH: begin
                    if (cyc >= {8'd0, cfg_launch}) begin
                        launch_r <= 1'b0; cyc <= 16'd0; state <= S_SETTLE;
                    end else cyc <= cyc + 1'b1;
                end
                S_SETTLE: begin
                    if (cyc >= {8'd0, cfg_settle}) begin
                        resp_q <= resp_wire; done_q <= 1'b1; busy <= 1'b0; state <= S_IDLE;
                    end else cyc <= cyc + 1'b1;
                end
            endcase
        end
    end

    localparam SFF_IDLE=2'd0, SFF_CLR=2'd1, SFF_LAUNCH=2'd2, SFF_SETTLE=2'd3;
    reg [1:0] state_ff;
    reg [15:0] cyc_ff;
    reg ff_arb_clr_r, ff_launch_r, ff_busy;

    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            state_ff <= SFF_IDLE; ff_arb_clr_r <= 1'b0; ff_launch_r <= 1'b0;
            ff_busy <= 1'b0; ff_done_q <= 1'b0; ff_resp_q <= 4'd0; cyc_ff <= 16'd0;
        end else begin
            case (state_ff)
                SFF_IDLE: if (start_ff_pulse) begin
                    ff_busy <= 1'b1; ff_done_q <= 1'b0;
                    ff_arb_clr_r <= 1'b1; cyc_ff <= 16'd0; state_ff <= SFF_CLR;
                end
                SFF_CLR: begin
                    if (cyc_ff >= {8'd0, cfg_clr}) begin
                        ff_arb_clr_r <= 1'b0; ff_launch_r <= 1'b1;
                        cyc_ff <= 16'd0; state_ff <= SFF_LAUNCH;
                    end else cyc_ff <= cyc_ff + 1'b1;
                end
                SFF_LAUNCH: begin
                    if (cyc_ff >= {8'd0, cfg_launch}) begin
                        ff_launch_r <= 1'b0; cyc_ff <= 16'd0; state_ff <= SFF_SETTLE;
                    end else cyc_ff <= cyc_ff + 1'b1;
                end
                SFF_SETTLE: begin
                    if (cyc_ff >= {8'd0, cfg_settle}) begin
                        ff_resp_q <= ff_resp_wire; ff_done_q <= 1'b1;
                        ff_busy <= 1'b0; state_ff <= SFF_IDLE;
                    end else cyc_ff <= cyc_ff + 1'b1;
                end
            endcase
        end
    end

    localparam S4_IDLE=2'd0, S4_CLR=2'd1, S4_LAUNCH=2'd2, S4_SETTLE=2'd3;
    reg [1:0] state4;
    reg [15:0] cyc4;
    reg puf4x4_arb_clr_r, puf4x4_launch_r, puf4x4_busy;

    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            state4 <= S4_IDLE; puf4x4_arb_clr_r <= 1'b0; puf4x4_launch_r <= 1'b0;
            puf4x4_busy <= 1'b0; puf4x4_done_q <= 1'b0; puf4x4_resp_q <= 6'd0; cyc4 <= 16'd0;
        end else begin
            case (state4)
                S4_IDLE: if (start4_pulse) begin
                    puf4x4_busy <= 1'b1; puf4x4_done_q <= 1'b0;
                    puf4x4_arb_clr_r <= 1'b1; cyc4 <= 16'd0; state4 <= S4_CLR;
                end
                S4_CLR: begin
                    if (cyc4 >= {8'd0, cfg_clr}) begin
                        puf4x4_arb_clr_r <= 1'b0; puf4x4_launch_r <= 1'b1; cyc4 <= 16'd0; state4 <= S4_LAUNCH;
                    end else cyc4 <= cyc4 + 1'b1;
                end
                S4_LAUNCH: begin
                    if (cyc4 >= {8'd0, cfg_launch}) begin
                        puf4x4_launch_r <= 1'b0; cyc4 <= 16'd0; state4 <= S4_SETTLE;
                    end else cyc4 <= cyc4 + 1'b1;
                end
                S4_SETTLE: begin
                    if (cyc4 >= {8'd0, cfg_settle}) begin
                        puf4x4_resp_q <= puf4x4_resp_wire; puf4x4_done_q <= 1'b1;
                        puf4x4_busy <= 1'b0; state4 <= S4_IDLE;
                    end else cyc4 <= cyc4 + 1'b1;
                end
            endcase
        end
    end

    localparam SOI_IDLE=2'd0, SOI_CLR=2'd1, SOI_LAUNCH=2'd2, SOI_SETTLE=2'd3;
    reg [1:0] state_oi;
    reg [15:0] cyc_oi;
    reg oi_arb_clr_r, oi_launch_r, oi_busy;

    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            state_oi <= SOI_IDLE; oi_arb_clr_r <= 1'b0; oi_launch_r <= 1'b0;
            oi_busy <= 1'b0; oi_done_q <= 1'b0; oi_resp_q <= 1'b0; oi_resp_all_q <= 4'd0; cyc_oi <= 16'd0;
        end else begin
            case (state_oi)
                SOI_IDLE: if (start_oi_pulse) begin
                    oi_busy <= 1'b1; oi_done_q <= 1'b0; oi_arb_clr_r <= 1'b1; cyc_oi <= 16'd0; state_oi <= SOI_CLR;
                end
                SOI_CLR: begin
                    if (cyc_oi >= {8'd0, cfg_clr}) begin
                        oi_arb_clr_r <= 1'b0; oi_launch_r <= 1'b1; cyc_oi <= 16'd0; state_oi <= SOI_LAUNCH;
                    end else cyc_oi <= cyc_oi + 1'b1;
                end
                SOI_LAUNCH: begin
                    if (cyc_oi >= {8'd0, cfg_launch}) begin
                        oi_launch_r <= 1'b0; cyc_oi <= 16'd0; state_oi <= SOI_SETTLE;
                    end else cyc_oi <= cyc_oi + 1'b1;
                end
                SOI_SETTLE: begin
                    if (cyc_oi >= {8'd0, cfg_settle}) begin
                        oi_resp_all_q <= oi_resp_wire;
                        case (oi_sel_q)
                            2'd0: oi_resp_q <= oi_resp_wire[0];
                            2'd1: oi_resp_q <= oi_resp_wire[1];
                            2'd2: oi_resp_q <= oi_resp_wire[2];
                            default: oi_resp_q <= oi_resp_wire[3];
                        endcase
                        oi_done_q <= 1'b1; oi_busy <= 1'b0; state_oi <= SOI_IDLE;
                    end else cyc_oi <= cyc_oi + 1'b1;
                end
            endcase
        end
    end


    localparam STP_IDLE=2'd0, STP_CLR=2'd1, STP_LAUNCH=2'd2, STP_SETTLE=2'd3;
    reg [1:0] state_tpdoa;
    reg [15:0] cyc_tpdoa;
    reg tpdoa_arb_clr_r, tpdoa_launch_r, tpdoa_busy;

    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            state_tpdoa <= STP_IDLE; tpdoa_arb_clr_r <= 1'b0; tpdoa_launch_r <= 1'b0;
            tpdoa_busy <= 1'b0; tpdoa_done_q <= 1'b0; tpdoa_resp_q <= 1'b0; cyc_tpdoa <= 16'd0;
        end else begin
            case (state_tpdoa)
                STP_IDLE: if (start_tpdoa_pulse) begin
                    tpdoa_busy <= 1'b1; tpdoa_done_q <= 1'b0; tpdoa_arb_clr_r <= 1'b1; cyc_tpdoa <= 16'd0; state_tpdoa <= STP_CLR;
                end
                STP_CLR: begin
                    if (cyc_tpdoa >= {8'd0, cfg_clr}) begin
                        tpdoa_arb_clr_r <= 1'b0; tpdoa_launch_r <= 1'b1; cyc_tpdoa <= 16'd0; state_tpdoa <= STP_LAUNCH;
                    end else cyc_tpdoa <= cyc_tpdoa + 1'b1;
                end
                STP_LAUNCH: begin
                    if (cyc_tpdoa >= {8'd0, cfg_launch}) begin
                        tpdoa_launch_r <= 1'b0; cyc_tpdoa <= 16'd0; state_tpdoa <= STP_SETTLE;
                    end else cyc_tpdoa <= cyc_tpdoa + 1'b1;
                end
                STP_SETTLE: begin
                    if (cyc_tpdoa >= {8'd0, cfg_settle}) begin
                        tpdoa_resp_q <= tpdoa_resp_wire; tpdoa_done_q <= 1'b1; tpdoa_busy <= 1'b0; state_tpdoa <= STP_IDLE;
                    end else cyc_tpdoa <= cyc_tpdoa + 1'b1;
                end
            endcase
        end
    end

    apuf_core #(.N_STAGES(N_STAGES)) u_core (
        .launch(launch_r), .arb_clr(arb_clr_r), .challenge(challenge_q),
        .resp(resp_wire), .top_out_dbg(top_dbg), .bot_out_dbg(bot_dbg)
    );

    puf4x4_core #(.S(24)) u_puf4x4 (
        .launch(puf4x4_launch_r), .arb_clr(puf4x4_arb_clr_r),
        .challenge(puf4x4_challenge_q), .resp6(puf4x4_resp_wire), .path_dbg(puf4x4_path_dbg)
    );

    tpdoa_race_core u_tpdoa (
        .launch(tpdoa_launch_r), .arb_clr(tpdoa_arb_clr_r), .challenge(challenge_q),
        .resp(tpdoa_resp_wire), .dut_dbg(tpdoa_dut_dbg), .ref_dbg(tpdoa_ref_dbg)
    );

    genvar oi_i;
    generate
        for (oi_i = 0; oi_i < 4; oi_i = oi_i + 1) begin : g_oi_apuf
            apuf_core #(.N_STAGES(N_STAGES)) u_oi_core (
                .launch(oi_launch_r), .arb_clr(oi_arb_clr_r), .challenge(challenge_q),
                .resp(oi_resp_wire[oi_i]), .top_out_dbg(oi_top_dbg[oi_i]), .bot_out_dbg(oi_bot_dbg[oi_i])
            );
        end
    endgenerate

    genvar ff_i;
    generate
        for (ff_i = 0; ff_i < 4; ff_i = ff_i + 1) begin : g_ff_apuf
            ff_apuf_core #(.N_STAGES(N_STAGES), .FEED_TAP(15), .FEED_STAGE(32)) u_ff_core (
                .launch(ff_launch_r), .arb_clr(ff_arb_clr_r), .challenge(challenge_q),
                .resp(ff_resp_wire[ff_i]), .feed_resp(ff_feed_resp_wire[ff_i])
            );
        end
    endgenerate

    reg [C_S_AXI_ADDR_WIDTH-1:0] aw_addr_q;
    reg aw_done, w_done, b_valid;
    assign S_AXI_AWREADY = !b_valid;
    assign S_AXI_WREADY  = !b_valid;
    assign S_AXI_BVALID  = b_valid;
    assign S_AXI_BRESP   = 2'b00;

    integer k;
    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            aw_done <= 1'b0; w_done <= 1'b0; b_valid <= 1'b0; aw_addr_q <= 0;
            start_pulse <= 1'b0; start4_pulse <= 1'b0; start_oi_pulse <= 1'b0;
            start_tpdoa_pulse <= 1'b0; start_ff_pulse <= 1'b0; oi_sel_q <= 2'd0;
        end else begin
            start_pulse <= 1'b0; start4_pulse <= 1'b0; start_oi_pulse <= 1'b0;
            start_tpdoa_pulse <= 1'b0; start_ff_pulse <= 1'b0;
            if (b_valid && S_AXI_BREADY) b_valid <= 1'b0;
            if (S_AXI_AWVALID && S_AXI_AWREADY) begin aw_addr_q <= S_AXI_AWADDR; aw_done <= 1'b1; end
            if (S_AXI_WVALID && S_AXI_WREADY) begin w_done <= 1'b1; end

            if (aw_done && w_done && !b_valid) begin
                case (aw_addr_q[6:2])
                    5'd0: for (k=0;k<4;k=k+1) if (S_AXI_WSTRB[k]) challenge_q[8*k +: 8] <= S_AXI_WDATA[8*k +: 8];
                    5'd1: for (k=0;k<4;k=k+1) if (S_AXI_WSTRB[k]) challenge_q[32+8*k +: 8] <= S_AXI_WDATA[8*k +: 8];
                    5'd2: if (S_AXI_WSTRB[0] && S_AXI_WDATA[0]) start_pulse <= 1'b1;
                    5'd4: begin
                        if (S_AXI_WSTRB[0]) cfg_clr    <= S_AXI_WDATA[7:0];
                        if (S_AXI_WSTRB[1]) cfg_launch <= S_AXI_WDATA[15:8];
                        if (S_AXI_WSTRB[2]) cfg_settle <= S_AXI_WDATA[23:16];
                    end
                    5'd6: for (k=0;k<4;k=k+1) if (S_AXI_WSTRB[k]) puf4x4_challenge_q[8*k +: 8] <= S_AXI_WDATA[8*k +: 8];
                    5'd7: for (k=0;k<4;k=k+1) if (S_AXI_WSTRB[k]) puf4x4_challenge_q[32+8*k +: 8] <= S_AXI_WDATA[8*k +: 8];
                    5'd8: for (k=0;k<4;k=k+1) if (S_AXI_WSTRB[k]) puf4x4_challenge_q[64+8*k +: 8] <= S_AXI_WDATA[8*k +: 8];
                    5'd9: for (k=0;k<3;k=k+1) if (S_AXI_WSTRB[k]) puf4x4_challenge_q[96+8*k +: 8] <= S_AXI_WDATA[8*k +: 8];
                    5'd10: if (S_AXI_WSTRB[0] && S_AXI_WDATA[0]) start4_pulse <= 1'b1;
                    5'd12: begin
                        if (S_AXI_WSTRB[0]) oi_sel_q <= S_AXI_WDATA[3:2];
                        if (S_AXI_WSTRB[0] && S_AXI_WDATA[0]) start_oi_pulse <= 1'b1;
                    end
                    5'd14: if (S_AXI_WSTRB[0] && S_AXI_WDATA[0]) start_tpdoa_pulse <= 1'b1;
                    5'd16: if (S_AXI_WSTRB[0] && S_AXI_WDATA[0]) start_ff_pulse <= 1'b1;
                    default: ;
                endcase
                aw_done <= 1'b0; w_done <= 1'b0; b_valid <= 1'b1;
            end
        end
    end

    reg r_valid;
    reg [31:0] r_data;
    assign S_AXI_ARREADY = !r_valid;
    assign S_AXI_RVALID  = r_valid;
    assign S_AXI_RDATA   = r_data;
    assign S_AXI_RRESP   = 2'b00;

    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            r_valid <= 1'b0; r_data <= 32'd0;
        end else begin
            if (r_valid && S_AXI_RREADY) r_valid <= 1'b0;
            if (S_AXI_ARVALID && S_AXI_ARREADY && !r_valid) begin
                r_valid <= 1'b1;
                case (S_AXI_ARADDR[6:2])
                    5'd0: r_data <= challenge_q[31:0];
                    5'd1: r_data <= challenge_q[63:32];
                    5'd2: r_data <= {31'd0, busy};
                    5'd3: r_data <= {30'd0, done_q, resp_q};
                    5'd4: r_data <= {8'd0, cfg_settle, cfg_launch, cfg_clr};
                    5'd5: r_data <= {30'd0, bot_dbg, top_dbg};
                    5'd6: r_data <= puf4x4_challenge_q[31:0];
                    5'd7: r_data <= puf4x4_challenge_q[63:32];
                    5'd8: r_data <= puf4x4_challenge_q[95:64];
                    5'd9: r_data <= {8'd0, puf4x4_challenge_q[119:96]};
                    5'd10: r_data <= {31'd0, puf4x4_busy};
                    5'd11: r_data <= {20'd0, puf4x4_path_dbg, puf4x4_done_q, ^puf4x4_resp_q, puf4x4_resp_q};
                    5'd12: r_data <= {29'd0, oi_sel_q, oi_busy};
                    5'd13: r_data <= {26'd0, oi_resp_all_q, oi_done_q, oi_resp_q};
                    5'd14: r_data <= {31'd0, tpdoa_busy};
                    5'd15: r_data <= {28'd0, tpdoa_ref_dbg, tpdoa_dut_dbg, tpdoa_done_q, tpdoa_resp_q};
                    5'd16: r_data <= {31'd0, ff_busy};
                    5'd17: r_data <= {22'd0, ff_feed_resp_wire, ff_done_q, ^ff_resp_q, ff_resp_q};
                    default: r_data <= 32'd0;
                endcase
            end
        end
    end

endmodule
`default_nettype wire
