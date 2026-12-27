# 原镜像与测试镜像在实现上的差别（Z7010）

本文回答 TASKS.md 第 1 节"Z7010：测试镜像的唯一性过低"第 1 条：说明原镜像与测试镜像在实现上的差别，
并写明原镜像的来源。数据来自两套工程的源文件、构建脚本和实现后的数据库（路径见文末），STA 数字由
`extras/sta/sta_orig.tcl` 对原镜像的布线后检查点重新报告得到。

| 项目 | 原镜像 `system_wrapper_apuf_ff_20260917.bit`（2026-09-17） | 测试镜像 `apuf_k64 / ff_24_40 / ff_8_12 / ff_4_8 / apuf_k16`（2026-12-25，`unified_fpga/`） |
|---|---|---|
| RTL | `fpga/rtl/{apuf_core,ff_apuf_core,puf_flam_top,...}.v`，普通 RTL，只有 `KEEP_HIERARCHY / DONT_TOUCH / KEEP` 属性 | `unified_fpga/rtl/{puf_dev_core,puf_multi_top}.v`，一个 `puf_dev_core` = 一个"级宏" |
| 每级用的单元 | 每级 2 个 `LUT3 #(.INIT(8'hCA))`（`u_top_mux`、`u_bot_mux`，DONT_TOUCH）：O = I2 ? I1 : I0，I0/I1 = 两条轨，I2 = 挑战位；引脚由综合器任意分配 | 每级 2 个 `LUT6 #(.INIT(64'hCACACACACACACACA))`，综合后化简为 LUT3；构建脚本锁定引脚 `LOCK_PINS I0:A4 I1:A5 I2:A6`（两条轨在 A4/A5，选择在最后一层 A6） |
| 触发 | 顶层 `ff_launch_r_reg`（APUF 通道为 `oi_launch_r_reg`）+ 每个核 2 个 `LUT1` 缓冲（`u_launch_top/bot`，同一 slice） | 宏内 `u_launch_reg`（FDCE）+ `u_launch_top/bot`（LUT1，锁定 I0:A2），放在摆放位置的第 0 行 |
| 级宏 / 摆放 | **没有级宏、没有摆放约束**：Vivado 默认布局布线。每个核的 130 个单元散布在 38–48 个 slice 里（范围约 SLICE_X0..X31、Y17..Y37），相邻两级常在不同 tile 列、不同行（如 `ff_lane0`：第 0 级 SLICE_X0Y23，第 7 级 X8Y21，第 62 级 X26Y35，见 `extras/sta/parsed/stage_sites.tsv`） | **固定级宏**：每个位置占一对 tile 列 `CLBLL_L_Xn + CLBLM_R_Xn+1`，k = 64 用 10 行（触发行、8 行×8 级、仲裁器行），k = 16 用 4 行；第 s 级放在所在行的第 `(s mod 8)/2` 个 slice（列序 1 0 3 2），轨 0 为 A/B 开关、轨 1 为 C/D 开关；每个单元 `LOC + BEL` 固定。32 个（k=64）和 64 个（k=16）位置见 `unified_fpga/build/<variant>/slots.tsv`，`build_report.json` 记 32/32、64/64 个位置与"黄金位置"逐单元、逐引脚、逐节点相同 |
| 级间布线 | 默认布线器自由布线，无锁定。每条级间网络 2 个负载，延迟差异大：原镜像每级两条轨的延迟差（直通：LUT 弧差 + 网络差）平均约 0.1–0.4 ns，标准差 0.3–0.5 ns，且**每个核各不相同** | **布线锁定**：先布控制网络；黄金位置（6 号）在 `CONTAIN_ROUTING` 的 pblock 内布线，再把布线字符串复制到所有位置并固定；逐位置校验单元、引脚、布线、节点（`VERIFY PASS`）。FF 设计先重放 `apuf_k64` 的链路布线，tap 分支与 `u_tap/Q` 最后布（`reference_deviations.tsv`） |
| 仲裁器电路 | FDCE：轨 0（`top_p[64]`）接 D，轨 1（`bot_p[64]`）接 CLK，`arb_clr` 异步清零；轨 0 先到输出 1。APUF 通道与 FF 通道的最终仲裁器、FF 的 tap 仲裁器 `feed_q_reg`（D = `top_p[16]`，CLK = `bot_p[16]`）都是这种接法 | 相同电路：`u_arb` FDCE，轨 0 接 D、轨 1 接 CLK，`CE = arb_en`、`CLR = arb_clr`；FF 的 `u_tap` 同向，另有只驱动读回的副本 `u_tap_mon` |
| 仲裁器两路输入的布线 | 由布线器决定，**不对称**：最终仲裁器 8 个通道里 D 都是同 slice 的 O6→D 直连（0.000 ns），CLK 经一跳通用布线（0.53–0.78 ns，如 `{CLBLL_LL_D CLBLL_LOGIC_OUTS15 WR1BEG_S0 SR1BEG_S0 ER1BEG1 CLK1 CLBLL_LL_CLK}`），轨 0 系统性领先约 0.5–0.8 ns；APUF 通道还各有一个 `LUT1` 调试缓冲（`top_p_inst/bot_p_inst`，KEEP 的 dbg 线）。tap 仲裁器：D 0.36–0.77 ns，CLK 0.41–0.83 ns（`extras/sta/parsed/arbiter_inputs.tsv`） | **手工布线、对称**：D `LOGIC_OUTS8 - BYP_ALT1 - BYP1 - AX`（0.385 ns），CLK `LOGIC_OUTS10 - FAN_ALT5 - FAN_BOUNCE5 - CLK1`（0.382 ns），节点不相交；tap 仲裁器的两路是第 a 级两条链路网络的分支，同样手工等长布线 |
| FF 反馈方式 | 单次触发：tap 仲裁器在同一次赛跑中先锁存，`feed_q` 直接驱动第 32 级的 I2（replace 模式）；STA tap 建立余量（最早数据到达 − 最晚选择到达）慢角 2.0–6.8 ns、快角 1.6–2.9 ns（`extras/sta/parsed/tap_settling.tsv`） | 相同：单次触发，`u_tap/Q` 直接驱动第 b 级选择端 |
| 实测唯一性（位置间汉明距离） | 42.7 %（APUF 4 通道）、41.3 %（FF (15,32) 4 通道），本批次见 README | 2.78 % / 3.60 % / 2.67 % / 3.53 %（各 32 位置）、2.64 %（apuf_k16，64 位置） |

## 为什么原镜像唯一性正常而测试镜像过低

- 仲裁器 PUF 的响应由两条轨的延迟差决定：Δ = Δ_版图 + Δ_工艺 + 噪声。Δ_版图 由每一级两个 LUT 的引脚弧延迟
  和每一段级间布线的延迟累加而成，是确定性的、每个版图不同的；Δ_工艺 是随机的、每块芯片不同的，量级只有几十 ps。
- 原镜像里每个核的版图都不同（默认布局布线，级间网络延迟 0.3–1.5 ns 不等，两个负载的延迟也不同），所以每个核的
  Δ_版图 是一个不同的"随机"矢量，远大于 Δ_工艺。STA 直通路径（全 0 挑战）的 C−D 差在四个 APUF 通道上分别为
  −8.8、−6.4、−6.0、−1.8 ns（慢角），各通道不同，因此不同通道对同一挑战给出不同的响应（唯一性约 40 %）。
- 测试镜像把 32 个位置做成**逐节点相同的平移拷贝**。每个位置内每一级的两条轨虽然"对称设计"（同一 LUT 的 A4/A5），
  但轨 0 开关和轨 1 开关在不同的 BEL（A6LUT/B6LUT 与 C6LUT/D6LUT）、不同 slice，级间布线也各不相同，每一级仍有
  一个固定的 Δ_版图；32 个位置累加出**完全相同**的 Δ_版图，而它远大于 Δ_工艺，于是 32 个位置对绝大多数挑战给出同一响应，
  只在 Δ_版图 接近 0 的少数挑战上因工艺偏差而不同（唯一性 2.6–3.6 %）。APUF 测试镜像同样过低，说明问题在级内与仲裁器输入的
  对称性，而不在 FF 结构。
- 结论：只让各位置布线相同不够，还必须让**每一级的两条路径延迟对称**（两个开关用相同资源、两条轨的进入引脚与级间布线等长），
  使 Δ_版图 接近 0，响应才会由工艺偏差决定。原镜像没有做这种对称，而是靠各通道版图不同获得"唯一性"，两者机制不同。

## 原镜像的来源

- RTL 不在版本控制之下（`fpga/` 不是 Git 仓库），用 SHA-256 标识：`apuf_core.v` a57d907b…、`ff_apuf_core.v` 4eb6135e…、
  `puf_flam_top.v` f8d2394c…、`puf4x4_core.v` f4ed6372…、`tpdoa_race_core.v` 43f05cde…（完整值见 `extras/rtl/build_manifest.json`，
  源文件副本在 `extras/rtl/`）。
- 构建脚本 `fpga/bd/build_ff.tcl`：Vivado v2025.2 (64-bit) SW Build 6299465，`xc7z010clg400-1`，板文件
  `digilentinc.com:zybo-z7-10:1.2`；块设计 `system`：`processing_system7`（M_AXI_GP0，FCLK0 = 100 MHz）+ `puf_flam_top`
  AXI4-Lite 从设备，基地址 0x40000000；综合、实现均用默认设置（`launch_runs synth_1 / impl_1`）。
- 约束文件：没有用户约束。只有 Vivado 自动生成的 `synth_1/dont_touch.xdc`（块设计和 IP 的 `KEEP_HIERARCHY SOFT`）和
  块设计自动化产生的 PS7 预置、时钟、复位文件（`puf_variants.gen/sources_1/bd/system/*.xdc`，副本见 `extras/rtl/`）。
- 产物：`system_wrapper.bit` 头 `UserID=0XFFFFFFFF;Version=2025.2`，2026/09/17 16:57:21；板上副本
  `/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit`，SHA-256 `224cc1fd…26dd`，与 `fpga/build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper.bit`
  及 12-25 以前各交付包中的副本一致。布线后检查点 `system_wrapper_routed.dcp` 和硬件平台 `puf_variants_hw.xsa` 一起放在 `extras/rtl/`。
- 固件：`puf_server_apuf_ff_20260917.py`（`fpga/ps_sw/puf_server.py`，SHA-256 a057df2c…），本批次复用其寄存器常量、`Mmio` 类和
  `load_bitstream()`。

## 来源文件

- 原镜像：`/home/fei-zl-share/fei_space/puf_exp/fpga/{rtl,bd,ps_sw,build_ff}`；本批次 `extras/sta/`（`sta_orig.tcl`、`parse_sta.py`、`parsed/*.tsv`、`sta_raw_reports.tar.gz` 里的 172 份 `*.rpt` 与 `nets.tsv`）。
- 测试镜像：`/home/fei-zl-share/fei_space/puf_exp/unified_fpga/{rtl,scripts,sim,build}`（`README.md`"How identical placements are made"、`scripts/build.tcl`、`build/<variant>/build_report.json`）。
- 实测数字：`measurements/puf-quality/20261226/README.md`（12-27 推送）与本批次 README。
