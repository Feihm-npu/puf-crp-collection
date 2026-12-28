module quality_engine #(
    parameter integer SETTLE = 16,
    parameter integer POSITIONS = 20
) (
    input wire clk,
    input wire resetn,
    input wire start,
    input wire [2:0] mode,
    input wire [63:0] challenge,
    output reg busy,
    output reg done,
    output reg failed,
    output reg [POSITIONS-1:0] launch,
    output reg clear,
    output wire [63:0] select_bits,
    output reg [2:0] active_mode,
    input wire [POSITIONS-1:0] tap_bits,
    input wire [POSITIONS-1:0] final_bits,
    input wire [POSITIONS-1:0] arrived,
    input wire [POSITIONS-1:0] discharged,
    output reg [POSITIONS*8-1:0] counts
);
    localparam integer REPEATS = 11;
    localparam [2:0] IDLE = 0, DRAIN = 1, ARM = 2, PULSE = 3, MEASURE = 4;
    localparam integer POSITION_WIDTH = $clog2(POSITIONS);

    reg [2:0] state;
    reg [POSITION_WIDTH-1:0] position;
    reg [3:0] repetition;
    reg [63:0] active_challenge;
    reg [7:0] delay_cycles;
    reg second_pulse, feedback_bit;

    (* ASYNC_REG = "TRUE" *) reg [POSITIONS-1:0] tap_meta, tap_sync;
    (* ASYNC_REG = "TRUE" *) reg [POSITIONS-1:0] final_meta, final_sync;
    (* ASYNC_REG = "TRUE" *) reg [POSITIONS-1:0] arrived_meta, arrived_sync;
    (* ASYNC_REG = "TRUE" *) reg [POSITIONS-1:0] discharged_meta, discharged_sync;

    wire feedback = active_mode >= 1 && active_mode <= 3;
    reg [63:0] feedback_mask;
    always @* begin
        case (active_mode)
            1: feedback_mask = 64'b1 << 40;
            2: feedback_mask = 64'b1 << 12;
            3: feedback_mask = 64'b1 << 8;
            default: feedback_mask = 0;
        endcase
    end
    // Hold the replaced input low for the tap measurement.
    assign select_bits = (active_challenge & ~feedback_mask)
                         | ((second_pulse && feedback_bit) ? feedback_mask : 64'b0);

    always @(posedge clk) begin
        tap_meta <= tap_bits;
        tap_sync <= tap_meta;
        final_meta <= final_bits;
        final_sync <= final_meta;
        arrived_meta <= arrived;
        arrived_sync <= arrived_meta;
        discharged_meta <= discharged;
        discharged_sync <= discharged_meta;
    end

    always @(posedge clk) begin
        if (!resetn) begin
            state <= IDLE;
            busy <= 0;
            done <= 0;
            failed <= 0;
            launch <= 0;
            clear <= 1;
            active_challenge <= 0;
            active_mode <= 0;
            position <= 0;
            repetition <= 0;
            delay_cycles <= 0;
            second_pulse <= 0;
            feedback_bit <= 0;
            counts <= 0;
        end else if (state == IDLE && start) begin
            busy <= 1;
            done <= 0;
            failed <= 0;
            active_challenge <= challenge;
            active_mode <= mode;
            position <= 0;
            repetition <= 0;
            second_pulse <= 0;
            counts <= 0;
            delay_cycles <= SETTLE - 1;
            state <= DRAIN;
        end else if ((state == DRAIN && delay_cycles == 0 && !discharged_sync[position])
                     || (state == MEASURE && !arrived_sync[position])) begin
            launch <= 0;
            clear <= 1;
            failed <= 1;
            busy <= 0;
            done <= 1;
            state <= IDLE;
        end else begin
            case (state)
                DRAIN: begin
                    if (delay_cycles == 0) begin
                        clear <= 0;
                        delay_cycles <= 3;
                        state <= ARM;
                    end else
                        delay_cycles <= delay_cycles - 1;
                end
                ARM: begin
                    if (delay_cycles == 0) begin
                        launch[position] <= 1;
                        delay_cycles <= SETTLE - 1;
                        state <= PULSE;
                    end else
                        delay_cycles <= delay_cycles - 1;
                end
                PULSE: begin
                    if (delay_cycles == 0)
                        state <= MEASURE;
                    else
                        delay_cycles <= delay_cycles - 1;
                end
                MEASURE: begin
                    launch <= 0;
                    clear <= 1;
                    delay_cycles <= SETTLE - 1;
                    state <= DRAIN;
                    if (feedback && !second_pulse) begin
                        feedback_bit <= tap_sync[position];
                        counts[position*8+4 +: 4] <= counts[position*8+4 +: 4] + tap_sync[position];
                        second_pulse <= 1;
                    end else begin
                        counts[position*8 +: 4] <= counts[position*8 +: 4] + final_sync[position];
                        second_pulse <= 0;
                        if (repetition == REPEATS - 1) begin
                            repetition <= 0;
                            if (position == POSITIONS - 1) begin
                                busy <= 0;
                                done <= 1;
                                state <= IDLE;
                            end else
                                position <= position + 1'b1;
                        end else
                            repetition <= repetition + 1'b1;
                    end
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
