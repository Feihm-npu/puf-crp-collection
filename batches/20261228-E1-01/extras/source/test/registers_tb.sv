// Deterministic race outputs isolate the AXI protocol from analog skew.
module race_cell (
    input wire clk, launch, clear,
    input wire [63:0] select_bits,
    input wire [2:0] mode,
    input wire [43:0] trim,
    output wire tap_bit, final_bit, arrived, discharged
);
    assign tap_bit = launch && !clear && select_bits[0];
    assign final_bit = launch && !clear && (mode == 4 ? ^select_bits[15:0] : ^select_bits);
    assign arrived = launch;
    assign discharged = !launch;
endmodule

module registers_tb;
    reg ap_clk = 0;
    always #5 ap_clk = ~ap_clk;

    reg ap_rst_n = 0;
    reg [11:0] s_axi_control_awaddr = 0, s_axi_control_araddr = 0;
    reg [31:0] s_axi_control_wdata = 0;
    reg [3:0] s_axi_control_wstrb = 4'hf;
    reg s_axi_control_awvalid = 0, s_axi_control_wvalid = 0, s_axi_control_arvalid = 0;
    wire s_axi_control_awready, s_axi_control_wready, s_axi_control_arready;
    wire s_axi_control_bvalid, s_axi_control_rvalid;
    wire [1:0] s_axi_control_bresp, s_axi_control_rresp;
    wire [31:0] s_axi_control_rdata;
    wire s_axi_control_bready = 1, s_axi_control_rready = 1;

    puf_quality dut (.*);

    task automatic write_reg(input [11:0] addr, input [31:0] value);
        @(negedge ap_clk);
        s_axi_control_wdata = value;
        s_axi_control_wvalid = 1;
        do @(posedge ap_clk); while (!s_axi_control_wready);
        @(negedge ap_clk);
        s_axi_control_wvalid = 0;
        s_axi_control_awaddr = addr;
        s_axi_control_awvalid = 1;
        do @(posedge ap_clk); while (!s_axi_control_awready);
        @(negedge ap_clk);
        s_axi_control_awvalid = 0;
        wait (s_axi_control_bvalid);
        if (s_axi_control_bresp != 0) $fatal(1, "AXI write failed");
    endtask

    task automatic read_reg(input [11:0] addr, output [31:0] value);
        @(negedge ap_clk);
        s_axi_control_araddr = addr;
        s_axi_control_arvalid = 1;
        do @(posedge ap_clk); while (!s_axi_control_arready);
        @(negedge ap_clk);
        s_axi_control_arvalid = 0;
        wait (s_axi_control_rvalid);
        value = s_axi_control_rdata;
        if (s_axi_control_rresp != 0) $fatal(1, "AXI read failed");
    endtask

    task automatic check(input [11:0] addr, input [31:0] expected);
        reg [31:0] value;
        read_reg(addr, value);
        if (value !== expected)
            $fatal(1, "register %h returned %h, expected %h", addr, value, expected);
    endtask

    task automatic complete;
        reg [31:0] status;
        do read_reg(0, status); while (status == 1);
        if (status != 2) $fatal(1, "measurement did not complete cleanly: %h", status);
    endtask

    initial begin
        repeat (3) @(negedge ap_clk);
        ap_rst_n = 1;
        check(4, 32'h50554605);
        check(8, 0);
        check(12, 32'h00100b40);
        write_reg(12'h14, 1);
        write_reg(12'h18, 32'h80000000);
        check(12'h14, 1);
        check(12'h18, 32'h80000000);
        check(12'h1c, 0);
        check(12'h20, 0);
        write_reg(12'h1c, 32'h89abcdef);
        write_reg(12'h20, 32'hfffff123);
        check(12'h1c, 32'h89abcdef);
        check(12'h20, 32'h00000123);
        if (dut.placement[63].race.trim !== 44'h12389abcdef)
            $fatal(1, "a placement did not receive the trim codes");
        write_reg(12'h10, 0);
        check(8, 1);
        check(12'h100, 0);
        complete();
        check(12'h100, 0);
        write_reg(12'h10, 3);
        check(8, 2);
        complete();
        for (integer addr = 256; addr < 320; addr += 4)
            check(addr, 32'hbbbbbbbb);
        $display("PASS: AXI challenge and trim readback, sequence, status, and all packed placement counts");
        $finish;
    end

    initial begin
        #1000000;
        $fatal(1, "register test timed out");
    end
endmodule
