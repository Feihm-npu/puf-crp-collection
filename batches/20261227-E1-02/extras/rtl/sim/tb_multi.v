// Test bench of puf_orig_multi with the PUF_SIM delay model of puf_orig_chain64.
//   N64 placements of the configurable 64-stage chain, N16 placements of apuf_core(16).
// Checks: register map (ID, challenge read-back, MODE one-hot filter, CFG reset value, CTRL busy/done,
// SEQ counters), and the conventions of every mode against an additive-delay model computed in this
// bench: final response and all three tap arbiters for random challenges in the four modes, per placement.
`timescale 1ns/1ps
`default_nettype none
module tb;
    parameter integer N64 = 4;
    parameter integer N16 = 4;
    localparam integer TA1 = 24, TB1 = 40, TA2 = 8, TB2 = 12, TA3 = 4, TB3 = 8;

    // delay table read by puf_orig_chain64 (PUF_SIM)
    real hop;
    real wt [0:63], wc [0:63], wb [0:63], wbc [0:63];
    real pw [0:N64-1];

    reg clk = 1'b0, rstn = 1'b0;
    always #5 clk = ~clk;
    reg  [6:0]  awaddr = 0;   reg awvalid = 0;  wire awready;
    reg  [31:0] wdata = 0;    reg [3:0] wstrb = 0; reg wvalid = 0; wire wready;
    wire [1:0]  bresp;        wire bvalid;       reg  bready = 1;
    reg  [6:0]  araddr = 0;   reg arvalid = 0;  wire arready;
    wire [31:0] rdata;        wire [1:0] rresp; wire rvalid; reg rready = 1;

    puf_orig_multi #(.N64(N64), .N16(N16)) dut (
        .S_AXI_ACLK(clk), .S_AXI_ARESETN(rstn),
        .S_AXI_AWADDR(awaddr), .S_AXI_AWVALID(awvalid), .S_AXI_AWREADY(awready),
        .S_AXI_WDATA(wdata), .S_AXI_WSTRB(wstrb), .S_AXI_WVALID(wvalid), .S_AXI_WREADY(wready),
        .S_AXI_BRESP(bresp), .S_AXI_BVALID(bvalid), .S_AXI_BREADY(bready),
        .S_AXI_ARADDR(araddr), .S_AXI_ARVALID(arvalid), .S_AXI_ARREADY(arready),
        .S_AXI_RDATA(rdata), .S_AXI_RRESP(rresp), .S_AXI_RVALID(rvalid), .S_AXI_RREADY(rready)
    );

    integer errors = 0, checks = 0, ties = 0;
    integer seed = 12345;
    integer exp_id;
    function real rnd(input real scale);
        rnd = (($random(seed) & 32'h7FFFFFFF) % 10000) / 10000.0 * scale;
    endfunction
    task axi_write(input [6:0] addr, input [31:0] data);
        begin
            @(posedge clk); awaddr <= addr; wdata <= data; wstrb <= 4'hF; awvalid <= 1; wvalid <= 1;
            while (!(awready && wready)) @(posedge clk);
            @(posedge clk); awvalid <= 0; wvalid <= 0;
            while (!bvalid) @(posedge clk);
            @(posedge clk);
        end
    endtask
    task axi_read(input [6:0] addr, output [31:0] data);
        begin
            @(posedge clk); araddr <= addr; arvalid <= 1;
            while (!arready) @(posedge clk);
            while (!rvalid) @(posedge clk);
            data = rdata;
            @(posedge clk); arvalid <= 0;
        end
    endtask
    task expect(input [31:0] got, input [31:0] exp, input [127:0] what);
        begin
            checks = checks + 1;
            if (got !== exp) begin
                errors = errors + 1;
                $display("TB-ERROR %0s: got 0x%08X expected 0x%08X at %0t", what, got, exp, $time);
            end
        end
    endtask

    // ---- additive-delay model -----------------------------------------------------------------------------
    real top [0:64], bot [0:64];
    reg  chal [0:63];
    reg  [2:0] en;
    reg  model_tap [1:3];
    reg  model_resp, cross;
    integer m2, m3, active_tie;
    integer s, k, p, n, mode;
    reg [63:0] c;
    reg [31:0] v, r64, t1, t2, t3, r16, seq;
    real tap_settle [1:3];
    task model(input integer pos);
        begin
            top[0] = 0.15; bot[0] = 0.15;
            for (s = 0; s < 64; s = s + 1) begin
                if (en[0] && s == TB1) k = 1; else if (en[1] && s == TB2) k = 2; else if (en[2] && s == TB3) k = 3; else k = 0;
                // select of stage s: the tap of the active loop at its feedback stage, else the challenge bit; 1 = cross
                if (k != 0) cross = model_tap[k]; else cross = chal[s];
                if (!cross) begin
                    top[s+1] = top[s] + 0.15 + hop + wt[s]  + ((s == 0) ? pw[pos] : 0.0);
                    bot[s+1] = bot[s] + 0.15 + hop + wb[s];
                end else begin
                    top[s+1] = bot[s] + 0.15 + hop + wc[s]  + ((s == 0) ? pw[pos] : 0.0);
                    bot[s+1] = top[s] + 0.15 + hop + wbc[s];
                end
                // tap arbiters are decided on the outputs of stage TA (rail 0 first -> 1)
                if (s == TA3) begin model_tap[3] = (top[TA3+1] < bot[TA3+1]); tap_settle[3] = bot[TA3+1] + 0.45; end
                if (s == TA2) begin model_tap[2] = (top[TA2+1] < bot[TA2+1]); tap_settle[2] = bot[TA2+1] + 0.45; end
                if (s == TA1) begin model_tap[1] = (top[TA1+1] < bot[TA1+1]); tap_settle[1] = bot[TA1+1] + 0.45; end
                // the racing edges reach the inputs of the feedback stage TB after stage TB-1
                if (s == TB3 - 1 && en[2]) m3 = (tap_settle[3] < top[TA3+2]) ? 1 : 0;
                if (s == TB2 - 1 && en[1]) m2 = (tap_settle[2] < bot[TA2+2]) ? 1 : 0;
            end
            model_resp = (top[64] < bot[64]);
        end
    endtask

    // one measurement of bank 0 and comparison with the model, for every placement
    task measure64(input [63:0] ch, input [2:0] mode_en);
        begin
            en = mode_en;
            for (s = 0; s < 64; s = s + 1) chal[s] = ch[s];
            axi_write(7'h04, ch[31:0]);
            axi_write(7'h08, ch[63:32]);
            axi_read(7'h04, v); expect(v, ch[31:0], "chal_lo read-back");
            axi_read(7'h08, v); expect(v, ch[63:32], "chal_hi read-back");
            axi_write(7'h0C, 32'd1);
            axi_read(7'h0C, v);
            while (v[0]) axi_read(7'h0C, v);
            expect({v[3], v[2]}, 2'b01, "done0 set, done1 clear");
            axi_read(7'h18, r64); axi_read(7'h20, t1); axi_read(7'h28, t2); axi_read(7'h30, t3);
            for (p = 0; p < N64; p = p + 1) begin
                model(p);
                // races decided by less than 20 ps cannot be resolved by the simulator (1 ps precision, 64 stages): not compared.
                // The final response is also left out when the tap of the active loop was such a race (it selects stage B).
                active_tie = 0;
                if (en[0] && (bot[TA1+1] - top[TA1+1] < 0.02) && (bot[TA1+1] - top[TA1+1] > -0.02)) active_tie = 1;
                if (en[1] && (bot[TA2+1] - top[TA2+1] < 0.02) && (bot[TA2+1] - top[TA2+1] > -0.02)) active_tie = 1;
                if (en[2] && (bot[TA3+1] - top[TA3+1] < 0.02) && (bot[TA3+1] - top[TA3+1] > -0.02)) active_tie = 1;
                if (((bot[64] - top[64] < 0.02) && (bot[64] - top[64] > -0.02)) || active_tie) ties = ties + 1;
                else begin
                    expect({31'd0, r64[p]}, {31'd0, model_resp}, "resp64 placement");
                end
                if ((bot[TA1+1] - top[TA1+1] < 0.02) && (bot[TA1+1] - top[TA1+1] > -0.02)) ties = ties + 1;
                else expect({31'd0, t1[p]}, {31'd0, model_tap[1]}, "tap (24,40)");
                if ((bot[TA2+1] - top[TA2+1] < 0.02) && (bot[TA2+1] - top[TA2+1] > -0.02)) ties = ties + 1;
                else expect({31'd0, t2[p]}, {31'd0, model_tap[2]}, "tap (8,12)");
                if ((bot[TA3+1] - top[TA3+1] < 0.02) && (bot[TA3+1] - top[TA3+1] > -0.02)) ties = ties + 1;
                else expect({31'd0, t3[p]}, {31'd0, model_tap[3]}, "tap (4,8)");
            end
        end
    endtask

    initial begin
        hop = 0.6;
        for (s = 0; s < 64; s = s + 1) begin
            wt[s] = rnd(0.2); wc[s] = rnd(0.2); wb[s] = rnd(0.2); wbc[s] = rnd(0.2);
        end
        for (p = 0; p < N64; p = p + 1) pw[p] = rnd(0.3);
        repeat (3) @(posedge clk); rstn = 1; repeat (3) @(posedge clk);
        exp_id = (8'h02 << 24) | (N64 << 16) | (N16 << 8) | 8'h03;
        axi_read(7'h00, v); expect(v, exp_id[31:0], "ID");
        axi_read(7'h14, v); expect(v, 32'h00080804, "CFG reset value");
        axi_read(7'h10, v); expect(v, 32'd0, "MODE reset value");
        axi_read(7'h40, v); expect(v, 32'd0, "SEQ0 reset value");
        axi_write(7'h10, 32'd3); axi_read(7'h10, v); expect(v, 32'd0, "MODE 3 (two loops) rejected");
        axi_write(7'h10, 32'd4); axi_read(7'h10, v); expect(v, 32'd4, "MODE 4 accepted");
        axi_write(7'h10, 32'd0); axi_read(7'h10, v); expect(v, 32'd0, "MODE 0 accepted");
        // ---- the four modes, random challenges ---------------------------------------------------------
        for (mode = 0; mode < 4; mode = mode + 1) begin
            case (mode) 0: en = 3'b000; 1: en = 3'b001; 2: en = 3'b010; 3: en = 3'b100; endcase
            axi_write(7'h10, {29'd0, en}); axi_read(7'h10, v); expect(v, {29'd0, en}, "MODE read-back");
            for (n = 0; n < 150; n = n + 1) begin
                c = {$random(seed), $random(seed)};
                measure64(c, en);
            end
            // a few directed challenges: all 0, all 1, single bits at the loop stages
            measure64(64'h0, en); measure64(64'hFFFFFFFFFFFFFFFF, en);
            measure64(64'h1 << TB1, en); measure64(64'h1 << TB2, en); measure64(64'h1 << TB3, en);
            axi_read(7'h40, seq); expect(seq, 32'd155 * (mode + 1), "SEQ0 counts the measurements");
        end
        // ---- bank 1 (apuf_core with 16 stages): completes, bits are 0/1, its own sequence counter ---------
        axi_write(7'h04, 32'h0000A5A5); axi_write(7'h08, 32'hFFFFFFFF);
        axi_write(7'h0C, 32'd2);
        axi_read(7'h0C, v); while (v[1]) axi_read(7'h0C, v);
        expect({v[3], v[2]}, 2'b11, "done1 set, done0 still set from bank 0");
        axi_read(7'h38, r16);
        $display("TB-INFO bank 1 (zero-delay apuf_core in simulation) RESP16_0 = 0x%08X", r16);
        expect(((r16 & ~((1 << N16) - 1)) == 0), 1'b1, "RESP16 unused bits zero");
        axi_read(7'h44, seq); expect(seq, 32'd1, "SEQ1");
        axi_read(7'h1C, v); expect(v, 32'd0, "RESP64_1 zero when N64 <= 32");
        axi_read(7'h7C, v); expect(v, 32'd0, "unmapped word (31) reads 0");
        if (errors == 0) $display("TB-MULTI PASS: %0d checks, %0d races closer than 20 ps not compared", checks, ties);
        else $display("TB-MULTI FAIL: %0d errors in %0d checks (%0d near-ties skipped)", errors, checks, ties);
        $finish;
    end
endmodule
`default_nettype wire
