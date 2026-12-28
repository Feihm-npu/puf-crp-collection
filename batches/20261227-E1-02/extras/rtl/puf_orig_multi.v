// =============================================================================
// puf_orig_multi.v - AXI4-Lite peripheral of the Z7010 E1 / E2 designs built the way of the
// 2026-09-17 image (plain RTL, default placement and routing of Vivado 2025.2).
//
// Bank 0: N64 placements (puf_orig_chain64) of the k = 64 design of E1.  Every placement is the same
//         chain of 64 stages with three tap arbiters (after stages 24, 8, 4); the MODE register
//         selects which tap replaces the challenge bit of stage 40, 12 or 8, or none (plain APUF).
//         The four E1 designs apuf_k64 / ff_24_40 / ff_8_12 / ff_4_8 are the same cells of the same
//         placement, measured with different MODE values.  Bank 0 with MODE = 0 is also the
//         apuf_k64 of E2.
// Bank 1: N16 placements of the original APUF lane core apuf_core (fpga/rtl/apuf_core.v, the module
//         of the 2026-09-17 image) with N_STAGES = 16: the apuf_k16 of E2.
//
// Register map, 32-bit words (word index = addr[6:2]):
//   0  0x00 ID         RO  [31:24] = 0x02, [23:16] = N64, [15:8] = N16, [7:0] = 0x03 (two launches in the loop modes, gap between clear and launch)
//   1  0x04 CHAL_LO    RW  challenge[31:0]   (bank 1 uses challenge[15:0])
//   2  0x08 CHAL_HI    RW  challenge[63:32]
//   3  0x0C CTRL       W   [0] = 1 starts one measurement of bank 0, [1] of bank 1
//                        R   [0] = busy0, [1] = busy1, [2] = done0, [3] = done1
//   4  0x10 MODE       RW  [2:0] loop_en of bank 0, one-hot: 0 = plain APUF, 1 = tap after stage 24
//                        drives stage 40, 2 = tap after stage 8 drives stage 12, 4 = tap after stage 4
//                        drives stage 8; other values are ignored (register keeps its value)
//   5  0x14 CFG        RW  [7:0] = arb_clr cycles (also the gap before launch), [15:8] = launch cycles, [23:16] = settle cycles
//                        (reset values 4 / 8 / 8 as in puf_flam_top.v)
//   6  0x18 RESP64_0   RO  final arbiters of bank-0 placements 31:0, captured at the end of the measurement
//   7  0x1C RESP64_1   RO  placements 63:32 (zero when N64 <= 32)
//   8  0x20 TAP1_0     RO  tap arbiters after stage 24 (loop (24,40)), placements 31:0;  9: 63:32
//  10  0x28 TAP2_0     RO  tap arbiters after stage 8  (loop (8,12)),  placements 31:0; 11: 63:32
//  12  0x30 TAP3_0     RO  tap arbiters after stage 4  (loop (4,8)),   placements 31:0; 13: 63:32
//  14  0x38 RESP16_0   RO  bank-1 arbiters, placements 31:0;         15: 63:32
//  TAPk of the active loop = tap latched by the first launch = the value that selects stage b in the second launch.
//  16  0x40 SEQ0       RO  number of completed bank-0 measurements;  17: bank 1
// All arbiters of a bank are cleared, launched and captured together; all placements of a bank see the
// same challenge.
// =============================================================================
`timescale 1ns/1ps
`default_nettype none
module puf_orig_multi #(
    parameter integer C_S_AXI_ADDR_WIDTH = 7,
    parameter integer N64 = 32,
    parameter integer N16 = 64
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
    localparam integer NR   = 18;                     // number of 32-bit register words (see header)

    reg [63:0] challenge_q;
    reg [2:0]  loop_en_q;
    reg [7:0]  cfg_clr = 8'd4, cfg_launch = 8'd8, cfg_settle = 8'd8;
    reg        start0_pulse, start1_pulse;
    wire       busy0, busy1, done0, done1, capture0, capture1, tap_capture0;
    wire       arb_clr0, launch0, arb_clr1, launch1;

    wire [N64-1:0] resp64_w, tap1_w, tap2_w, tap3_w;
    wire [N16-1:0] resp16_w;
    reg  [N64-1:0] resp64_q, tap1_q, tap2_q, tap3_q;
    reg  [N16-1:0] resp16_q;
    reg  [31:0]    seq0_q, seq1_q;

    // ---- bank 0: N64 placements of the configurable 64-stage chain ----------------------------------
    genvar i;
    generate
        for (i = 0; i < N64; i = i + 1) begin : g_pos64
            wire [2:0] t;
            puf_orig_chain64 #(
                .N_STAGES(64), .TAP_A1(24), .TAP_B1(40), .TAP_A2(8), .TAP_B2(12), .TAP_A3(4), .TAP_B3(8), .POS(i)
            ) u_chain (
                .launch(launch0), .arb_clr(arb_clr0), .challenge(challenge_q[63:0]), .loop_en(loop_en_q),
                .tap_sel({tap3_q[i], tap2_q[i], tap1_q[i]}), .resp(resp64_w[i]), .tap_resp(t)
            );
            assign tap1_w[i] = t[0];
            assign tap2_w[i] = t[1];
            assign tap3_w[i] = t[2];
        end
    endgenerate
    // ---- bank 1: N16 placements of the original APUF lane core with 16 stages -------------------------
    generate
        for (i = 0; i < N16; i = i + 1) begin : g_pos16
            apuf_core #(.N_STAGES(16)) u_core16 (
                .launch(launch1), .arb_clr(arb_clr1), .challenge(challenge_q[15:0]),
                .resp(resp16_w[i]), .top_out_dbg(), .bot_out_dbg()
            );
        end
    endgenerate
    // ---- the measurement sequences ----------------------------------------------------------------------
    puf_orig_fsm u_fsm0 (.clk(S_AXI_ACLK), .rstn(S_AXI_ARESETN), .start(start0_pulse), .two_pass(|loop_en_q), .tap_capture(tap_capture0), .cfg_clr(cfg_clr),
                         .cfg_launch(cfg_launch), .cfg_settle(cfg_settle), .arb_clr(arb_clr0), .launch(launch0),
                         .busy(busy0), .done(done0), .capture(capture0));
    puf_orig_fsm u_fsm1 (.clk(S_AXI_ACLK), .rstn(S_AXI_ARESETN), .start(start1_pulse), .two_pass(1'b0), .tap_capture(), .cfg_clr(cfg_clr),
                         .cfg_launch(cfg_launch), .cfg_settle(cfg_settle), .arb_clr(arb_clr1), .launch(launch1),
                         .busy(busy1), .done(done1), .capture(capture1));
    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            resp64_q <= {N64{1'b0}}; tap1_q <= {N64{1'b0}}; tap2_q <= {N64{1'b0}}; tap3_q <= {N64{1'b0}};
            resp16_q <= {N16{1'b0}}; seq0_q <= 32'd0; seq1_q <= 32'd0;
        end else begin
            if (capture0) begin
                resp64_q <= resp64_w; seq0_q <= seq0_q + 32'd1;
            end
            // the tap of the active loop is stored at the end of the first launch and selects stage b in the second one;
            // the taps of the other loops are stored with the response (they belong to the measured race)
            if (loop_en_q[0] ? tap_capture0 : capture0) tap1_q <= tap1_w;
            if (loop_en_q[1] ? tap_capture0 : capture0) tap2_q <= tap2_w;
            if (loop_en_q[2] ? tap_capture0 : capture0) tap3_q <= tap3_w;
            if (capture1) begin
                resp16_q <= resp16_w; seq1_q <= seq1_q + 32'd1;
            end
        end
    end

    // ---- register image ----------------------------------------------------------------------------------
    wire [31:0] n64_w = N64, n16_w = N16;             // N64, N16 <= 64
    wire [31:0] id_word  = {8'h02, n64_w[7:0], n16_w[7:0], 8'h03};
    wire [31:0] ctrl_word = {28'd0, done1, done0, busy1, busy0};
    wire [31:0] mode_word = {29'd0, loop_en_q};
    wire [31:0] cfg_word  = {8'd0, cfg_settle, cfg_launch, cfg_clr};
    wire [63:0] resp64_ext = resp64_q, tap1_ext = tap1_q, tap2_ext = tap2_q, tap3_ext = tap3_q;
    wire [63:0] resp16_ext = resp16_q;
    wire [32*NR-1:0] flat = {seq1_q, seq0_q, resp16_ext, tap3_ext, tap2_ext, tap1_ext, resp64_ext,
                             cfg_word, mode_word, ctrl_word, challenge_q[63:32], challenge_q[31:0], id_word};

    // ---- AXI4-Lite slave (single outstanding transaction, as puf_flam_top.v) -----------------------------
    reg [C_S_AXI_ADDR_WIDTH-1:0] aw_addr_q;
    reg aw_done, w_done, b_valid;
    assign S_AXI_AWREADY = !b_valid;
    assign S_AXI_WREADY  = !b_valid;
    assign S_AXI_BVALID  = b_valid;
    assign S_AXI_BRESP   = 2'b00;
    reg [2:0] v;
    always @(posedge S_AXI_ACLK) begin
        if (!S_AXI_ARESETN) begin
            aw_done <= 1'b0; w_done <= 1'b0; b_valid <= 1'b0; aw_addr_q <= {C_S_AXI_ADDR_WIDTH{1'b0}};
            start0_pulse <= 1'b0; start1_pulse <= 1'b0; challenge_q <= 64'd0; loop_en_q <= 3'd0;
            cfg_clr <= 8'd4; cfg_launch <= 8'd8; cfg_settle <= 8'd8;
        end else begin
            start0_pulse <= 1'b0; start1_pulse <= 1'b0;
            if (b_valid && S_AXI_BREADY) b_valid <= 1'b0;
            if (S_AXI_AWVALID && S_AXI_AWREADY) begin aw_addr_q <= S_AXI_AWADDR; aw_done <= 1'b1; end
            if (S_AXI_WVALID && S_AXI_WREADY) w_done <= 1'b1;
            if (aw_done && w_done && !b_valid) begin
                v = S_AXI_WDATA[2:0];
                case (aw_addr_q[6:2])
                    5'd1: begin
                          if (S_AXI_WSTRB[0]) challenge_q[7:0]   <= S_AXI_WDATA[7:0];
                          if (S_AXI_WSTRB[1]) challenge_q[15:8]  <= S_AXI_WDATA[15:8];
                          if (S_AXI_WSTRB[2]) challenge_q[23:16] <= S_AXI_WDATA[23:16];
                          if (S_AXI_WSTRB[3]) challenge_q[31:24] <= S_AXI_WDATA[31:24];
                      end
                    5'd2: begin
                          if (S_AXI_WSTRB[0]) challenge_q[39:32] <= S_AXI_WDATA[7:0];
                          if (S_AXI_WSTRB[1]) challenge_q[47:40] <= S_AXI_WDATA[15:8];
                          if (S_AXI_WSTRB[2]) challenge_q[55:48] <= S_AXI_WDATA[23:16];
                          if (S_AXI_WSTRB[3]) challenge_q[63:56] <= S_AXI_WDATA[31:24];
                      end
                    5'd3: begin
                          if (S_AXI_WSTRB[0] && S_AXI_WDATA[0]) start0_pulse <= 1'b1;
                          if (S_AXI_WSTRB[0] && S_AXI_WDATA[1]) start1_pulse <= 1'b1;
                      end
                    5'd4: if (S_AXI_WSTRB[0] && (((v - 3'd1) & v) == 3'd0)) loop_en_q <= v;   // one-hot or zero only
                    5'd5: begin
                          if (S_AXI_WSTRB[0]) cfg_clr    <= S_AXI_WDATA[7:0];
                          if (S_AXI_WSTRB[1]) cfg_launch <= S_AXI_WDATA[15:8];
                          if (S_AXI_WSTRB[2]) cfg_settle <= S_AXI_WDATA[23:16];
                      end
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
                r_data  <= (S_AXI_ARADDR[6:2] < NR) ? flat[S_AXI_ARADDR[6:2] * 32 +: 32] : 32'd0;
            end
        end
    end
endmodule
`default_nettype wire
