// 64-stage feed-forward arbiter PUF with one intermediate arbiter loop.
// The race result after FEED_TAP controls the switch at FEED_STAGE.
`timescale 1ns/1ps
`default_nettype none

(* KEEP_HIERARCHY = "TRUE", DONT_TOUCH = "TRUE" *)
module ff_apuf_core #(
    parameter integer N_STAGES  = 64,
    parameter integer FEED_TAP  = 15,
    parameter integer FEED_STAGE = 32
) (
    input  wire                launch,
    input  wire                arb_clr,
    input  wire [N_STAGES-1:0] challenge,
    output wire                resp,
    output wire                feed_resp
);
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_STAGES:0] top_p;
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_STAGES:0] bot_p;

    (* DONT_TOUCH = "TRUE" *)
    LUT1 #(.INIT(2'b10)) u_launch_top (.I0(launch), .O(top_p[0]));
    (* DONT_TOUCH = "TRUE" *)
    LUT1 #(.INIT(2'b10)) u_launch_bot (.I0(launch), .O(bot_p[0]));

    reg feed_q;
    always @(posedge bot_p[FEED_TAP+1] or posedge arb_clr) begin
        if (arb_clr)
            feed_q <= 1'b0;
        else
            feed_q <= top_p[FEED_TAP+1];
    end

    genvar i;
    generate
        for (i = 0; i < N_STAGES; i = i + 1) begin : g_stage
            wire stage_sel;
            if (i == FEED_STAGE) begin : g_feed_select
                assign stage_sel = feed_q;
            end else begin : g_challenge_select
                assign stage_sel = challenge[i];
            end

            (* DONT_TOUCH = "TRUE" *)
            LUT3 #(.INIT(8'hCA)) u_top_mux (
                .I0(top_p[i]), .I1(bot_p[i]), .I2(stage_sel), .O(top_p[i+1])
            );
            (* DONT_TOUCH = "TRUE" *)
            LUT3 #(.INIT(8'hCA)) u_bot_mux (
                .I0(bot_p[i]), .I1(top_p[i]), .I2(stage_sel), .O(bot_p[i+1])
            );
        end
    endgenerate

    reg final_q;
    always @(posedge bot_p[N_STAGES] or posedge arb_clr) begin
        if (arb_clr)
            final_q <= 1'b0;
        else
            final_q <= top_p[N_STAGES];
    end

    assign feed_resp = feed_q;
    assign resp = final_q;
endmodule

`default_nettype wire
