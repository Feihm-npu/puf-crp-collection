module race_cell (
    input wire launch,
    input wire clear,
    input wire [63:0] select_bits,
    output wire tap_bit,
    output wire final_bit,
    output wire arrived,
    output wire discharged
);
    wire [64:0] upper, lower;
    assign upper[0] = launch;
    assign lower[0] = launch;

    for (genvar s = 0; s < 64; s = s + 1) begin : stage
        (* DONT_TOUCH = "TRUE" *)
        LUT3 #(.INIT(8'hca)) upper_mux (
            .I0(upper[s]), .I1(lower[s]), .I2(select_bits[s]), .O(upper[s+1])
        );
        (* DONT_TOUCH = "TRUE" *)
        LUT3 #(.INIT(8'hca)) lower_mux (
            .I0(lower[s]), .I1(upper[s]), .I2(select_bits[s]), .O(lower[s+1])
        );
    end

    // These two clocks are single race edges. Their Q outputs are synchronized
    // before the measurement controller inspects them.
    (* DONT_TOUCH = "TRUE" *)
    FDCE #(.INIT(1'b0)) tap_arbiter (
        .C(lower[22]), .CE(1'b1), .CLR(clear), .D(upper[22]), .Q(tap_bit)
    );
    (* DONT_TOUCH = "TRUE" *)
    FDCE #(.INIT(1'b0)) final_arbiter (
        .C(lower[64]), .CE(1'b1), .CLR(clear), .D(upper[64]), .Q(final_bit)
    );
    assign arrived = upper[64] & lower[64];
    assign discharged = ~upper[64] & ~lower[64];
endmodule
