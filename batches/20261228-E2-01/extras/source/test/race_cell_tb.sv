`timescale 1ps / 1ps
// Drives the real primitives. Forced rail skews stand in for silicon delays,
// so the test fixes the arbiter polarity, the stage and tap indices, and the
// logical transparency of every trim code.
module race_cell_tb;
    reg clk = 0;
    always #5000 clk = ~clk;

    reg launch = 0, clear = 1;
    reg [63:0] select_bits = 0;
    reg [2:0] mode = 0;
    reg [43:0] trim = 0;
    wire tap_bit, final_bit, arrived, discharged;
    race_cell dut (.*);

    // Copies of the launch register with a known skew between the rails.
    reg start_upper = 0, start_lower = 0;
    integer upper_delay = 0, lower_delay = 0;
    always @(posedge clk) begin
        start_upper <= #(100 + upper_delay) launch;
        start_lower <= #(100 + lower_delay) launch;
    end

    task automatic pulse(input reg upper_first, input reg expect_final, input reg expect_tap);
        upper_delay = upper_first ? 0 : 200;
        lower_delay = upper_first ? 200 : 0;
        clear = 1;
        repeat (3) @(negedge clk);
        if (!discharged || arrived || final_bit || tap_bit) $fatal(1, "rails did not discharge");
        clear = 0;
        @(negedge clk) launch = 1;
        repeat (3) @(negedge clk);
        if (!arrived || discharged) $fatal(1, "the pulse did not arrive with trim %h", trim);
        if (final_bit !== expect_final || tap_bit !== expect_tap)
            $fatal(1, "mode %0d challenge %h: final %b tap %b, expected %b %b",
                   mode, select_bits, final_bit, tap_bit, expect_final, expect_tap);
        launch = 0;
        clear = 1;
        repeat (3) @(negedge clk);
    endtask

    integer last_stage, tap_stage;
    reg [63:0] used, tapped;
    reg first;
    initial begin
        #200000;
        // The real launch register must drive both rails before the skewed
        // copies replace them.
        @(negedge clk) launch = 1;
        repeat (2) @(negedge clk);
        if (!arrived || !dut.upper[0] || !dut.lower[0]) $fatal(1, "the launch register does not drive the rails");
        launch = 0;
        repeat (2) @(negedge clk);
        force dut.launch_upper_q = start_upper;
        force dut.launch_lower_q = start_lower;
        for (integer m = 0; m < 5; m++) begin
            mode = m;
            last_stage = m == 4 ? 15 : 63;
            tap_stage = m == 1 ? 24 : m == 2 ? 8 : m == 3 ? 4 : -1;
            used = {64{1'b1}} >> (63 - last_stage);
            tapped = tap_stage < 0 ? 0 : {64{1'b1}} >> (63 - tap_stage);
            for (integer n = 0; n < 80; n++) begin
                // One-hot challenges first: each stage crosses the rails once.
                select_bits = n < 64 ? 64'b1 << n : {$urandom, $urandom};
                first = n[0];
                pulse(first, first ^ (^(select_bits & used)),
                      tap_stage >= 0 && (first ^ (^(select_bits & tapped))));
            end
        end
        mode = 3;
        for (integer code = 0; code < 256; code++) begin
            trim = {code[3:0], {5{code[7:0]}}};
            select_bits = 64'h10;
            pulse(code[0], !code[0], !code[0]);
        end
        $display("PASS: arbiter polarity, stage and tap indices, and all trim codes");
        $finish;
    end
endmodule
