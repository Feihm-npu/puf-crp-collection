// =============================================================================
// apuf_core.v  —  Arbiter (Delay) PUF Core
//
// 真实延迟型仲裁器 PUF（FLAM 1 轮配置的硬件实现）：
//   - N 级 switch-box 延迟链，每级 sel = 挑战位 c[i]
//   - 上升沿注入两条路径赛跑；末级仲裁器 DFF：D=top_out，CLK=bot_out
//     (bot 先到则采到 top=0 → Q=0；top 先到则 Q=1)
//   - 延迟来自真实硅片工艺/布线偏差，构成 PUF "权重"
//
// 一次测量时序由顶层 FSM 控制（见 puf_flam_top.v）：
//   arb_clr=1 (复位仲裁器) → arb_clr=0 → launch 0→1 (赛跑) → 读 resp。
// =============================================================================
`timescale 1ns/1ps
`default_nettype none

(* KEEP_HIERARCHY = "TRUE", DONT_TOUCH = "TRUE" *)
module apuf_core #(
    parameter integer N_STAGES = 64
) (
    input  wire                  launch,     // 注入两条路径的上升沿 (idle=0)
    input  wire                  arb_clr,    // 异步复位仲裁器 DFF (active high)
    input  wire [N_STAGES-1:0]   challenge,  // 每级 sel
    output wire                  resp,       // 仲裁结果
    // 调试用：直接观察两路末端
    output wire                  top_out_dbg,
    output wire                  bot_out_dbg
);

    // ---- N 级 switch box：sel=0 直通，sel=1 交叉 ----
    // 这里必须用显式 LUT primitive 和 keep/dont_touch。若用普通连续赋值，
    // 综合器会发现 top/bot 均源自同一个 launch，把延迟链优化成同一根线。
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_STAGES:0] top_p;
    (* KEEP = "TRUE", DONT_TOUCH = "TRUE" *) wire [N_STAGES:0] bot_p;

    (* DONT_TOUCH = "TRUE" *)
    LUT1 #( .INIT(2'b10) ) u_launch_top (
        .I0(launch),
        .O(top_p[0])
    );

    (* DONT_TOUCH = "TRUE" *)
    LUT1 #( .INIT(2'b10) ) u_launch_bot (
        .I0(launch),
        .O(bot_p[0])
    );

    genvar i;
    generate
        for (i = 0; i < N_STAGES; i = i + 1) begin : g_stage
            // LUT3 INIT 8'hCA implements O = I2 ? I1 : I0.
            (* DONT_TOUCH = "TRUE" *)
            LUT3 #( .INIT(8'hCA) ) u_top_mux (
                .I0(top_p[i]),
                .I1(bot_p[i]),
                .I2(challenge[i]),
                .O(top_p[i+1])
            );

            (* DONT_TOUCH = "TRUE" *)
            LUT3 #( .INIT(8'hCA) ) u_bot_mux (
                .I0(bot_p[i]),
                .I1(top_p[i]),
                .I2(challenge[i]),
                .O(bot_p[i+1])
            );
        end
    endgenerate

    (* KEEP = "TRUE" *) wire top_final = top_p[N_STAGES];
    (* KEEP = "TRUE" *) wire bot_final = bot_p[N_STAGES];

    // ---- 仲裁器：D=top, 时钟=bot 上升沿, 异步清零 ----
    // FDCE 行为：bot 上升沿采样 top；top 先到 → Q=1，bot 先到 → Q=0
    reg q;
    always @(posedge bot_final or posedge arb_clr) begin
        if (arb_clr)
            q <= 1'b0;
        else
            q <= top_final;
    end

    assign resp          = q;
    assign top_out_dbg   = top_final;
    assign bot_out_dbg   = bot_final;

endmodule

`default_nettype wire
