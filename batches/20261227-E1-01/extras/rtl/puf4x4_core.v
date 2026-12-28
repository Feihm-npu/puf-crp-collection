// =============================================================================
// puf4x4_core.v - 4-line, 24-stage permutation PUF core
//
// Challenge encoding: 24 stages x 5 bits. Each 5-bit value selects one of the
// 24 lexicographic permutations of {0,1,2,3}. This follows the reference
// 4x4-apuf VHDL design: each permutation value directly selects the source
// input for each output mux.
//
// The core launches four independent delay paths, routes them through 24
// permutation stages, and samples six pairwise arbiters at the output. The
// response order follows Arbiter_Mutual_Order.vhd: 01,12,23,02,13,03.
// =============================================================================
`timescale 1ns/1ps
`default_nettype none

(* KEEP_HIERARCHY = "TRUE", DONT_TOUCH = "TRUE" *)
module puf4x4_core #(
    parameter integer S = 24
) (
    input  wire              launch,
    input  wire              arb_clr,
    input  wire [S*5-1:0]    challenge,
    output wire [5:0]        resp6,
    output wire [3:0]        path_dbg
);

    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [3:0] path [0:S];

    (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_launch0 (.I0(launch), .O(path[0][0]));
    (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_launch1 (.I0(launch), .O(path[0][1]));
    (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_launch2 (.I0(launch), .O(path[0][2]));
    (* DONT_TOUCH = "TRUE" *) LUT1 #(.INIT(2'b10)) u_launch3 (.I0(launch), .O(path[0][3]));

    genvar s;
    generate
        for (s = 0; s < S; s = s + 1) begin : g_stage
            wire [4:0] sel = challenge[s*5 +: 5];
            wire [1:0] src0;
            wire [1:0] src1;
            wire [1:0] src2;
            wire [1:0] src3;

            puf4x4_perm_direct u_perm (
                .sel(sel),
                .src0(src0),
                .src1(src1),
                .src2(src2),
                .src3(src3)
            );

            puf4x4_mux4 u_dst0 (.in(path[s]), .sel(src0), .out(path[s+1][0]));
            puf4x4_mux4 u_dst1 (.in(path[s]), .sel(src1), .out(path[s+1][1]));
            puf4x4_mux4 u_dst2 (.in(path[s]), .sel(src2), .out(path[s+1][2]));
            puf4x4_mux4 u_dst3 (.in(path[s]), .sel(src3), .out(path[s+1][3]));
        end
    endgenerate

    // Reference order: FF_2_1, FF_3_2, FF_4_3, FF_3_1, FF_4_2, FF_4_1.
    puf4x4_arb u_arb01 (.a(path[S][0]), .b(path[S][1]), .clr(arb_clr), .q(resp6[0]));
    puf4x4_arb u_arb12 (.a(path[S][1]), .b(path[S][2]), .clr(arb_clr), .q(resp6[1]));
    puf4x4_arb u_arb23 (.a(path[S][2]), .b(path[S][3]), .clr(arb_clr), .q(resp6[2]));
    puf4x4_arb u_arb02 (.a(path[S][0]), .b(path[S][2]), .clr(arb_clr), .q(resp6[3]));
    puf4x4_arb u_arb13 (.a(path[S][1]), .b(path[S][3]), .clr(arb_clr), .q(resp6[4]));
    puf4x4_arb u_arb03 (.a(path[S][0]), .b(path[S][3]), .clr(arb_clr), .q(resp6[5]));

    assign path_dbg = path[S];

endmodule

(* KEEP_HIERARCHY = "TRUE", DONT_TOUCH = "TRUE" *)
module puf4x4_mux4 (
    input  wire [3:0] in,
    input  wire [1:0] sel,
    output wire       out
);
    wire m0;
    wire m1;
    (* DONT_TOUCH = "TRUE" *) LUT3 #(.INIT(8'hCA)) u_m0 (.I0(in[0]), .I1(in[1]), .I2(sel[0]), .O(m0));
    (* DONT_TOUCH = "TRUE" *) LUT3 #(.INIT(8'hCA)) u_m1 (.I0(in[2]), .I1(in[3]), .I2(sel[0]), .O(m1));
    (* DONT_TOUCH = "TRUE" *) LUT3 #(.INIT(8'hCA)) u_m2 (.I0(m0), .I1(m1), .I2(sel[1]), .O(out));
endmodule

(* KEEP_HIERARCHY = "TRUE", DONT_TOUCH = "TRUE" *)
module puf4x4_arb (
    input  wire a,
    input  wire b,
    input  wire clr,
    output wire q
);
    reg qr;
    always @(posedge b or posedge clr) begin
        if (clr)
            qr <= 1'b0;
        else
            qr <= a;
    end
    assign q = qr;
endmodule

module puf4x4_perm_direct (
    input  wire [4:0] sel,
    output reg  [1:0] src0,
    output reg  [1:0] src1,
    output reg  [1:0] src2,
    output reg  [1:0] src3
);
    always @* begin
        case (sel)
            5'd0:  begin src0=2'd0; src1=2'd1; src2=2'd2; src3=2'd3; end
            5'd1:  begin src0=2'd0; src1=2'd1; src2=2'd3; src3=2'd2; end
            5'd2:  begin src0=2'd0; src1=2'd2; src2=2'd1; src3=2'd3; end
            5'd3:  begin src0=2'd0; src1=2'd2; src2=2'd3; src3=2'd1; end
            5'd4:  begin src0=2'd0; src1=2'd3; src2=2'd1; src3=2'd2; end
            5'd5:  begin src0=2'd0; src1=2'd3; src2=2'd2; src3=2'd1; end
            5'd6:  begin src0=2'd1; src1=2'd0; src2=2'd2; src3=2'd3; end
            5'd7:  begin src0=2'd1; src1=2'd0; src2=2'd3; src3=2'd2; end
            5'd8:  begin src0=2'd1; src1=2'd2; src2=2'd0; src3=2'd3; end
            5'd9:  begin src0=2'd1; src1=2'd2; src2=2'd3; src3=2'd0; end
            5'd10: begin src0=2'd1; src1=2'd3; src2=2'd0; src3=2'd2; end
            5'd11: begin src0=2'd1; src1=2'd3; src2=2'd2; src3=2'd0; end
            5'd12: begin src0=2'd2; src1=2'd0; src2=2'd1; src3=2'd3; end
            5'd13: begin src0=2'd2; src1=2'd0; src2=2'd3; src3=2'd1; end
            5'd14: begin src0=2'd2; src1=2'd1; src2=2'd0; src3=2'd3; end
            5'd15: begin src0=2'd2; src1=2'd1; src2=2'd3; src3=2'd0; end
            5'd16: begin src0=2'd2; src1=2'd3; src2=2'd0; src3=2'd1; end
            5'd17: begin src0=2'd2; src1=2'd3; src2=2'd1; src3=2'd0; end
            5'd18: begin src0=2'd3; src1=2'd0; src2=2'd1; src3=2'd2; end
            5'd19: begin src0=2'd3; src1=2'd0; src2=2'd2; src3=2'd1; end
            5'd20: begin src0=2'd3; src1=2'd1; src2=2'd0; src3=2'd2; end
            5'd21: begin src0=2'd3; src1=2'd1; src2=2'd2; src3=2'd0; end
            5'd22: begin src0=2'd3; src1=2'd2; src2=2'd0; src3=2'd1; end
            5'd23: begin src0=2'd3; src1=2'd2; src2=2'd1; src3=2'd0; end
            default: begin src0=2'd0; src1=2'd0; src2=2'd0; src3=2'd0; end
        endcase
    end
endmodule

`default_nettype wire
