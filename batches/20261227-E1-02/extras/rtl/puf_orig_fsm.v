// =============================================================================
// puf_orig_fsm.v - measurement sequence of one bank, as in puf_flam_top.v of the 2026-09-17 image:
//   start -> arb_clr = 1 for cfg_clr+1 cycles -> arb_clr = 0 and launch = 0 for cfg_clr+1 cycles (S_GAP, added: the clear
//   net takes up to 9.5 ns, longer than the race needs to reach the tap after stage 4) -> launch = 1 for cfg_launch+1 cycles
//   -> launch = 0, wait cfg_settle+1 cycles -> capture (the arbiters keep their output) -> done = 1.
// two_pass = 1 (feed-forward modes): the sequence clear / gap / launch / settle runs twice.  At the end of the first pass
// tap_capture stores the tap arbiters in registers that drive the select of the feedback stage; the arbiters are
// cleared again and the second launch runs the race whose final arbiter is the response, with the select stable
// since 2*(cfg_clr+1) clock cycles before the launch edge.  two_pass = 0: one pass, tap_capture = capture.
// done is cleared by the next start; busy is high from start to capture.
// =============================================================================
`timescale 1ns/1ps
`default_nettype none
module puf_orig_fsm (
    input  wire       clk,
    input  wire       rstn,
    input  wire       start,
    input  wire       two_pass,
    input  wire [7:0] cfg_clr,
    input  wire [7:0] cfg_launch,
    input  wire [7:0] cfg_settle,
    output reg        arb_clr,
    output reg        launch,
    output reg        busy,
    output reg        done,
    output wire       tap_capture, // one clock cycle at the end of the first (or only) pass
    output wire       capture     // one clock cycle, when the arbiters are read into the response registers
);
    localparam S_IDLE = 3'd0, S_CLR = 3'd1, S_LAUNCH = 3'd2, S_SETTLE = 3'd3, S_GAP = 3'd4;
    reg [2:0]  state;
    reg [15:0] cyc;
    reg        pass, two_q;
    wire       pass_end = (state == S_SETTLE) && (cyc >= {8'd0, cfg_settle});
    assign tap_capture = pass_end && !pass;
    assign capture     = pass_end && (pass || !two_q);
    always @(posedge clk) begin
        if (!rstn) begin
            state <= S_IDLE; arb_clr <= 1'b0; launch <= 1'b0; busy <= 1'b0; done <= 1'b0; cyc <= 16'd0; pass <= 1'b0; two_q <= 1'b0;
        end else begin
            case (state)
                S_IDLE: if (start) begin
                    busy <= 1'b1; done <= 1'b0; arb_clr <= 1'b1; cyc <= 16'd0; pass <= 1'b0; two_q <= two_pass; state <= S_CLR;
                end
                S_CLR: begin
                    if (cyc >= {8'd0, cfg_clr}) begin
                        arb_clr <= 1'b0; cyc <= 16'd0; state <= S_GAP;
                    end else cyc <= cyc + 16'd1;
                end
                S_GAP: begin
                    if (cyc >= {8'd0, cfg_clr}) begin
                        launch <= 1'b1; cyc <= 16'd0; state <= S_LAUNCH;
                    end else cyc <= cyc + 16'd1;
                end
                S_LAUNCH: begin
                    if (cyc >= {8'd0, cfg_launch}) begin
                        launch <= 1'b0; cyc <= 16'd0; state <= S_SETTLE;
                    end else cyc <= cyc + 16'd1;
                end
                S_SETTLE: begin
                    if (cyc >= {8'd0, cfg_settle}) begin
                        cyc <= 16'd0;
                        if (two_q && !pass) begin pass <= 1'b1; arb_clr <= 1'b1; state <= S_CLR; end
                        else begin busy <= 1'b0; done <= 1'b1; state <= S_IDLE; end
                    end else cyc <= cyc + 16'd1;
                end
                default: state <= S_IDLE;
            endcase
        end
    end
endmodule
`default_nettype wire
