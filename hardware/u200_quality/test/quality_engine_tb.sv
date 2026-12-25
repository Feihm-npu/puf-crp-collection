module quality_engine_tb;
    reg clk = 0;
    always #5 clk = !clk;
    reg resetn = 0;
    reg [2:0] command = 0;
    wire busy, done, clear;
    wire [31:0] accepted, skipped, failed_pulses, reliability, majority_ones, uniqueness;
    wire [15:0] launch;
    wire [63:0] select_bits;
    reg [15:0] result = 0, previous_launch = 0;
    reg [3:0] read_a = 0, read_b = 1;
    integer shots [0:15];
    integer i;
    reg [15:0] withhold_finish = 0;

    quality_engine #(.SETTLE(6)) dut (
        .clk(clk), .resetn(resetn), .command(command), .busy(busy), .done(done),
        .accepted(accepted), .skipped(skipped), .failed_pulses(failed_pulses),
        .launch(launch), .clear(clear), .select_bits(select_bits), .tap_bits(16'hffff),
        .final_bits(result), .arrived(launch & ~withhold_finish), .discharged(~launch),
        .read_a(read_a), .read_b(read_b), .reliability_count(reliability),
        .majority_ones_count(majority_ones), .uniqueness_count(uniqueness)
    );

    always @(posedge clk) begin
        previous_launch <= launch;
        for (i = 0; i < 16; i = i + 1) begin
            if (launch[i] && !previous_launch[i]) begin
                result[i] <= (i % 2 != 0) ^ (shots[i] % 11 < 2);
                shots[i] <= shots[i] + 1;
            end
        end
    end

    task run(input [2:0] value);
        begin
            @(negedge clk) command = value;
            @(negedge clk) command = 0;
            if (!busy || done || reliability != 0)
                $fatal(1, "measurement did not start or published intermediate results");
            wait (done);
            @(negedge clk);
        end
    endtask

    integer p;
    initial begin
        for (p = 0; p < 16; p = p + 1)
            shots[p] = 0;
        repeat (4) @(negedge clk);
        resetn = 1;
        run(1);
        if (accepted != 32 || skipped != 0 || failed_pulses != 0 ||
            reliability != 64 || majority_ones != 0 || uniqueness != 32)
            $fatal(1, "unexpected APUF counts");
        if (shots[0] != 352 || shots[15] != 352)
            $fatal(1, "unexpected APUF shot count");

        // FF takes two physical pulses for each recorded response.
        run(2);
        if (accepted != 32 || skipped != 0 || failed_pulses != 0 ||
            reliability != 64 || majority_ones != 0 || uniqueness != 32)
            $fatal(1, "unexpected FFPUF counts");
        if (shots[0] != 1056 || shots[15] != 1056)
            $fatal(1, "unexpected FFPUF shot count");

        withhold_finish = 16'h0001;
        run(1);
        if (accepted != 0 || skipped != 32 || failed_pulses != 64 ||
            reliability != 0 || majority_ones != 0 || uniqueness != 0)
            $fatal(1, "unexpected retry/skip counts");
        $display("engine integration test passed");
        $finish;
    end
    initial begin
        repeat (600000) @(posedge clk);
        $fatal(1, "simulation timed out");
    end
endmodule
