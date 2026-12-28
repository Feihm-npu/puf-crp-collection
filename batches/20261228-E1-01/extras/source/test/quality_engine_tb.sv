module quality_engine_tb;
    localparam integer POSITIONS = 2;
    reg clk = 0;
    always #5 clk = ~clk;

    reg resetn = 0;
    reg start = 0;
    reg [2:0] mode = 0;
    reg [63:0] challenge = 0;
    reg stall = 0;
    wire busy, done, failed, clear;
    wire [POSITIONS-1:0] launch;
    wire [63:0] select_bits;
    wire [2:0] active_mode;
    wire [POSITIONS*8-1:0] counts;
    wire [1:0] tap_bits = {2{select_bits[0]}} & launch;
    wire [1:0] final_bits = {2{^select_bits}} & launch;
    wire [1:0] arrived = stall ? 2'b00 : launch;
    wire [1:0] discharged = ~launch;
    integer pulses = 0;
    reg [1:0] previous_launch = 0;
    always @(posedge clk) begin
        if (|launch && !clear && !(|previous_launch)) begin
            reg [63:0] expected;
            expected = challenge;
            case (active_mode)
                1: expected[40] = pulses[0] && challenge[0];
                2: expected[12] = pulses[0] && challenge[0];
                3: expected[8] = pulses[0] && challenge[0];
                default: begin end
            endcase
            if (select_bits !== expected)
                $fatal(1, "the launch used the wrong stage inputs in mode %0d", active_mode);
            pulses <= pulses + 1;
        end
    end
    always @(posedge clk) previous_launch <= launch;

    quality_engine #(.SETTLE(8), .POSITIONS(POSITIONS)) dut (.*);

    task automatic measure(
        input [2:0] requested_mode,
        input [63:0] requested_challenge,
        input [7:0] expected_count,
        input integer expected_pulses
    );
        integer before_pulses;
        begin
            before_pulses = pulses;
            @(negedge clk);
            challenge = requested_challenge;
            mode = requested_mode;
            start = 1;
            @(negedge clk);
            start = 0;
            wait (done);
            @(negedge clk);
            if (failed || counts !== {expected_count, expected_count}
                || pulses - before_pulses != expected_pulses)
                $fatal(1, "mode=%0d challenge=%h counts=%h failed=%b pulses=%d",
                       requested_mode, requested_challenge, counts, failed, pulses - before_pulses);
        end
    endtask

    initial begin
        repeat (3) @(negedge clk);
        resetn = 1;
        measure(0, 64'h1, 8'h0b, 22);
        measure(0, 64'h3, 8'h00, 22);
        measure(1, 64'h1, 8'hb0, 44);
        measure(2, 64'h1, 8'hb0, 44);
        measure(3, 64'h1, 8'hb0, 44);
        measure(3, 64'h100, 8'h00, 44);
        measure(4, 64'h8000, 8'h0b, 22);
        @(negedge clk);
        stall = 1;
        start = 1;
        @(negedge clk);
        start = 0;
        wait (done);
        if (!failed || busy) $fatal(1, "missing race completion was not reported");
        stall = 0;
        measure(4, 64'h3, 8'h00, 22);
        $display("PASS: host challenges, repeat counts, feedback modes, and retry");
        $finish;
    end

    initial begin
        #1000000;
        $fatal(1, "test timed out");
    end
endmodule
