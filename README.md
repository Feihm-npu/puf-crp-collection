# PUF CRP 采集与交付

本仓库用于交付 FPGA 上实测的 PUF 挑战–响应对（CRP）。仓库里有采集规格、固定的挑战文件、数据格式和交付校验工具。

**当前任务见 [TASKS.md](TASKS.md)。**

## 两项采集任务

| 任务 | 设计 | 挑战文件 | 规格 |
|---|---|---|---|
| E1 | 64 级单 loop Feed-Forward（FF）PUF，三个 loop (a, b) = (24, 40)、(8, 12)、(4, 8)；另加一个使用同一套级、不带 loop 的 64 级 APUF | `challenges/E1_k64_n10000.csv.gz`（10⁴ 个） | [docs/E1_feedforward.md](docs/E1_feedforward.md) |
| E2 | 64 级 APUF（必做）和 16 级 APUF（建议做） | `challenges/E2_k64_n100000.csv.gz`（10⁵ 个）、`challenges/E2_k16_all65536.csv.gz`（全部 2¹⁶ 个） | [docs/E2_apuf.md](docs/E2_apuf.md) |

数据格式见 [docs/data_format.md](docs/data_format.md)。

## 硬件条件

- 只有两块板：一块 Zybo（Zynq XC7Z010），`board_id` 记为 `Z7010`；一块 Xilinx Alveo U200，`board_id` 记为 `U200`。
- 器件 = 一块板上的一个摆放位置。每个设计在 Z7010 上放它能容纳的最多个布线相同的位置；U200 上放同样多个，
  愿意时可以更多。
- 一个批次只含一块板，两块板分别交付。
- 只在室温、额定电压下测量，不做温度或电压变化。

## 每块板、每个设计的摆放位置数

| 任务 | 最低 | 建议 |
|---|---|---|
| E1（四个设计使用同一组位置） | 8 | 16 |
| E2（64 级和 16 级分别计） | 10 | 20 |

放不下最低数量时，照样测量能放下的全部位置，并在 `metadata.json` 的 `hardware.notes` 中写明。

## 目录

```
README.md
TASKS.md                     当前任务
docs/
  E1_feedforward.md          E1 规格：设计、结构约定、实现要求、约定字段、测量
  E2_apuf.md                 E2 规格
  data_format.md             批次目录、metadata.json 字段、数据文件格式
  metadata_template_E1.json  可直接复制修改的 metadata 模板（默认约定已填，需对照 RTL 确认）
  metadata_template_E2.json
challenges/                  固定的挑战文件（gzip 压缩的 CSV）和 SHA256SUMS；不要修改
tools/
  make_challenges.py         生成挑战文件（已生成并提交，仅供核对）
  make_manifest.py           为一个批次生成 SHA256SUMS（只用 Python 标准库）
  validate.py                交付前的格式校验，并输出均匀性、可靠性和唯一性（Python 3 + numpy）
  make_synthetic_batch.py    生成格式完全相同的模拟批次，用于演练；模拟批次不要提交
  selftest_validate.py       validate.py 的自测：一个正确批次和 15 个错误批次
batches/                     交付的数据放这里，每个批次一个子目录
```

## Git 交付流程

1. 克隆本仓库：`git clone https://github.com/Feihm-npu/puf-crp-collection.git`（推送需要写权限，由仓库所有者添加）。
   每个批次在新分支上交付：`git checkout -b delivery/<batch_id>`。`batch_id` 的格式是
   `YYYYMMDD-E1-NN` 或 `YYYYMMDD-E2-NN`，例如 `20261228-E1-01`。一个批次只含一块板，预计共四个批次：
   E1 和 E2 各在 Z7010、U200 上一个。
2. 按 docs/data_format.md 建 `batches/<batch_id>/`，放入 `metadata.json` 和 `data/` 下的数据文件。
   STA 报告、RTL 摘要、采集脚本、照片等放 `extras/`。
3. 生成校验和：`python3 tools/make_manifest.py batches/<batch_id>`。
4. 校验：`python3 tools/validate.py batches/<batch_id>`，输出 `VALID` 才能提交。
5. 提交并推送分支，再打标签 `batch/<batch_id>`：
   ```
   git add batches/<batch_id>
   git commit -m "E1 batch <batch_id>: board <Z7010|U200>, <位置数> placements, <设计列表>"
   git push origin delivery/<batch_id>
   git tag batch/<batch_id> && git push origin batch/<batch_id>
   ```
6. 我们复核后合并到 `main`。

规则：

- 原始数据提交后不再修改。需要更正时交一个新批次，在新批次的 `metadata.json` 里写 `"supersedes": "<旧 batch_id>"`。
- 不用 Git LFS。数据文件一律是 gzip 压缩的 CSV，每个文件不超过 50 MiB，按摆放位置拆分（一个位置一个文件）。
- 不要改 `README.md`、`TASKS.md`、`challenges/`、`tools/` 和 `docs/`。批次的说明写在批次目录的 `README.md` 里；
  发现规格有问题时开 issue 或直接联系我们。
- 模拟批次（`tools/make_synthetic_batch.py` 生成，`batch_id` 以 `SYN-` 开头）只用于演练，不提交。

## 状态

| 项目 | 状态 |
|---|---|
| 规格与数据格式 | 已定 |
| 挑战文件 | 已生成，校验和见 `challenges/SHA256SUMS` |
| 校验工具 | 已用模拟批次测试，15 种格式错误都能拦下（`python3 tools/selftest_validate.py`） |
| 板 | Z7010（Zybo，XC7Z010）和 Alveo U200，分别交付 |
| 每块板的摆放位置数 | Z7010 能放多少放多少，U200 至少同样多；具体数目待硬件组给出 |
| 仲裁器电路与约定字段 | 默认值见 docs/E1_feedforward.md 第 3 节第 4 条和第 4 节；可以替换，但须在 metadata 中写明并对照 RTL 确认 |
| (4, 8) 是否满足时序 | 未知：照常测量，请提供 tap 到第 b 级路径的 STA slack |
| tap 输出读回 | 可选 |
| 测量接口速度与交付时间 | 待定 |
| STA 报告 | 可选 |
| 温度与电压变化 | 不做 |
| E1、E2 数据 | 待交付，见 TASKS.md |
