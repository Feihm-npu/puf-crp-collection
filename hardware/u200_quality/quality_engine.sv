module quality_engine #(
    parameter integer SETTLE = 16
) (
    input wire clk,
    input wire resetn,
    input wire [2:0] command,
    output reg busy,
    output reg done,
    output reg [31:0] accepted,
    output reg [31:0] skipped,
    output reg [31:0] failed_pulses,
    output reg [15:0] launch,
    output reg clear,
    output wire [63:0] select_bits,
    input wire [15:0] tap_bits,
    input wire [15:0] final_bits,
    input wire [15:0] arrived,
    input wire [15:0] discharged,
    input wire [3:0] read_a,
    input wire [3:0] read_b,
    output wire [31:0] reliability_count,
    output wire [31:0] majority_ones_count,
    output wire [31:0] uniqueness_count
);
    localparam integer REPEATS = 11;
    localparam integer FEEDBACK_STAGE = 47;
    localparam [3:0] IDLE = 0, DRAIN = 1, ARM = 2, PULSE = 3,
                     MEASURE = 4, COMMIT = 5, NEXT_CHALLENGE = 6;

    reg [3:0] state, round_index, position, positions_completed;
    reg [31:0] remaining;
    reg [63:0] challenge;
    reg [7:0] delay_cycles;
    reg use_feedback, second_pulse, feedback_bit, retry;
    reg [3:0] ones [0:15];
    reg [31:0] reliability [0:15];
    reg [31:0] majority_ones [0:15];
    wire [15:0] majority;

    (* ASYNC_REG = "TRUE" *) reg [15:0] tap_meta, tap_sync;
    (* ASYNC_REG = "TRUE" *) reg [15:0] final_meta, final_sync;
    (* ASYNC_REG = "TRUE" *) reg [15:0] arrived_meta, arrived_sync;
    (* ASYNC_REG = "TRUE" *) reg [15:0] discharged_meta, discharged_sync;

    assign select_bits = (use_feedback && second_pulse)
                       ? {challenge[63:FEEDBACK_STAGE+1], feedback_bit, challenge[FEEDBACK_STAGE-1:0]}
                       : challenge;
    assign reliability_count = done ? reliability[read_a] : 32'b0;
    assign majority_ones_count = done ? majority_ones[read_a] : 32'b0;

    wire new_batch = (state == IDLE) && command >= 1 && command <= 4;
    wire arrival_failed = (state == DRAIN && delay_cycles == 0 && !discharged_sync[position])
                       || (state == MEASURE && !arrived_sync[position]);

    wire [31:0] pair_counts [0:15][0:15];
    assign uniqueness_count = done ? pair_counts[read_a][read_b] : 32'b0;

    for (genvar a = 0; a < 16; a = a + 1) begin : position_counter
        assign majority[a] = ones[a] > REPEATS / 2;
        for (genvar b = 0; b < 16; b = b + 1) begin : peer
            if (a < b) begin : pair
                reg [31:0] count;
                assign pair_counts[a][b] = count;
                always @(posedge clk) begin
                    if (!resetn || new_batch)
                        count <= 0;
                    else if (state == COMMIT)
                        count <= count + (majority[a] ^ majority[b]);
                end
            end else begin : unused_pair
                assign pair_counts[a][b] = 0;
            end
        end
    end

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

    integer i;
    always @(posedge clk) begin
        if (!resetn) begin
            state <= IDLE;
            busy <= 0;
            done <= 0;
            launch <= 0;
            clear <= 1;
            accepted <= 0;
            skipped <= 0;
            failed_pulses <= 0;
            remaining <= 0;
            challenge <= 0;
            position <= 0;
            positions_completed <= 0;
            round_index <= 0;
            delay_cycles <= 0;
            use_feedback <= 0;
            second_pulse <= 0;
            feedback_bit <= 0;
            retry <= 0;
            for (i = 0; i < 16; i = i + 1) begin
                ones[i] <= 0;
                reliability[i] <= 0;
                majority_ones[i] <= 0;
            end
        end else if (new_batch) begin
            busy <= 1;
            done <= 0;
            launch <= 0;
            clear <= 1;
            accepted <= 0;
            skipped <= 0;
            failed_pulses <= 0;
            remaining <= (command <= 2) ? 32 : 10000;
            challenge <= (command <= 2) ? 64'h942b806d4a1375ef : 64'h7183d4ac653f5709;
            use_feedback <= !command[0];
            position <= 0;
            positions_completed <= 0;
            round_index <= 0;
            second_pulse <= 0;
            retry <= 0;
            delay_cycles <= SETTLE - 1;
            state <= DRAIN;
            for (i = 0; i < 16; i = i + 1) begin
                ones[i] <= 0;
                reliability[i] <= 0;
                majority_ones[i] <= 0;
            end
        end else if (arrival_failed) begin
            launch <= 0;
            clear <= 1;
            failed_pulses <= failed_pulses + 1;
            if (retry) begin
                skipped <= skipped + 1;
                state <= NEXT_CHALLENGE;
            end else begin
                retry <= 1;
                position <= 0;
                positions_completed <= 0;
                round_index <= 0;
                second_pulse <= 0;
                delay_cycles <= SETTLE - 1;
                state <= DRAIN;
                for (i = 0; i < 16; i = i + 1)
                    ones[i] <= 0;
            end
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
                        launch <= 16'b1 << position;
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
                    if (use_feedback && !second_pulse) begin
                        feedback_bit <= tap_sync[position];
                        second_pulse <= 1;
                        state <= DRAIN;
                    end else begin
                        ones[position] <= ones[position] + final_sync[position];
                        second_pulse <= 0;
                        if (positions_completed == 15) begin
                            positions_completed <= 0;
                            if (round_index == REPEATS - 1) begin
                                state <= COMMIT;
                            end else begin
                                position <= round_index + 1'b1;
                                round_index <= round_index + 1'b1;
                                state <= DRAIN;
                            end
                        end else begin
                            position <= position + 1'b1;
                            positions_completed <= positions_completed + 1'b1;
                            state <= DRAIN;
                        end
                    end
                end
                COMMIT: begin
                    for (i = 0; i < 16; i = i + 1) begin
                        reliability[i] <= reliability[i] + (majority[i] ? REPEATS - ones[i] : {28'b0, ones[i]});
                        majority_ones[i] <= majority_ones[i] + majority[i];
                    end
                    accepted <= accepted + 1;
                    state <= NEXT_CHALLENGE;
                end
                NEXT_CHALLENGE: begin
                    if (remaining == 1) begin
                        busy <= 0;
                        done <= 1;
                        state <= IDLE;
                    end else begin
                        challenge <= {challenge[62:0], challenge[63] ^ challenge[62] ^ challenge[60] ^ challenge[59]};
                        remaining <= remaining - 1;
                        position <= 0;
                        positions_completed <= 0;
                        round_index <= 0;
                        second_pulse <= 0;
                        retry <= 0;
                        delay_cycles <= SETTLE - 1;
                        state <= DRAIN;
                        for (i = 0; i < 16; i = i + 1)
                            ones[i] <= 0;
                    end
                end
                default: begin
                    state <= IDLE;
                end
            endcase
        end
    end
endmodule
