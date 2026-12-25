module puf_quality (
    input wire ap_clk,
    input wire ap_rst_n,
    input wire [11:0] s_axi_control_awaddr,
    input wire s_axi_control_awvalid,
    output wire s_axi_control_awready,
    input wire [31:0] s_axi_control_wdata,
    input wire [3:0] s_axi_control_wstrb,
    input wire s_axi_control_wvalid,
    output wire s_axi_control_wready,
    output reg s_axi_control_bvalid,
    input wire s_axi_control_bready,
    output wire [1:0] s_axi_control_bresp,
    input wire [11:0] s_axi_control_araddr,
    input wire s_axi_control_arvalid,
    output wire s_axi_control_arready,
    output reg [31:0] s_axi_control_rdata,
    output reg s_axi_control_rvalid,
    input wire s_axi_control_rready,
    output wire [1:0] s_axi_control_rresp
);
    reg have_addr, have_data, write_low_byte;
    reg [11:0] write_addr;
    reg [2:0] pending_command, command;
    wire busy, done, clear;
    wire [31:0] accepted, skipped, failed_pulses, reliability, majority_ones, uniqueness;
    wire [15:0] launch, tap_bits, final_bits, arrived, discharged;
    wire [63:0] select_bits;

    assign s_axi_control_awready = !have_addr && !s_axi_control_bvalid;
    assign s_axi_control_wready = !have_data && !s_axi_control_bvalid;
    assign s_axi_control_arready = !s_axi_control_rvalid;
    assign s_axi_control_bresp = 2'b00;
    assign s_axi_control_rresp = 2'b00;

    wire [11:0] read_addr = s_axi_control_araddr;
    wire [3:0] read_a = (read_addr[11:10] == 2'b01) ? read_addr[9:6] : read_addr[5:2];

    for (genvar p = 0; p < 16; p = p + 1) begin : placement
        (* KEEP_HIERARCHY = "YES" *)
        race_cell race (
            .launch(launch[p]), .clear(clear), .select_bits(select_bits),
            .tap_bit(tap_bits[p]), .final_bit(final_bits[p]),
            .arrived(arrived[p]), .discharged(discharged[p])
        );
    end

    quality_engine engine (
        .clk(ap_clk), .resetn(ap_rst_n), .command(command),
        .busy(busy), .done(done), .accepted(accepted), .skipped(skipped),
        .failed_pulses(failed_pulses), .launch(launch), .clear(clear),
        .select_bits(select_bits), .tap_bits(tap_bits), .final_bits(final_bits),
        .arrived(arrived), .discharged(discharged),
        .read_a(read_a), .read_b(read_addr[5:2]), .reliability_count(reliability),
        .majority_ones_count(majority_ones), .uniqueness_count(uniqueness)
    );

    always @(posedge ap_clk) begin
        if (!ap_rst_n) begin
            have_addr <= 0;
            have_data <= 0;
            write_low_byte <= 0;
            write_addr <= 0;
            pending_command <= 0;
            command <= 0;
            s_axi_control_bvalid <= 0;
            s_axi_control_rvalid <= 0;
            s_axi_control_rdata <= 0;
        end else begin
            command <= 0;
            if (s_axi_control_awready && s_axi_control_awvalid) begin
                write_addr <= s_axi_control_awaddr;
                have_addr <= 1;
            end
            if (s_axi_control_wready && s_axi_control_wvalid) begin
                pending_command <= (s_axi_control_wdata[31:3] == 0) ? s_axi_control_wdata[2:0] : 3'b0;
                write_low_byte <= s_axi_control_wstrb[0];
                have_data <= 1;
            end
            if (have_addr && have_data) begin
                if (write_addr == 12'h010 && write_low_byte && !busy)
                    command <= pending_command;
                have_addr <= 0;
                have_data <= 0;
                s_axi_control_bvalid <= 1;
            end else if (s_axi_control_bready)
                s_axi_control_bvalid <= 0;

            if (s_axi_control_rvalid && s_axi_control_rready)
                s_axi_control_rvalid <= 0;
            if (s_axi_control_arready && s_axi_control_arvalid) begin
                s_axi_control_rvalid <= 1;
                case (read_addr)
                    12'h000: s_axi_control_rdata <= {30'b0, done && command == 0, busy || command != 0};
                    12'h004: s_axi_control_rdata <= 32'h50554601;
                    12'h018: s_axi_control_rdata <= done ? accepted : 0;
                    12'h01c: s_axi_control_rdata <= done ? skipped : 0;
                    12'h020: s_axi_control_rdata <= done ? failed_pulses : 0;
                    default: begin
                        if (read_addr[11:6] == 6'h04 && read_addr[1:0] == 0)
                            s_axi_control_rdata <= reliability;
                        else if (read_addr[11:6] == 6'h05 && read_addr[1:0] == 0)
                            s_axi_control_rdata <= majority_ones;
                        else if (read_addr[11:10] == 2'b01 && read_addr[1:0] == 0)
                            s_axi_control_rdata <= uniqueness;
                        else
                            s_axi_control_rdata <= 0;
                    end
                endcase
            end
        end
    end
endmodule
