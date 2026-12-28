// =============================================================================
// tpdoa_race_core.v - PL-side TP-DOA delay race surrogate
//
// This removes the previous PS-side integer product response. The 64-bit
// challenge is split into A/B words. Multiplier-style partial products select
// the delay path taken by a launched pulse through a preserved LUT mux network;
// the selected path races a fixed reference chain and an arbiter returns a bit.
// =============================================================================
`timescale 1ns/1ps
`default_nettype none

(* KEEP_HIERARCHY = "TRUE", DONT_TOUCH = "TRUE" *)
module tpdoa_race_core #(
    parameter integer N_TAPS = 32
) (
    input  wire        launch,
    input  wire        arb_clr,
    input  wire [63:0] challenge,
    output wire        resp,
    output wire        dut_dbg,
    output wire        ref_dbg
);
    wire [31:0] a = challenge[31:0];
    wire [31:0] b = challenge[63:32];

    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_TAPS:0] dut_p;
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_TAPS:0] ref_p;
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_TAPS-1:0] ref_mid;
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [63:0] ref_trim;

    (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_launch_dut (.I0(launch), .O(dut_p[0]));
    (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_launch_ref (.I0(launch), .O(ref_p[0]));

    genvar i;
    generate
        for (i = 0; i < N_TAPS; i = i + 1) begin : g_tap
            wire pp0;
            wire pp1;
            wire pp2;
            wire sel;
            wire slow_a;
            wire slow_b;
            (* DONT_TOUCH = "TRUE" *) LUT2 #(.INIT(4'h8)) u_pp0 (.I0(a[i]), .I1(b[(i+5) % 32]), .O(pp0));
            (* DONT_TOUCH = "TRUE" *) LUT2 #(.INIT(4'h8)) u_pp1 (.I0(a[(i+7) % 32]), .I1(b[i]), .O(pp1));
            (* DONT_TOUCH = "TRUE" *) LUT2 #(.INIT(4'h8)) u_pp2 (.I0(a[(i+13) % 32]), .I1(b[(i+17) % 32]), .O(pp2));
            (* DONT_TOUCH = "TRUE" *) LUT3 #(.INIT(8'h96)) u_sel (.I0(pp0), .I1(pp1), .I2(pp2), .O(sel));

            (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_fast (.I0(dut_p[i]), .O(slow_a));
            (* DONT_TOUCH = "TRUE" *) LUT2 #(.INIT(4'h8)) u_slow0 (.I0(dut_p[i]), .I1(1'b1), .O(slow_b));
            (* DONT_TOUCH = "TRUE" *) LUT3 #(.INIT(8'hCA)) u_mux (.I0(slow_a), .I1(slow_b), .I2(sel), .O(dut_p[i+1]));

            (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_ref0 (.I0(ref_p[i]), .O(ref_mid[i]));
            (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_ref1 (.I0(ref_mid[i]), .O(ref_p[i+1]));
        end
    endgenerate

    (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_ref_trim0 (.I0(ref_p[N_TAPS]), .O(ref_trim[0]));
    generate
        for (i = 1; i < 64; i = i + 1) begin : g_ref_trim
            (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_ref_trim (.I0(ref_trim[i-1]), .O(ref_trim[i]));
        end
    endgenerate

    reg q0;
    reg q42;
    reg q44;
    reg q46;
    always @(posedge ref_p[N_TAPS] or posedge arb_clr) begin
        if (arb_clr)
            q0 <= 1'b0;
        else
            q0 <= dut_p[N_TAPS];
    end
    always @(posedge ref_trim[41] or posedge arb_clr) begin
        if (arb_clr)
            q42 <= 1'b0;
        else
            q42 <= dut_p[N_TAPS];
    end
    always @(posedge ref_trim[43] or posedge arb_clr) begin
        if (arb_clr)
            q44 <= 1'b0;
        else
            q44 <= dut_p[N_TAPS];
    end
    always @(posedge ref_trim[45] or posedge arb_clr) begin
        if (arb_clr)
            q46 <= 1'b0;
        else
            q46 <= dut_p[N_TAPS];
    end

    assign resp = q44;
    assign dut_dbg = q42;
    assign ref_dbg = q46;
endmodule

`default_nettype wire
