// =============================================================================
// puf_orig_chain64.v - one placement of the E1 design of the 2026-09-17 image, made configurable.
//
// Structure and cells are those of the original image (rtl/apuf_core.v and rtl/ff_apuf_core.v of
// fpga/rtl, Vivado 2025.2, default placement and routing):
//   two LUT1 launch buffers (top_p[0], bot_p[0]); 64 stages of two switch LUTs
//     O = sel ? I1 : I0  (LUT3 INIT 8'hCA, sel = challenge[s], 1 = cross the rails);
//   final arbiter: FDCE, D = top_p[64] (rail 0), CLK = bot_p[64] (rail 1), CLR = arb_clr,
//     Q = 1 when the rail-0 edge arrives first.
// Feed-forward loops of E1: three tap arbiters of the same circuit sit on the outputs of stage 24,
// stage 8 and stage 4 (D = top_p[a+1], CLK = bot_p[a+1]).  Two launches per measurement (puf_orig_fsm.v): the taps
// latched by the first launch are stored in top-level registers (tap_sel) before the second launch, whose race is the response.  Exactly one of them can replace the challenge bit of stage 40, 12 or 8:
//     loop_en one-hot, [0] = (24, 40), [1] = (8, 12), [2] = (4, 8);  loop_en = 0 -> plain APUF.
// The switch of a feedback stage is a LUT5 (INIT 32'hE4E4F0CC):
//     O = (loop_en ? tap : challenge[s]) ? I1 : I0     (I0 = tap, I1 = rail, I2 = other rail, I3 = challenge, I4 = loop_en)
// with I0 driven by the stored tap, which is stable before the second launch.  The 64 stages, the launch buffers,
// the tap arbiters and the final arbiter are the same physical cells in every mode: the four designs of
// E1 (apuf_k64, ff_24_40, ff_8_12, ff_4_8) differ only in the loop_en register, i.e. in the loop
// connection, as docs/E1_feedforward.md section 3 item 2 asks for.
//
// Conventions: bit_to_stage = identity, bit_one_means = cross, ff_mode = replace, tap_one_means = cross,
// arbiters_same_orientation = true.
//
// PUF_SIM (simulation only): the rails are driven by behavioural copies with delays (per-stage extra
// path delays tb.wt/tb.wc/tb.wb/tb.wbc, routing delay tb.hop, LUT delay 0.15, arbiter C->Q 0.45).
// =============================================================================
`timescale 1ns/1ps
`default_nettype none
(* KEEP_HIERARCHY = "TRUE" *)
module puf_orig_chain64 #(
    parameter integer N_STAGES = 64,
    parameter integer TAP_A1 = 24, parameter integer TAP_B1 = 40,
    parameter integer TAP_A2 = 8,  parameter integer TAP_B2 = 12,
    parameter integer TAP_A3 = 4,  parameter integer TAP_B3 = 8,
    parameter integer POS = 0                  // placement index, used by PUF_SIM only (tb.pw[POS])
) (
    input  wire                launch,     // rising edge starts the race (idle = 0)
    input  wire                arb_clr,    // asynchronous clear of all arbiters (active high)
    input  wire [N_STAGES-1:0] challenge,  // challenge[s] = select of stage s
    input  wire [2:0]          loop_en,    // one-hot loop selection (see header), all zero = plain APUF
    input  wire [2:0]          tap_sel,    // stored tap outputs of the first launch, index as loop_en; select of the feedback stages
    output wire                resp,       // final arbiter output
    output wire [2:0]          tap_resp    // tap arbiter outputs, index as loop_en
);
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_STAGES:0] top_p;   // rail 0
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_STAGES:0] bot_p;   // rail 1

`ifdef PUF_SIM
    wire launch_q;
    assign #(0.15) launch_q = launch;
    assign top_p[0] = launch_q;
    assign bot_p[0] = launch_q;
`else
    (* DONT_TOUCH = "TRUE" *)
    LUT1 #(.INIT(2'b10)) u_launch_top (.I0(launch), .O(top_p[0]));
    (* DONT_TOUCH = "TRUE" *)
    LUT1 #(.INIT(2'b10)) u_launch_bot (.I0(launch), .O(bot_p[0]));
`endif

`ifdef PUF_SIM
    wire clr_d; assign #(9.5) clr_d = arb_clr;      // routing delay of the clear net (STA: up to 9.5 ns)
`endif
    // ---- tap arbiters: FDCE, rail 0 on D, rail 1 on CLK (same orientation as the final arbiter)
    reg tap1_q, tap2_q, tap3_q;
`ifdef PUF_SIM
    always @(posedge bot_p[TAP_A1+1] or posedge clr_d) begin
        if (clr_d) tap1_q <= 1'b0; else tap1_q <= #(0.45) top_p[TAP_A1+1];
    end
    always @(posedge bot_p[TAP_A2+1] or posedge clr_d) begin
        if (clr_d) tap2_q <= 1'b0; else tap2_q <= #(0.45) top_p[TAP_A2+1];
    end
    always @(posedge bot_p[TAP_A3+1] or posedge clr_d) begin
        if (clr_d) tap3_q <= 1'b0; else tap3_q <= #(0.45) top_p[TAP_A3+1];
    end
`else
    always @(posedge bot_p[TAP_A1+1] or posedge arb_clr) begin
        if (arb_clr) tap1_q <= 1'b0; else tap1_q <= top_p[TAP_A1+1];
    end
    always @(posedge bot_p[TAP_A2+1] or posedge arb_clr) begin
        if (arb_clr) tap2_q <= 1'b0; else tap2_q <= top_p[TAP_A2+1];
    end
    always @(posedge bot_p[TAP_A3+1] or posedge arb_clr) begin
        if (arb_clr) tap3_q <= 1'b0; else tap3_q <= top_p[TAP_A3+1];
    end
`endif

    // ---- 64 stages: O = sel ? other rail : rail, sel = challenge[s] or the tap of the active loop
    genvar i;
    generate
        for (i = 0; i < N_STAGES; i = i + 1) begin : g_stage
            wire tap;
            wire en;
            if (i == TAP_B1) begin : g_loop1
                assign tap = tap_sel[0];  assign en = loop_en[0];
            end else if (i == TAP_B2) begin : g_loop2
                assign tap = tap_sel[1];  assign en = loop_en[1];
            end else if (i == TAP_B3) begin : g_loop3
                assign tap = tap_sel[2];  assign en = loop_en[2];
            end else begin : g_no_loop
                assign tap = 1'b0;    assign en = 1'b0;
            end
`ifdef PUF_SIM
            wire tap_late; assign #(20.0) tap_late = tap;     // a slow select path: only a stored tap gives the right race
            wire sel = en ? tap_late : challenge[i];
            assign #(0.15 + tb.hop + (sel ? tb.wc[i] : tb.wt[i]) + (i == 0 ? tb.pw[POS] : 0.0)) top_p[i+1] = sel ? bot_p[i] : top_p[i];
            assign #(0.15 + tb.hop + (sel ? tb.wbc[i] : tb.wb[i])) bot_p[i+1] = sel ? top_p[i] : bot_p[i];
`else
            if (i == TAP_B1 || i == TAP_B2 || i == TAP_B3) begin : g_fb_switch
                // O = (en ? tap : challenge[i]) ? I1 : I0  with I0 = tap, I1 = own rail, I2 = other rail
                (* DONT_TOUCH = "TRUE" *)
                LUT5 #(.INIT(32'hE4E4F0CC)) u_top_mux (
                    .I0(tap), .I1(top_p[i]), .I2(bot_p[i]), .I3(challenge[i]), .I4(en), .O(top_p[i+1])
                );
                (* DONT_TOUCH = "TRUE" *)
                LUT5 #(.INIT(32'hE4E4F0CC)) u_bot_mux (
                    .I0(tap), .I1(bot_p[i]), .I2(top_p[i]), .I3(challenge[i]), .I4(en), .O(bot_p[i+1])
                );
            end else begin : g_switch
                (* DONT_TOUCH = "TRUE" *)
                LUT3 #(.INIT(8'hCA)) u_top_mux (.I0(top_p[i]), .I1(bot_p[i]), .I2(challenge[i]), .O(top_p[i+1]));
                (* DONT_TOUCH = "TRUE" *)
                LUT3 #(.INIT(8'hCA)) u_bot_mux (.I0(bot_p[i]), .I1(top_p[i]), .I2(challenge[i]), .O(bot_p[i+1]));
            end
`endif
        end
    endgenerate

    // ---- final arbiter: FDCE, rail 0 on D, rail 1 on CLK
    reg final_q;
`ifdef PUF_SIM
    always @(posedge bot_p[N_STAGES] or posedge clr_d) begin
        if (clr_d) final_q <= 1'b0; else final_q <= #(0.45) top_p[N_STAGES];
    end
`else
    always @(posedge bot_p[N_STAGES] or posedge arb_clr) begin
        if (arb_clr) final_q <= 1'b0; else final_q <= top_p[N_STAGES];
    end
`endif

    assign resp     = final_q;
    assign tap_resp = {tap3_q, tap2_q, tap1_q};
endmodule
`default_nettype wire
