# 批次 20261227-E1-01：原镜像 `system_wrapper_apuf_ff_20260917.bit` 的补测（Z7010，E1）

按 TASKS.md 第 2 节"补测原镜像"交付。在一块 Zybo Z7-10（XC7Z010，`board_id = Z7010`）上，用 12-26 用过的原镜像
`system_wrapper_apuf_ff_20260917.bit`（SHA-256 `224cc1fd…26dd`）测量镜像中的全部 4 个通道：

| 设计 | 通道（器件） | 结构 | 挑战 | 重复 |
|---|---|---|---|---|
| `orig_apuf_k64` | `lane0`–`lane3` = `g_oi_apuf[0..3].u_oi_core`，64 级 APUF | `challenges/E1_k64_n10000.csv.gz` 全部 10⁴ 个，按文件顺序 | 每个挑战 11 次 |
| `orig_ff_15_32` | `lane0`–`lane3` = `g_ff_apuf[0..3].u_ff_core`，64 级单 loop FF，`tap_after_stage = 15`，`ff_stage = 32` | 同上 | 同上，另读回 tap 仲裁器（`tap_ones`） |

采集时间 2026-12-27 17:49:24–17:50:01（+08:00，主机 UTC；板上时钟未校准，显示 2020-12-06），每个文件 10 000 行，
每行一个挑战，`ones` 为 11 次中最终仲裁器输出 1 的次数。`data/` 共 8 个 csv.gz，`python3 tools/validate.py` 输出 `VALID`。

## 1. 结果（多数表决，`extras/summary.json`）

| 设计 | 通道 | 1 的比例 | 可靠性（单次读数与多数一致） | 11 次全一致 | 与其他通道的汉明距离（6 对） |
|---|---|---:|---:|---:|---|
| `orig_apuf_k64` | lane0 | 0.522 | 0.9986 | 0.994 | |
| | lane1 | 0.607 | 0.9979 | 0.991 | 0.392, 0.451, 0.508, 0.459, 0.422, 0.343；平均 **0.429** |
| | lane2 | 0.587 | 0.9985 | 0.994 | |
| | lane3 | 0.563 | 0.9984 | 0.993 | |
| `orig_ff_15_32` | lane0 | 0.613 | 0.9976 | 0.989 | |
| | lane1 | 0.611 | 0.9978 | 0.990 | 0.397, 0.408, 0.408, 0.402, 0.436, 0.378；平均 **0.405** |
| | lane2 | 0.631 | 0.9979 | 0.991 | |
| | lane3 | 0.600 | 0.9981 | 0.992 | |
| tap 仲裁器（`tap_ones`） | lane0–3 | 0.480 / 0.573 / 0.538 / 0.668 | ≥ 0.998 | ≥ 0.992 | 平均 0.383 |

- 没有多数表决平局；每个通道有 0.6 %–1.1 % 的挑战 11 次读数不完全一致（`orig_apuf_k64` 每通道 62–95 个，`orig_ff_15_32` 83–108 个）。
- 各轮之间没有漂移：每一轮与多数表决的一致率 0.997–0.999。
- 与 12-27 推送的预检（1024 个随机挑战）一致：APUF 通道间汉明距离 42.7 %、FF 41.3 %，1 的比例 54 %–59 % / 60 %–64 %。
- 响应与挑战的汉明重量无关（相关系数 |r| < 0.02）。两个设计的通道之间、tap 与最终输出之间的汉明距离都在 0.40–0.52，互不相关。
- 4 条通道对 24 %（APUF）/ 28 %（FF）的挑战给出相同的多数响应。

## 2. 镜像、寄存器与约定字段（对照 RTL 逐项确认）

镜像内容：块设计 `ps7`（M_AXI_GP0，FCLK0 = 100 MHz）+ `puf_flam_top` AXI4-Lite 从设备（基地址 0x40000000）。
镜像里有 5 个 64 级 APUF 核（`u_core` 和 `g_oi_apuf[0..3]`）和 4 个 FF(15,32) 核（`g_ff_apuf[0..3]`），都是普通 RTL
（每级 2 个 `LUT3 #(.INIT(8'hCA))`，LUT1 触发缓冲，FDCE 仲裁器），Vivado 2025.2 默认综合与实现：没有级宏、pblock、
相对布局、引脚锁定或布线锁定，也没有用户约束。`u_core` 是 flam/ct 族共用的核，不属于本批次。

一次测量（`extras/scripts/capture_orig_z7010.py`，与冻结服务 `puf_server_apuf_ff_20260917.py` 的
`measure_apuf_lanes()` / `measure_ff_lanes()` 寄存器序列完全相同）：
`CHAL_LO 0x00 ← C[31:0]`、`CHAL_HI 0x04 ← C[63:32]`（两者都回读核对）→ `OI_CTRL 0x30 ← 1`（APUF 通道）或
`FF_CTRL 0x40 ← 1`（FF 通道）→ 轮询 busy → 读 `OI_RESP 0x34` / `FF_RESP 0x44`。CFG 寄存器 `0x10` 全程为 `0x00080804`
（`arb_clr` 4 拍、`launch` 8 拍、`settle` 8 拍，即 `puf_flam_top.v` 的复位值）。

| 字段 | 取值 | RTL 依据（`extras/rtl/`） |
|---|---|---|
| `bit_to_stage` | `"identity"` | `puf_flam_top.v` 324–325 行：`challenge_q[31:0]`/`[63:32]` ← `CHAL_LO`/`CHAL_HI`；`apuf_core.v` 55、63 行与 `ff_apuf_core.v` 41、46、50 行：`challenge[i]` 接第 i 级两个 LUT3 的 I2 |
| `bit_one_means` | `"cross"` | `LUT3 #(.INIT(8'hCA))`：O = I2 ? I1 : I0，I1 是另一条轨，选择位 1 时交叉 |
| 仲裁器电路 | D 触发器，轨 0 接 D、轨 1 接时钟 | `apuf_core.v` 72–80 行、`ff_apuf_core.v` 55–61 行：`always @(posedge bot_final or posedge arb_clr) q <= top_final`，轨 0（`top_p`）先到输出 1；docs/E1 第 3 节第 4 条的默认电路 |
| `tap_after_stage` | 15 | `ff_apuf_core.v` 9、27、31 行：`FEED_TAP = 15`，`feed_q` 的 D = `top_p[16]`、CLK = `bot_p[16]`，即接在第 15 级（从 0 计）输出端 |
| `ff_stage` | 32 | `ff_apuf_core.v` 10、38–39 行：`FEED_STAGE = 32`，第 32 级的 `stage_sel = feed_q` |
| `ff_mode` | `"replace"` | 第 32 级不再使用 `challenge[32]` |
| `tap_one_means` | `"cross"` | `feed_q = 1` 时第 32 级 LUT3 的 I2 = 1 → 取 I1（交叉） |
| `arbiters_same_orientation` | `true` | tap 仲裁器与最终仲裁器都是轨 0 接 D、轨 1 接 CLK |
| `tap_output_observed` | `true` | `FF_RESP[9:6] = ff_feed_resp_wire`（`puf_flam_top.v` 382 行），每次测量与最终响应一起读回，即 `tap_ones` |
| `tap_settling_checked` / `tap_settling_slack_ns` | `true` / **1.64** | 见第 4 节 |

通道编号：APUF 通道 k = `OI_RESP[2+k]`（`oi_resp_all_q`），FF 通道 k = `FF_RESP[k]`、tap = `FF_RESP[6+k]`。
原镜像的 FF 是单次触发：tap 仲裁器在同一次赛跑中（第 15 级之后）锁存，`feed_q` 直接驱动第 32 级的选择端。

**约定字段的独立核对（`extras/sta/sta_model_vs_measurement.json`）。** 用镜像布线后检查点的 STA 延迟
（`extras/sta/parsed/`）按上面的约定把每个挑战的两条轨延迟逐级相加，"轨 0 先到输出 1"，得到 STA 模型对 10⁴ 个挑战的预测，
再与本批次的多数表决比较：声明的约定（identity、位 1 = 交叉、tap 在第 15 级后、tap 为 1 时交叉）在慢角下预测正确
**APUF 92.8 %–95.7 %、FF 最终输出 89.9 %–92.6 %、tap 91.9 %–94.6 %**；把任一约定改错（位 1 = 直通、位序反转、两者都改）
就降到 43 %–57 %（无关响应的水平）。在模型余量最大的 1/4 挑战上，APUF 与 tap 的预测正确率为 100 %，FF 最终输出为 98 %–99 %。
这说明 `bit_to_stage`、`bit_one_means`、tap 位置与方向、仲裁器方向都记对了。

## 3. 测量流程与条件

1. 采集前先复现 12-25 的全零现象（第 5 节），再从 `/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit`（板上副本，
   SHA-256 与主机上的构建产物一致）经 Linux FPGA manager 把镜像写入 PL（17:39:22 +08:00；写入 `/lib/firmware/puf_flam.bin`，
   其 SHA-256 `4d793dd8…` 等于把 .bit 配置数据逐 32 位字节交换后的哈希）。
2. 预热 600 s（17:39:22–17:49:22）。板子自 12-21 20:10 开机以来一直上电（uptime 5.9 天，`boot_id b0ba8bdc…`，与 12-26 复测同一次开机）。
3. 预热前后各做一次寄存器核对：CFG = `0x00080804`，挑战寄存器对 5 个模式回读正确，两个状态机的 done 标志在每次测量后为 1。
4. 11 轮交错测量：每轮先 APUF 通道组、再 FF 通道组，各按文件顺序跑完 10⁴ 个挑战；相邻挑战约 165 µs，一轮每组 1.6–1.9 s。
   每次测量都回读挑战寄存器并检查 done 标志（220 000 次测量全部通过，任何一次失败脚本即中止、不产出数据）。
5. 条件：室温、额定电压。22 组读数中 XADC 结温 54.63–55.98 °C（均值 55.62 °C），VCCINT 0.9917–0.9932 V（均值 0.9927 V）。
6. 采集后 1 分钟，用冻结的 TCP 服务（`apuf_lanes` / `ff_lanes`）重读前 2000 个挑战：与本批次多数表决的一致率每通道
   99.7 %–99.95 %，与各轮读数的一致率 99.6 %–99.9 %（`extras/crosscheck_tcp.json`），即直接寄存器采集与原服务采集等价。
7. 板端保留的采集服务进程（PID 22706，12-22 启动）全程未动；采集结束时 PL 仍为原镜像，`fpga_manager` 状态 `operating`。

## 4. STA（`extras/sta/`）

`sta_orig.tcl` 打开镜像的布线后检查点（`extras/rtl/system_wrapper_routed.dcp`，Vivado 2025.2），对 4 个 APUF 通道、4 个 FF 通道
和 `u_core` 报告：每个单元的 slice/BEL（`cells.tsv`、`parsed/stage_sites.tsv`）、每条网络的布线（`sta_raw_reports.tar.gz` 里的 `nets.tsv`）、
每一级两个 LUT 在两种挑战值下的弧延迟和 4 个输入的布线延迟（`parsed/stage_delays.tsv`，慢角和快角），以及到仲裁器两路输入的
延迟（`parsed/arbiter_inputs.tsv`）。

- **tap 建立余量**（`parsed/tap_settling.tsv`）：第 15 级输出端的两条沿传到第 32 级 4 个数据输入端的最早时间，减去 tap 仲裁器
  （轨 1 到 CLK 最晚 + FDCE 的 C→Q + 到第 32 级两个 I2 的布线）的到达时间，对所有挑战模式取最坏：
  慢角 lane0/1/2/3 = 6.78 / 3.50 / 2.03 / 3.15 ns，快角 = 2.91 / 2.89 / 1.64 / 2.18 ns。`tap_settling_slack_ns = 1.64`（最小值，lane2 快角）。
  docs/E1 第 3 节第 6 条的时序条件在原镜像 (15, 32) 上满足。
- 最终仲裁器的两路输入不对称：8 个通道里 D 都是同 slice 的 O6→D 直连（0 ns），CLK 经一跳通用布线 0.53–0.78 ns，
  轨 0 系统性领先 0.5–0.8 ns（FF 通道 1 的比例 60 %–63 % 与此一致）。tap 仲裁器两路 0.36–0.83 ns，各通道不同。
- 每个核 128 个 LUT3 + 2 个 LUT1 散布在 38–48 个 slice（约 SLICE_X0..X31、Y17..Y37），级间网络每跳 0.3–1.5 ns，
  两个负载的延迟也不同；直通路径（全 0 挑战）到最终仲裁器的 C−D 差在 4 个 APUF 通道上为 −8.8 / −6.4 / −6.0 / −1.8 ns（慢角），
  即每个通道的版图系统偏差各不相同——这是原镜像唯一性正常的原因（见 `extras/implementation_comparison.md`）。

## 5. 12-25 原镜像数据全零的原因（TASKS.md 第 1 节要求写明）

**原因在比特流这一环：采集时 PL 里装的并不是原镜像。** 12-25 11:37 的采集（`collections/20261225-Z7010`）通过一直在运行的
冻结服务进行，服务进程的参数和磁盘上的 .bit 哈希都正确，但 PL 的内容在它启动之后被别的流程改写过，而服务不读任何镜像标识寄存器。

板上内核日志（`fpga_manager`，每次写 PL 都有一行；用 uptime 换算成主机时间，±2 s）：

| 主机时间（+08:00） | 事件 |
|---|---|
| 12-22 02:32–02:39 | 服务启动，写入原镜像 `puf_flam.bin`（6 次） |
| 12-25 00:03:12–00:07:51 | `unified_fpga` 预试依次写入 6 个测试镜像，最后一个是 `puf_E2_apuf_k16.bin`，**没有恢复原镜像** |
| **12-25 11:37:16–11:37:21** | **全零采集**：PL 中是 `puf_E2_apuf_k16.bin`（16 级 APUF 测试镜像，寄存器表不同） |
| 12-25 11:43:46–11:44:04 | 12-25 FF 采集写入 3 个测试镜像后，写入 `puf-ff-quality.GNyWAQIJ_restore.bin`（哈希等于 `puf_flam.bin`）恢复原镜像 |
| 12-26 11:05:58–11:06:16、17:06:46–17:07:33 | 两次复测/预试写测试镜像后都恢复了原镜像 |
| 12-27 17:38:16–17:38:23 | 本批次前的复现（下文），随后恢复原镜像；17:39:22 再次写入原镜像并预热 |

**复现（`extras/zero_1225/repro.json`）。** 把同一个 `/lib/firmware/puf_E2_apuf_k16.bin` 再写入 PL，直接调用冻结服务里未改动的函数：
`measure_apuf_lanes()` 和 `measure_ff_lanes()` 对 12-25 面板的前 8 个挑战都返回 `[0,0,0,0]`，每次约 120 µs，**没有任何报错**，
与 12-25 的现象（全零、无异常、每 1024 个挑战 0.12–0.15 s）完全一致；恢复原镜像后同样的函数立即返回正常的响应
（与写入测试镜像之前逐位相同）。原因是读出寄存器这一环随比特流一起失效：服务写的 `OI_CTRL 0x30`、`FF_CTRL 0x40` 和读的
`OI_RESP 0x34`、`FF_RESP 0x44` 在测试镜像里是 TAP_0/TIMING/TAP_1 等别的寄存器（ID 寄存器 `0x00 = 0x01104000`），busy 位读回 0、
响应寄存器读回 0。bank 选择（`apuf_lanes`/`ff_lanes`）和触发序列本身没有问题：同一段服务代码在同一次开机里，PL 一装回原镜像
就给出有效数据（12-26 11:05 复测：可靠性 99.87 %/99.82 %，片内唯一性 42.99 %/38.75 %）。

**之后的采集为什么不受影响。** 从 12-25 11:44:04 起，每次采集时 PL 里都是原镜像：内核日志显示 12-25、12-26 的每次测试镜像写入
之后都有一次原镜像写入，其间没有别的写 PL 操作；本批次更是在预热前显式重新写入原镜像（哈希核对），并且每次测量都检查挑战寄存器
回读和 done 标志——这两项在 12-25 的全零采集里是没有的，如果镜像不对，done 标志不会置位，脚本会直接中止。

## 6. 原镜像与测试镜像的差别

见 `extras/implementation_comparison.md`（TASKS.md 第 1 节"Z7010：测试镜像的唯一性过低"第 1 条）：每级用的单元、级宏与摆放、
布线锁定方式、仲裁器电路及其两路输入的布线、原镜像的来源（RTL 哈希、构建脚本、约束文件），以及为什么测试镜像唯一性只有 2.6 %–3.6 %
而原镜像约 40 %。

## 7. 文件

```
metadata.json, SHA256SUMS, README.md
data/orig_apuf_k64/lane{0..3}.csv.gz      challenge_index,challenge_hex,ones,repeats
data/orig_ff_15_32/lane{0..3}.csv.gz      同上，另有 tap_ones
extras/capture/        原始采集：每次测量的完整响应字（OI_RESP/FF_RESP，uint16）、拆出的通道位和 tap 位（uint8，
                       形状 (挑战, 轮, 通道)）、capture.json（全部核对、时间、XADC、内核日志、固件文件表）、运行日志
extras/capture_dryrun/ 采集前的 64 挑战 × 3 次试运行
extras/zero_1225/     12-25 全零的复现记录与脚本
extras/scripts/       capture_orig_z7010.py（板上）、crosscheck_tcp.py、build_batch.py、write_metadata.py
extras/board/         采集结束后的板状态（boot_id、服务进程、哈希、内核日志）
extras/crosscheck_tcp.json, extras/summary.json
extras/sta/           sta_orig.tcl、parse_sta.py、sta_model_check.py、cells.tsv、parsed/*.tsv|json、
                       sta_raw_reports.tar.gz（172 份 report_timing 原始报告 + nets.tsv）
extras/rtl/           原镜像的 RTL、构建脚本、生成的约束、.bit、布线后 .dcp、.xsa、实现报告、build_manifest.json（SHA-256）
extras/implementation_comparison.md
```

## 8. 范围与限制

- 只有一块板、一次开机、室温额定电压；没有断电、温度或电压变化。
- 原镜像没有硬件标识寄存器，`device_id` 按任务要求用通道号 `lane0`–`lane3`；两个设计在同一通道号下是不同的核、不同的位置，
  只共用各自通道组的挑战寄存器和触发信号。
- 挑战位 32 在 FF 设计中不被使用（replace 模式），其对响应的影响只通过 `tap_ones` 体现。
