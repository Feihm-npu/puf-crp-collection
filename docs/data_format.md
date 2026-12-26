# 数据格式

`tools/validate.py` 按本文件检查每个批次；本文件与脚本不一致时以脚本为准，并请告诉我们。

## 1. 批次目录

```
batches/<batch_id>/
  metadata.json                      必需，UTF-8 JSON
  SHA256SUMS                         必需，tools/make_manifest.py 生成
  data/<design_id>/<device_id>.csv.gz  必需，每个设计、每个器件一个文件
  extras/...                         可选：STA 报告、RTL 摘要、照片、测量脚本
  README.md 或 notes.md              可选：本批次的说明
```

- `batch_id`：`YYYYMMDD-E1-NN` 或 `YYYYMMDD-E2-NN`（日期为测量结束日，NN 为当天序号），必须与目录名相同。
  模拟批次以 `SYN-` 开头，只用于演练，不提交。
- 一个批次只含一块板（`Z7010` 或 `U200`）：所有器件的 `board_id` 必须等于 `hardware.board_id`。两块板分别交付。
- `design_id`、`device_id`：只用字母、数字、`-`、`_`，最长 40 个字符。`device_id` 写成 `<board_id>-P<两位序号>`，如 `Z7010-P03`；
  同一个序号在四个 E1 设计中指同一个摆放位置。
- 每个 `metadata.json` 中声明的设计与器件组合都必须有数据文件；确实缺失的组合写进 `missing` 并给出原因。
- 每个文件不超过 50 MiB。顶层只允许上面列出的文件，其他内容放 `extras/`。

## 2. 数据文件

gzip 压缩的 ASCII CSV，首行为表头，每个挑战一行，行序与挑战文件相同：

```
challenge_index,challenge_hex,ones,repeats
0,1cca58ff5915440b,0,11
1,bfdc8e657e6d4465,11,11
...
```

| 列 | 含义 |
|---|---|
| `challenge_index` | 挑战文件中的行号，从 0 开始，按顺序 |
| `challenge_hex` | 实际施加的挑战，照抄挑战文件（大小写不限）；位序见 docs/E1_feedforward.md 第 5 节 |
| `ones` | R 次重复测量中最终仲裁器输出为 1 的次数，0 ≤ ones ≤ R |
| `repeats` | R，等于 `metadata.json` 的 `repeats` |
| `tap_ones` | 可选，仅 FF 设计且 `tap_output_observed = true`：R 次中 tap 仲裁器输出为 1 的次数 |

## 3. metadata.json

模板：`docs/metadata_template_E1.json`、`docs/metadata_template_E2.json`。字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | 整数 | 固定为 1 |
| `batch_id` | 字符串 | 见第 1 节 |
| `experiment` | `"E1"` 或 `"E2"` | |
| `synthetic` | 布尔 | 实测数据为 `false` |
| `supersedes` | 字符串或 null | 本批次取代的旧批次 |
| `date_measured` | `"YYYY-MM-DD"` | |
| `repeats` | 整数 | 每个挑战的重复次数 R，取奇数，至少 5 |
| `hardware.board_id` | `"Z7010"` 或 `"U200"` | 本批次的板（模拟批次可用其他名字） |
| `hardware.fpga_part` | 字符串 | FPGA 器件的完整型号（含封装和速度等级） |
| `hardware.board_model` | 字符串 | 开发板或加速卡型号 |
| `hardware.arbiter_circuit` | 字符串 | 仲裁器电路与接法；默认"D 触发器，轨 0 接 D，轨 1 接时钟"（docs/E1_feedforward.md 第 3 节第 4 条） |
| `hardware.toolchain` | 字符串 | 综合与布局布线工具及版本 |
| `hardware.rtl_commit` | 字符串 | RTL 仓库的提交号或版本 |
| `hardware.clock_mhz` | 数字或 null | 测量控制逻辑的时钟 |
| `hardware.notes` | 字符串 | 宏单元、布线锁定方法等 |
| `conditions.temperature_c`、`conditions.supply_voltage_v` | 数字或 null | 测量条件 |
| `conditions.warmup_minutes` | 数字或 null | |
| `conditions.notes` | 字符串 | 重复测量的顺序（连续或整轮交错）等 |
| `designs` | 列表 | 每个设计一项，见下表 |
| `devices` | 列表 | 每项 `{"device_id", "board_id", "placement", "notes"}`；`board_id` 等于 `hardware.board_id`，`placement` 写 pblock 名或坐标 |
| `missing` | 列表 | 每项 `{"design_id", "device_id", "reason"}` |

`designs` 的每一项：

| 字段 | 适用 | 说明 |
|---|---|---|
| `design_id` | 全部 | E1：`ff_24_40`、`ff_8_12`、`ff_4_8`、`apuf_k64`；E2：`apuf_k64`、`apuf_k16` |
| `type` | 全部 | `"ff"` 或 `"apuf"` |
| `k` | 全部 | 64 或 16 |
| `challenge_file` | 全部 | 仓库内的相对路径，如 `challenges/E1_k64_n10000.csv.gz` |
| `challenge_file_sha256` | 全部 | 该文件的 SHA256，见 `challenges/SHA256SUMS` |
| `bit_to_stage` | 全部 | `"identity"`、`"reversed"` 或长度 k 的列表（第 j 项为 bit j 控制的级；默认 `"identity"`） |
| `bit_one_means` | 全部 | `"straight"` 或 `"cross"`（默认 `"cross"`） |
| `conventions_confirmed_against_rtl` | 全部 | 布尔；对照 RTL 确认本设计的约定字段后改为 `true`，否则校验不通过 |
| `tap_after_stage` | ff | a，tap 仲裁器接在第 a 级输出端（从 0 计） |
| `ff_stage` | ff | b，tap 输出驱动的级（从 0 计） |
| `ff_mode` | ff | `"replace"` 或 `"xor"`（默认 `"replace"`） |
| `tap_one_means` | ff，replace 模式 | `"straight"` 或 `"cross"`（默认 `"cross"`） |
| `arbiters_same_orientation` | ff | 布尔，见 docs/E1_feedforward.md 第 4 节（默认 `true`） |
| `tap_output_observed` | ff | 布尔，是否有 `tap_ones` 列 |
| `tap_settling_checked` | ff | 布尔，是否核对过时序条件（docs/E1_feedforward.md 第 3 节第 6 条）；`false` 时照常交付 |
| `tap_settling_slack_ns` | ff | 数字或 null：tap 仲裁器到第 b 级选择端这条路径的 STA slack（纳秒）；为负时照常交付 |
| `notes` | 全部 | 字符串 |

## 4. 校验和

`python3 tools/make_manifest.py batches/<batch_id>` 为批次目录下除 `SHA256SUMS` 外的所有文件写一行
`<sha256>  <相对路径>`，格式与 `sha256sum` 相同。写完最后一个文件后再运行；之后任何改动都需要重新生成并重新校验。
