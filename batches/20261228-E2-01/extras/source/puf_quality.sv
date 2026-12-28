module puf_quality #(
    parameter integer POSITIONS = 64
) (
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
    reg have_addr, have_data;
    reg [11:0] write_addr;
    reg [31:0] write_data;
    reg [3:0] write_strobe;
    reg [63:0] challenge;
    reg [2:0] mode;
    reg start;
    reg [31:0] sequence_number;
    reg [43:0] trim;
    wire busy, done, failed, clear;
    wire [2:0] active_mode;
    wire [POSITIONS-1:0] launch, tap_bits, final_bits, arrived, discharged;
    wire [POSITIONS*8-1:0] counts;
    wire [63:0] select_bits;

    assign s_axi_control_awready = !have_addr && !s_axi_control_bvalid;
    assign s_axi_control_wready = !have_data && !s_axi_control_bvalid;
    assign s_axi_control_arready = !s_axi_control_rvalid;
    assign s_axi_control_bresp = 2'b00;
    assign s_axi_control_rresp = 2'b00;

    wire [11:0] read_addr = s_axi_control_araddr;

    for (genvar p = 0; p < POSITIONS; p = p + 1) begin : placement
        (* KEEP_HIERARCHY = "YES" *)
        race_cell race (
            .clk(ap_clk), .launch(launch[p]), .clear(clear), .select_bits(select_bits),
            .mode(active_mode), .trim(trim),
            .tap_bit(tap_bits[p]), .final_bit(final_bits[p]),
            .arrived(arrived[p]), .discharged(discharged[p])
        );
    end

    quality_engine #(.POSITIONS(POSITIONS)) engine (
        .clk(ap_clk), .resetn(ap_rst_n), .start(start), .mode(mode), .challenge(challenge),
        .busy(busy), .done(done), .failed(failed), .launch(launch), .clear(clear),
        .select_bits(select_bits), .active_mode(active_mode), .tap_bits(tap_bits),
        .final_bits(final_bits), .arrived(arrived), .discharged(discharged), .counts(counts)
    );

    always @(posedge ap_clk) begin
        if (!ap_rst_n) begin
            have_addr <= 0;
            have_data <= 0;
            write_addr <= 0;
            write_data <= 0;
            write_strobe <= 0;
            challenge <= 0;
            mode <= 0;
            start <= 0;
            sequence_number <= 0;
            trim <= 0;
            s_axi_control_bvalid <= 0;
            s_axi_control_rvalid <= 0;
            s_axi_control_rdata <= 0;
        end else begin
            start <= 0;
            if (s_axi_control_awready && s_axi_control_awvalid) begin
                write_addr <= s_axi_control_awaddr;
                have_addr <= 1;
            end
            if (s_axi_control_wready && s_axi_control_wvalid) begin
                write_data <= s_axi_control_wdata;
                write_strobe <= s_axi_control_wstrb;
                have_data <= 1;
            end
            if (have_addr && have_data) begin
                if (!busy && !start && &write_strobe) begin
                    case (write_addr)
                        12'h010: if (write_data <= 4) begin
                            mode <= write_data[2:0];
                            start <= 1;
                            sequence_number <= sequence_number + 1;
                        end
                        12'h014: challenge[31:0] <= write_data;
                        12'h018: challenge[63:32] <= write_data;
                        12'h01c: trim[31:0] <= write_data;
                        12'h020: trim[43:32] <= write_data[11:0];
                        default: begin end
                    endcase
                end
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
                    12'h000: s_axi_control_rdata <= {29'b0, failed && !start, done && !start, busy || start};
                    12'h004: s_axi_control_rdata <= 32'h50554605;
                    12'h008: s_axi_control_rdata <= sequence_number;
                    12'h00c: s_axi_control_rdata <= (16 << 16) | (11 << 8) | POSITIONS;
                    12'h014: s_axi_control_rdata <= challenge[31:0];
                    12'h018: s_axi_control_rdata <= challenge[63:32];
                    12'h01c: s_axi_control_rdata <= trim[31:0];
                    12'h020: s_axi_control_rdata <= {20'b0, trim[43:32]};
                    default: begin
                        if (read_addr >= 12'h100 && read_addr < (12'h100 + POSITIONS) && read_addr[1:0] == 0
                            && done && !failed && !start)
                            s_axi_control_rdata <= counts[read_addr[7:2]*32 +: 32];
                        else
                            s_axi_control_rdata <= 0;
                    end
                endcase
            end
        end
    end
endmodule
