# 当前任务（2026-12-26 更新）

仓库地址：`https://github.com/Feihm-npu/puf-crp-collection.git`。
- 请先把 12-26 之前克隆的本地副本中未提交的文件（采集脚本、构建目录等）复制出来，再删除该副本，从上面的地址重新克隆。
- 不要把旧副本中的分支推送到本仓库。
- 两个组已推送的数据都已放回原来的分支名下：`delivery/20261225-crp-z7010`（Z7010）、`u200-puf-quality-collection`（U200）。

## 1. 已推送的数据

| 分支与目录 | 状态 | 还需要 |
|---|---|---|
| `delivery/20261225-crp-z7010`：`collections/20261225-Z7010/` | 两个响应文件全为 0，12-26 的说明已更正 | 在下一个批次的 README 中写明全零的原因（比特流、bank 选择、触发信号、读出寄存器中的哪一环），以及之后的采集为什么不受影响 |
| `delivery/20261225-crp-z7010`：`collections/20261225-Z7010-FF/` | 数据有响应 | 按第 2、3 节重交 |
| `delivery/20261225-crp-z7010`：`collections/20261226-Z7010-repeatability/` | 校验和与 `metrics.json` 的统计量已核对，与数组一致 | 按第 2、3 节重交 |
| `u200-puf-quality-collection`：`measurements/u200-quality/20261226-110440/` | 计数已核对，内部一致；只有汇总计数，没有逐挑战数据 | 按第 2、3 节交 U200 的批次，见本节最后一部分 |

Z7010 的三组数据都还不能作为交付批次：
- 挑战不是规定的文件；
- 格式和目录不符合 docs/data_format.md；
- 每个挑战只测了 5 次，FF 设计只测了 8 个位置；
- 缺少约定字段、时序字段，以及与 FF 设计同位置的 `apuf_k64` 对照。

**Z7010：`ff_24_40`、`ff_8_12`、`ff_4_8` 的唯一性过低**
- 12-26 的复测中，原镜像（`system_wrapper_apuf_ff_20260917.bit`）的 APUF 和 FF (15, 32) 各通道多数表决响应之间的汉明距离为 43% 和 39%。
- 同一块板上，这三个 FF 设计各位置之间只有约 4%：1024 个挑战中有 908–925 个在 8 个位置上响应完全相同，1 的比例约 65%。
- 也就是说，这三个设计的版图带来了远大于工艺差异的系统延迟差，8 个位置的响应几乎相同。

请参照原镜像的级宏、摆放和布线锁定方式，重新实现这三个设计以及 `apuf_k64`、`apuf_k16`；做不到时请说明两者实现上的差别。
级宏单元和布线锁定方式写在 metadata 的 `hardware.notes` 中，STA 延迟报告放在 `extras/`。
重新实现后，先用少量挑战报告每个设计各位置之间的汉明距离和 1 的比例，确认正常后再测完整批次。

**U200：需要逐挑战数据**
- `20261226-110440` 只保存了位置对的汉明距离计数、各位置的不一致读数和多数表决为 1 的个数，没有保存每个挑战的响应，不能作为交付批次。
  交付必须是 docs/data_format.md 规定的逐挑战文件：每个设计、每个位置一个 csv.gz，每个挑战一行，记录 R 次重复中输出为 1 的次数。
  汇总计数可以另放在 `extras/`，但不能代替逐挑战文件。`docs/U200_quality_collection.md` 中"只保存汇总计数"的做法不符合要求，以本文件和 docs/ 中的规格为准。
- 挑战现在由片上 LFSR 生成，主机不知道挑战值。请改为由主机按文件顺序施加规定挑战文件中的挑战。
- FF 设计要做 `ff_24_40`、`ff_8_12`、`ff_4_8`，现在只有 (21, 47)。用两次触发实现反馈（第一次锁存 tap 仲裁器输出，第二次触发前设置第 b 级）的做法可以沿用，请在 `hardware.notes` 中写明。
- 16 个位置的级间布线各不相同（`placement_routes.tsv`）。请锁定相对布局和布线，使各位置相同。
- 响应偏向 1：各位置多数表决为 1 的比例在 51%–100% 之间，平均约 80%；P02 对 10⁴ 个挑战全部输出 1，P11、P15 为 95%–98%。
  请检查仲裁器的接法和到仲裁器两条路径的布线对称性；重新实现后先报告各位置 1 的比例和位置之间的汉明距离，确认正常后再测完整批次。

## 2. 待交付的批次

每块板一个批次，共四个；另有一个 Z7010 补测批次，见表后。

| 批次 | 板 | 设计 | 挑战文件 | 位置数 |
|---|---|---|---|---|
| `YYYYMMDD-E1-NN` | Z7010 | `ff_24_40`、`ff_8_12`、`ff_4_8`、`apuf_k64`，四个设计用同一组位置 | `challenges/E1_k64_n10000.csv.gz` | 至少 8 个，建议 16 个；能放多少放多少 |
| `YYYYMMDD-E1-NN` | U200 | 同上 | 同上 | 至少与 Z7010 相同 |
| `YYYYMMDD-E2-NN` | Z7010 | `apuf_k64`、`apuf_k16` | `challenges/E2_k64_n100000.csv.gz`、`challenges/E2_k16_all65536.csv.gz` | 至少 10 个，建议 20 个 |
| `YYYYMMDD-E2-NN` | U200 | 同上 | 同上 | 同上 |

12-25、12-26 的 Z7010 FF 数据只用了 slot 0、4、…、28 共 8 个位置；请测量所有布线相同的可用位置。

**补测原镜像（Z7010）**：再交一个 E1 批次 `YYYYMMDD-E1-NN`，测 12-26 用过的原镜像 `system_wrapper_apuf_ff_20260917.bit`。
- 设计：`orig_ff_15_32`（FF，`tap_after_stage` = 15，`ff_stage` = 32）和 `orig_apuf_k64`（APUF，k = 64）。
- 挑战：`challenges/E1_k64_n10000.csv.gz`，每个挑战重复 11 次。
- 位置：测镜像中的全部通道（12-26 测了 4 路）。`device_id` 用通道编号，如 `lane0`；`placement` 中分别写明两个设计在该通道的位置。
- 约定字段对照原镜像的 RTL 确认，其余按第 3 节的清单。
- 这个批次不必等第 1 节的重新实现，可以先交。

## 3. 每个批次的检查清单

1. 挑战：按文件顺序施加规定挑战文件中的全部挑战，不使用自己生成的挑战。
2. 每个挑战重复 11 次（至少 5 次，取奇数），记录输出为 1 的次数。
3. 约定字段：对照 RTL 逐项确认 docs/E1_feedforward.md 第 4 节的字段和第 3 节第 4 条的仲裁器电路，
   然后把 `conventions_confirmed_against_rtl` 设为 `true`。
4. FF 设计：填写 `tap_settling_checked` 和 `tap_settling_slack_ns`（tap 仲裁器到第 b 级选择端这条路径的 STA slack），
   (4, 8) 尤其需要；条件允许时读回 tap 输出（`tap_ones` 列）。
5. 格式：数据放在 `batches/<batch_id>/`，每个设计、每个位置一个 csv.gz 文件；`metadata.json` 按
   `docs/metadata_template_E1.json` 或 `docs/metadata_template_E2.json` 填写（docs/data_format.md）。
6. 元数据：写明 RTL 提交号、工具链版本，以及 `timing_register`、`hardware_id` 等寄存器值的含义；采集脚本本身放在 `extras/`
   （12-26 只给了哈希）。板上时钟未校准时，用主机的 UTC 时间记录采集时间并注明，12-26 的做法可以。
7. 运行 `python3 tools/make_manifest.py batches/<batch_id>` 和 `python3 tools/validate.py batches/<batch_id>`，
   输出 `VALID` 才提交。
8. 从最新的 main 新建分支：`git fetch origin && git switch -c delivery/<batch_id> origin/main`。
   `delivery/20261225-crp-z7010` 和 `u200-puf-quality-collection` 只用来保存已推送的数据，请不要再往上提交。
   提交并推送后打标签 `batch/<batch_id>`（README 的"Git 交付流程"）。
9. 不改仓库已有的文件（`README.md`、`TASKS.md`、`docs/`、`tools/`、`challenges/`），12-25 和 12-26 两次都改了顶层 `README.md`；
   批次说明写在 `batches/<batch_id>/README.md`，提交前由人工核对批次 README 和 metadata。
