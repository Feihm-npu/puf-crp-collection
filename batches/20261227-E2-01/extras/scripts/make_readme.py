"""README.md of both batches, all numbers taken from summary.json / metadata.json / the STA json files."""
import json, sys, numpy as np
wt = {'E1': sys.argv[1], 'E2': sys.argv[2]}; bid = {'E1': '20261227-E1-02', 'E2': '20261227-E2-01'}
sta = json.load(open('sta/parsed/sta_model_vs_measurement.json')); cap = json.load(open('full3/capture.json')); h0 = open('full3_host_start.txt').read().strip()
sp = json.load(open('sta/parsed_pilot/slack_split.json'))
for e in ('E1', 'E2'):
    B = '%s/batches/%s' % (wt[e], bid[e]); m = json.load(open(B + '/metadata.json')); s = json.load(open(B + '/extras/summary.json')); D = [d['design_id'] for d in m['designs']]
    t = '| 设计 | 位置数 | 1 的比例（最小–最大） | 可靠性（最低） | 位置间汉明距离 平均（最小–最大） | 与 STA 模型一致（平均 / 最低位置） |' + (' tap 建立余量 |' if e == 'E1' else '') + '\n|---|---:|---|---:|---|---|' + ('---:|' if e == 'E1' else '') + '\n'
    for d in m['designs']:
        x = s[d['design_id']]; mc = sta['model_check'][d['design_id']]['slow']['final']; h = x['pairwise_hamming']; o = x['ones_fraction_per_placement']
        t += '| `%s` | %d | %.3f–%.3f | %.4f | **%.3f**（%.3f–%.3f） | %.1f %% / %.1f %% |' % (d['design_id'], len(o), min(o), max(o), min(x['reliability_per_placement']), h['mean'], h['min'], h['max'], 100 * np.mean(mc), 100 * min(mc))
        t += (' %s |' % ('%.1f ns' % d['tap_settling_slack_ns'] if 'tap_settling_slack_ns' in d else '—') if e == 'E1' else '') + '\n'
    c = sta['wrong_convention_controls']; f = lambda d, k: '%.0f %%' % (100 * np.mean(c[d][k]))
    ctl = '；'.join('`%s`：位 1 = 直通 %s，位序反转 %s，挑战位错一级 %s / %s' % (d, f(d, 'bit 1 = straight'), f(d, 'bit order reversed'), f(d, 'bit index off by +1'), f(d, 'bit index off by -1')) + (('，tap 输出 1 = 直通 %s，tap 位置错一级 %s / %s' % (f(d, 'tap 1 = straight'), f(d, 'tap stage off by -1'), f(d, 'tap stage off by +1'))) if e == 'E1' and d != 'apuf_k64' else '') for d in D)
    r = '''# 批次 %s：%s（Z7010）

%s
数据在 `data/<设计>/Z7010-Pxx.csv.gz`，每个位置一个文件，每个挑战一行，行序与挑战文件相同，每个挑战重复 11 次。`tools/validate.py` 输出 `VALID`。

## 使用前请先看：各位置的布线不相同

- 规格要求同一块板上各摆放位置布线相同（docs/E1_feedforward.md 第 3 节第 1、3 条，docs/E2_apuf.md 第 2 节第 2 条）。**本批次不满足这一条**：
  和原镜像一样，每条链由 Vivado 默认布局布线独立完成，没有级宏、相对布局或布线锁定，各位置的相对布局全部不同。
- 因此下表的位置间汉明距离包含版图差异，**不能当作纯工艺偏差的唯一性**。布线相同的测试镜像只有 2.6%%–3.6%%，见 20261227-E1-01 的 `extras/implementation_comparison.md`。
- 之所以这样做，是按 TASKS.md 第 1 节第 2 条在原镜像的结构上只改 tap 级和反馈级；原镜像本身没有可以复制的级宏，所以"复制到更多位置"只能是复制 RTL。
- docs/E2_apuf.md 要求布线不同的位置用不同的 `design_id`。这里仍用规定的 `design_id`，每个 `device_id` 就是一个独立的版图，需要时可以按文件拆开。**是否接受请你们决定**。
%s
## 结果（多数表决）

%s
完整数字（每个位置、每一轮）见 `extras/summary.json`。
%s
## 镜像与测量

- 镜像 `system_wrapper_multi.bit`（SHA-256 `%s`）：32 条 64 级链和 64 条 16 级链（`apuf_core.v`，原镜像的模块），Vivado 2025.2 默认设置。寄存器表见 `puf_orig_multi.v` 文件头。
- 四个 k = 64 设计共用同一组物理级和布线，只有 MODE 寄存器不同。RTL、构建脚本、比特流、布线后检查点和仿真在 E1 批次的 `extras/rtl/`。
- FF 设计每次测量触发两次：第一次触发锁存 tap 仲裁器并存入寄存器，由它驱动第 b 级；清零并等待 50 ns 后第二次触发，得到响应。`tap_ones` 是实际用来驱动第 b 级的值。APUF 只触发一次。
- 采集开始（写入 PL）%s（主机 UTC），预热 10 分钟，室温、额定电压。每个设计 11 轮，每轮按文件顺序跑完全部挑战。每次测量都核对完成计数器。
- 环境温度没有测量；`temperature_c` 是芯片结温。采集结束后已把原镜像写回 PL。

## 约定字段的核对

对照 RTL 确认：bit j 控制第 j 级，1 = 交叉，轨 0 接 D、轨 1 接 CLK%s。另用布线后的 STA 延迟逐级预测每个挑战的响应，与实测多数表决比较（见上表“与 STA 模型一致”列）。
余量最大的 1/4 挑战上一致率为 %s。故意改错约定时一致率明显下降：%s。

## 文件

`extras/capture/`：原始响应字（gzip 的 .npy，形状为 挑战 × 轮，第 k 位 = 位置 k；`_resp_hi` 为位置 32–63）、`capture.json`、运行日志；`extras/scripts/`：采集、打包和 STA 脚本；`extras/sta/`：每级延迟、单元位置、模型核对%s。
''' % (bid[e], '`ff_24_40`、`ff_8_12`、`ff_4_8`、`apuf_k64`，32 个位置' if e == 'E1' else '`apuf_k64` 32 个位置，`apuf_k16` 64 个位置',
       '四个设计使用同一组 32 个位置，挑战为 `challenges/E1_k64_n10000.csv.gz` 的全部 10⁴ 个。' if e == 'E1' else '挑战为 `challenges/E2_k64_n100000.csv.gz` 的全部 10⁵ 个和 `challenges/E2_k16_all65536.csv.gz` 的全部 2¹⁶ 个。`apuf_k64` 的 32 个位置就是 E1 批次 20261227-E1-02 的位置，在同一次采集中测得。',
       '' if e == 'E1' else '- `apuf_k64` 和 `apuf_k16` 的同号位置是两组不同的单元，坐标分别写在 `devices[].placement`。镜像只有 32 个 64 级位置，P32–P63 的 `apuf_k64` 列在 `missing`。\n', t,
       ('' if e == 'E2' else '''
同一位置上，FF 设计与 `apuf_k64` 多数响应不同的比例：%s。

## 预检中发现并修正的两个问题

正式采集前做了三版镜像，前两版只跑了预检，数据不交付：

1. **单次触发时 tap 来不及稳定。** 默认布线下，(8, 12) 和 (4, 8) 的 STA 余量在多数位置为负，按 1000 个挑战估计分别有 %.0f %% 和 %.0f %% 的测量中，信号沿先于 tap 输出到达第 b 级。
   tap 为 1 且余量为负时，实测与 FF 模型的一致率从 %.0f %% / %.0f %% 降到 %.0f %% / %.0f %%。改为两次触发后余量见上表。
2. **仲裁器清零释放太晚。** 原镜像的状态机在触发的同一拍释放 `arb_clr`，而第二版镜像中受影响位置的清零网络延迟约 6.6–7.8 ns（慢角 STA），与信号沿到达第 4 级后 tap 的时间相近，(4, 8) 有 6 个位置的 tap 几乎恒为 0。
   现在提前 50 ns 释放。20261227-E1-01 的 (15, 32) 的 tap 在第 16 级之后，实测与模型一致率 91.9 %%–94.6 %%，没有这个现象。
''' % ('，'.join('`%s` %.1f %%' % (d, 100 * v) for d, v in s['same_placement_difference_from_apuf_k64'].items()), 100 * sp['ff_8_12']['fraction_negative_slack'], 100 * sp['ff_4_8']['fraction_negative_slack'],
        100 * sp['ff_8_12']['agree_tap1_slack_positive'], 100 * sp['ff_4_8']['agree_tap1_slack_positive'], 100 * sp['ff_8_12']['agree_tap1_slack_negative'], 100 * sp['ff_4_8']['agree_tap1_slack_negative'])),
       cap['bit_sha256'], h0, '；tap 仲裁器与最终仲裁器同向，tap 输出替换第 b 级的挑战位，1 = 交叉' if e == 'E1' else '',
       '，'.join('`%s` %.1f %%' % (d, 100 * np.mean(sta['model_check'][d]['slow']['final_top_quarter_margin'])) for d in D), ctl, '；`extras/pilots/`：三版镜像的预检统计；`extras/rtl/`：RTL、仿真、构建和镜像' if e == 'E1' else '。镜像和 RTL 见 E1 批次 20261227-E1-02 的 `extras/rtl/`')
    open(B + '/README.md', 'w').write(r); print(r if e == 'E1' else r[:2600])
