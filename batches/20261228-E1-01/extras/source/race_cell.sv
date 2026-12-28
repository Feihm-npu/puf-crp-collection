// The two rails of a placement are translated copies. Every lower cell sits
// three rows above its upper counterpart, with the same BEL, the same input
// pins and the same relative routes. A stage therefore adds no fixed delay
// difference between the rails, only process variation.
//
// The rails switch almost together, so nothing may let one edge disturb the
// other. Each stage gates a rail before it reaches the other rail: in a race,
// exactly one input of every LUT changes. With both rails on one multiplexer
// LUT, a straight stage passed on only about 78% of the time difference between
// the rails, and the early stages hardly affected the response. The row spacing
// keeps wires that switch together apart.
module race_cell (
    input wire clk,
    input wire launch,
    input wire clear,
    input wire [63:0] select_bits,
    input wire [2:0] mode,
    input wire [43:0] trim,
    output reg tap_bit,
    output wire final_bit,
    output wire arrived,
    output wire discharged
);
    wire [64:0] upper, lower;
    wire [4:0] first, race_arrived, race_discharged;

    // One register starts both rails. With a register per rail, the mismatch
    // between the two registers and their clock branches was three times the
    // spread of a stage delay. In several placements it decided most responses.
    wire launch_q;
    (* DONT_TOUCH = "TRUE" *)
    FDRE #(.INIT(1'b0)) launch_register (.C(clk), .CE(1'b1), .R(1'b0), .D(launch), .Q(launch_q));
    wire launch_upper_q = launch_q;
    wire launch_lower_q = launch_q;
    trim_lut launch_upper_trim (.in(launch_upper_q), .code(trim[41:40]), .out(upper[0]));
    trim_lut launch_lower_trim (.in(launch_lower_q), .code(trim[43:42]), .out(lower[0]));

    // A select of 1 crosses the rails. The gate that is not selected stays low.
    for (genvar s = 0; s < 64; s = s + 1) begin : stage
        wire upper_kept, upper_moved, lower_kept, lower_moved;
        (* DONT_TOUCH = "TRUE" *)
        LUT2 #(.INIT(4'h2)) upper_straight (.I0(upper[s]), .I1(select_bits[s]), .O(upper_kept));
        (* DONT_TOUCH = "TRUE" *)
        LUT2 #(.INIT(4'h8)) upper_cross (.I0(upper[s]), .I1(select_bits[s]), .O(upper_moved));
        (* DONT_TOUCH = "TRUE" *)
        LUT2 #(.INIT(4'h2)) lower_straight (.I0(lower[s]), .I1(select_bits[s]), .O(lower_kept));
        (* DONT_TOUCH = "TRUE" *)
        LUT2 #(.INIT(4'h8)) lower_cross (.I0(lower[s]), .I1(select_bits[s]), .O(lower_moved));
        (* DONT_TOUCH = "TRUE" *)
        LUT2 #(.INIT(4'he)) upper_join (.I0(upper_kept), .I1(lower_moved), .O(upper[s+1]));
        (* DONT_TOUCH = "TRUE" *)
        LUT2 #(.INIT(4'he)) lower_join (.I0(lower_kept), .I1(upper_moved), .O(lower[s+1]));
    end

    // Arbiters 0 to 2 are the feed-forward taps after stages 24, 8 and 4.
    // Arbiter 3 ends the 16-stage chain and arbiter 4 the 64-stage chain.
    for (genvar a = 0; a < 5; a = a + 1) begin : arbiters
        localparam integer OUTPUT_INDEX = a == 0 ? 25 : a == 1 ? 9 : a == 2 ? 5 : a == 3 ? 16 : 64;
        race_arbiter arbiter (
            .upper(upper[OUTPUT_INDEX]), .lower(lower[OUTPUT_INDEX]), .clear(clear),
            .trim(trim[a*8 +: 8]), .first(first[a]),
            .arrived(race_arrived[a]), .discharged(race_discharged[a])
        );
    end

    always @* begin
        case (mode)
            1: tap_bit = first[0];
            2: tap_bit = first[1];
            3: tap_bit = first[2];
            default: tap_bit = 0;
        endcase
    end
    assign final_bit = mode == 4 ? first[3] : first[4];
    assign arrived = mode == 4 ? race_arrived[3] : race_arrived[4];
    assign discharged = mode == 4 ? race_discharged[3] : race_discharged[4];
endmodule

// The output is 1 when the upper rail arrives first. A register needs its data
// before its clock and the two pins have different routes, so the trim codes
// align the rails. Every placement uses the same codes.
module race_arbiter (
    input wire upper,
    input wire lower,
    input wire clear,
    input wire [7:0] trim,
    output wire first,
    output wire arrived,
    output wire discharged
);
    wire [2:0] upper_path, lower_path;
    // One buffer input per rail is the only load an arbiter adds to the chain.
    (* DONT_TOUCH = "TRUE" *)
    LUT1 #(.INIT(2'b10)) upper_buffer (.I0(upper), .O(upper_path[0]));
    (* DONT_TOUCH = "TRUE" *)
    LUT1 #(.INIT(2'b10)) lower_buffer (.I0(lower), .O(lower_path[0]));
    for (genvar t = 0; t < 2; t = t + 1) begin : trims
        trim_lut upper_trim (.in(upper_path[t]), .code(trim[t*2 +: 2]), .out(upper_path[t+1]));
        trim_lut lower_trim (.in(lower_path[t]), .code(trim[4 + t*2 +: 2]), .out(lower_path[t+1]));
    end
    (* DONT_TOUCH = "TRUE" *)
    FDCE #(.INIT(1'b0)) arbiter (
        .C(lower_path[2]), .CE(1'b1), .CLR(clear), .D(upper_path[2]), .Q(first)
    );
    (* DONT_TOUCH = "TRUE" *)
    LUT2 #(.INIT(4'h8)) arrival_lut (.I0(upper_path[0]), .I1(lower_path[0]), .O(arrived));
    (* DONT_TOUCH = "TRUE" *)
    LUT2 #(.INIT(4'h1)) discharge_lut (.I0(upper_path[0]), .I1(lower_path[0]), .O(discharged));
endmodule

// The code selects which of four LUT pins carries the signal. The pins differ
// in route and internal delay, and the logic value never changes.
module trim_lut (
    input wire in,
    input wire [1:0] code,
    output wire out
);
    (* DONT_TOUCH = "TRUE" *)
    LUT6 #(.INIT(64'hff00f0f0ccccaaaa)) delay_lut (
        .I0(in), .I1(in), .I2(in), .I3(in), .I4(code[0]), .I5(code[1]), .O(out)
    );
endmodule
