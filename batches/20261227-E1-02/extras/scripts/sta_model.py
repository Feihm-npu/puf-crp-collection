#!/usr/bin/env python3
"""Delay tables, tap settling slack and STA-model check of the puf_orig_multi image.

  python3 sta_model.py STA_OUT CAPTURE_DIR CHALLENGE_DIR DEST

STA_OUT holds the output of sta_multi.tcl.  For every challenge the arrival of both rails is propagated through the 64 (16) stages
with the routed net delays and LUT arcs of the placement, using the conventions declared in metadata.json (bit j -> stage j, 1 = cross,
tap replaces the select of stage b, 1 = cross, every arbiter outputs 1 when rail 0 (D) arrives before rail 1 (CLK)).
Corners: slow = SLOW_MAX net delays + max-delay arcs, fast = FAST_MIN net delays + min-delay arcs.
Two launches per measurement: the tap latched by the first launch is stored in tap<k>_q_reg, the arbiters are cleared for CLR+1 clock
cycles, released for CLR+1 cycles, and the second launch runs the race.  Tap settling slack of loop (a, b) = earliest edge of the second launch at a data input of
stage b (over all challenge patterns) - arrival of the stored tap at the select of stage b, both counted from the clock edge that stores
the tap.  tap_settling_slack_ns in metadata.json is the smallest value over placements and corners.
"""
import csv, glob, gzip, json, os, re, sys
import numpy as np
OUT, CAP, CH, DEST = sys.argv[1:5]
P = 'system_i/puf/inst/'
CLR = 4                                      # CFG[7:0]: arb_clr is high CLR+1 clock cycles of 10 ns, followed by a gap of CLR+1 cycles before the launch
LOOPS = {'ff_24_40': (24, 40, 1), 'ff_8_12': (8, 12, 2), 'ff_4_8': (4, 8, 3)}
os.makedirs(DEST, exist_ok=True)

net = {'slow': {}, 'fast': {}}
for f in glob.glob(OUT + '/netdelays_*.tsv'):
    for r in csv.DictReader(open(f), delimiter='\t'):
        net['slow'][r['to_pin']] = int(r['slow_max_ps']) / 1000.0
        net['fast'][r['to_pin']] = int(r['fast_min_ps']) / 1000.0
arc = {'slow': {}, 'fast': {}}
RN, last = re.compile(r'^\s*net \(fo=\d+, \w+\)\s+([\d.]+)'), None
RX = re.compile(r'\(Prop_\w+?_(I\d|C)_(?:O|Q)\)\s+([\d.]+)\s+[\d.]+ [rf]\s+(\S+)/(?:O|Q)\s*$')
for f in glob.glob(OUT + '/pos*.rpt'):
    c = 'slow' if f.endswith('_max.rpt') else 'fast'
    for ln in open(f):
        m = RN.match(ln)
        if m: last = float(m.group(1))
        m = re.search(r'\s(\S+[/.](?:u_launch_(?:top|bot)|g_fb_switch\.u_(?:top|bot)_mux)/I0)\s*$', ln)       # launch net and select net of the feedback stages: driven outside the core, delay taken from the path report
        if m: net[c][m.group(1)] = last
        m = RX.search(ln)
        if m: arc[c].setdefault(m.group(3) + '/' + m.group(1), set()).add(float(m.group(2)))
multi = [k for c in arc for k, v in arc[c].items() if len(v) > 1]
for c in arc: arc[c] = {k: (max if c == 'slow' else min)(v) for k, v in arc[c].items()}

def bits(f, k):
    h = [l.split(',')[1] for l in gzip.open(f, 'rt').read().split()[1:]]
    a = np.array([int(x, 16) for x in h], dtype=np.uint64)
    return ((a[:, None] >> np.arange(k, dtype=np.uint64)) & np.uint64(1)).astype(bool)

def chain(base, c, k):
    """per stage: total delay own/other rail -> output of the top and bottom switch, plus the net-only part"""
    N, A = net[c], arc[c]; T = []
    for i in range(k):
        if k == 16: sb, o, x = '', 'I0', 'I1'
        elif i in (40, 12, 8): sb, o, x = 'g_fb_switch.', 'I1', 'I2'
        else: sb, o, x = 'g_switch.', 'I0', 'I1'
        s = '%s/g_stage[%d].%s' % (base, i, sb); r = []
        for sw in ('u_top_mux/', 'u_bot_mux/'):
            for pin in (o, x): r += [N[s + sw + pin], A[s + sw + pin]]
        T.append(r)                 # tt_net tt_arc bt_net bt_arc bb_net bb_arc tb_net tb_arc
    l = [N[base + '/u_launch_%s/I0' % r] + A[base + '/u_launch_%s/I0' % r] for r in ('top', 'bot')]
    return np.array(T), l

def race(T, l, B, base, c, loop=None, conv=(False, False, False, 0)):
    """rails before the final arbiter; conv = (bit 1 is straight, bit order reversed, tap 1 is straight, shift of the bit index) for the wrong-convention controls"""
    k = len(T); n = len(B); t = np.full(n, l[0]); b = np.full(n, l[1]); tap = np.zeros(n, bool); info = {}
    C = B[:, ::-1] if conv[1] else B
    if conv[3]: C = np.roll(C, conv[3], axis=1)
    C = ~C if conv[0] else C
    for i in range(k):
        x = C[:, i]; d = T[i]
        if loop and i == loop[1]:
            x = ~tap if conv[2] else tap
        t, b = np.where(x, b + d[2] + d[3], t + d[0] + d[1]), np.where(x, t + d[6] + d[7], b + d[4] + d[5])
        if loop and i == loop[0]:
            q = '%s/tap%d_q_reg/' % (base, loop[2])
            tD, tC = t + net[c][q + 'D'], b + net[c][q + 'C']; tap = tD < tC
            info['tap'], info['tapm'] = tap, tC - tD
    return t, b, info

def bound(T, l, base, c, loop, p):
    """earliest second-launch edge at a data input of stage b - latest arrival of the stored tap at its select (register clock skew neglected)"""
    lo = list(l); s = '%s/g_stage[%d].g_fb_switch.' % (base, loop[1])
    for d in T[:loop[1]]: lo = [min(lo[0] + d[0] + d[1], lo[1] + d[2] + d[3]), min(lo[1] + d[4] + d[5], lo[0] + d[6] + d[7])]
    d = T[loop[1]]
    path = arc[c][P + 'u_fsm0/launch_reg/C'] + min(lo[0] + d[0], lo[1] + d[2], lo[1] + d[4], lo[0] + d[6])
    sel = arc[c][P + 'tap%d_q_reg[%d]/C' % (loop[2], p)] + max(net[c][s + 'u_top_mux/I0'], net[c][s + 'u_bot_mux/I0'])
    return 2 * (CLR + 1) * 10.0 + path - sel, path - sel

def load(name, tap=False):
    w = np.load('%s/%s_%s_u32.npy' % (CAP, name, 'tap' if tap else 'resp'))
    f = lambda w, n: (((w[..., None] >> np.arange(n, dtype=np.uint32)) & 1).sum(1) * 2 > w.shape[1])
    m = f(w, 32)
    hi = '%s/%s_resp_hi_u32.npy' % (CAP, name)
    return np.concatenate([m, f(np.load(hi), 32)], 1) if os.path.exists(hi) and not tap else m

B64 = bits(CH + '/E1_k64_n10000.csv.gz', 64); B16 = bits(CH + '/E2_k16_all65536.csv.gz', 16)[::7]
have = json.load(open(CAP + '/capture.json'))['jobs']; pre = 'E1_' if 'E1_apuf_k64' in have else ''
n64 = have[pre + 'apuf_k64']['n_challenges']; B64 = B64[:n64]
res = {'multi_valued_arcs': len(multi), 'model_check': {}, 'tap_settling': {}, 'wrong_convention_controls': {}, 'final_arrival_ns': {}}
rows = []
for c in ('slow', 'fast'):
    for k, npos, fmt, b, arb in ((64, 32, 'g_pos64[%d].u_chain', B64, 'final_q_reg'), (16, 64, 'g_pos16[%d].u_core16', B16, 'q_reg')):
        for p in range(npos):
            base = P + fmt % p; T, l = chain(base, c, k)
            for i, r in enumerate(T): rows.append([('pos%d_%02d' % (k, p)), c, i] + ['%.3f' % v for v in r])
            dn = (net[c][base + '/' + arb + '/D'], net[c][base + '/' + arb + '/C'])
            designs = ['apuf_k64'] + list(LOOPS) if k == 64 else ['apuf_k16']
            for d in designs:
                name = (('E2_' if k == 16 else 'E1_') if pre else '') + d
                if k == 16 and have[name]['n_challenges'] != 65536: continue
                m = load(name)[:, p]; m = m[::7] if k == 16 else m
                lp = LOOPS.get(d); t, bo, inf = race(T, l, b, base, c, lp)
                t, bo = t + dn[0], bo + dn[1]; mar = bo - t; big = np.abs(mar) >= np.quantile(np.abs(mar), .75)
                e = res['model_check'].setdefault(d, {}).setdefault(c, {'final': [], 'final_top_quarter_margin': [], 'tap': []})
                e['final'].append(((mar > 0) == m).mean()); e['final_top_quarter_margin'].append(((mar > 0) == m)[big].mean())
                fa = res['final_arrival_ns'].setdefault('%s_%s' % (d, c), [1e9, 0]); fa[0] = min(fa[0], t.min(), bo.min()); fa[1] = max(fa[1], t.max(), bo.max())
                if lp:
                    e['tap'].append((inf['tap'] == load(name, True)[:, p]).mean())
                    s = res['tap_settling'].setdefault(d, {}).setdefault(c, {'slack_ns': [], 'path_minus_select_ns': []})
                    x = bound(T, l, base, c, lp, p); s['slack_ns'].append(x[0]); s['path_minus_select_ns'].append(x[1])
                if c == 'slow':
                    ctl = {'bit 1 = straight': (True, False, False, 0), 'bit order reversed': (False, True, False, 0), 'bit index off by +1': (False, False, False, 1), 'bit index off by -1': (False, False, False, -1)}
                    if lp: ctl['tap 1 = straight'] = (False, False, True, 0)
                    for nm, cv in ctl.items():
                        t2, b2, _ = race(T, l, b, base, c, lp, cv); a = (((b2 + dn[1]) > (t2 + dn[0])) == m).mean()
                        res['wrong_convention_controls'].setdefault(d, {}).setdefault(nm, []).append(a)
                    if lp:
                        for da, db in ((-1, 0), (1, 0)):   # tap taken one stage early / late (model only, arbiter nets of the real tap)
                            t2, b2, _ = race(T, l, b, base, c, (lp[0] + da, lp[1], lp[2])); a = (((b2 + dn[1]) > (t2 + dn[0])) == m).mean()
                            res['wrong_convention_controls'][d].setdefault('tap stage off by %+d' % da, []).append(a)
def r3(o):
    if isinstance(o, dict): return {k: r3(v) for k, v in o.items()}
    if isinstance(o, list): return [r3(v) for v in o]
    return round(float(o), 4) if isinstance(o, (float, np.floating)) else o
json.dump(r3(res), open(DEST + '/sta_model_vs_measurement.json', 'w'), indent=1)
with gzip.GzipFile(DEST + '/stage_delays.tsv.gz', 'wb', mtime=0) as f:
    f.write(('\t'.join(['core', 'corner', 'stage', 'net_top_to_top', 'arc_top_to_top', 'net_bot_to_top', 'arc_bot_to_top', 'net_bot_to_bot', 'arc_bot_to_bot', 'net_top_to_bot', 'arc_top_to_bot']) + '\n' + ''.join('\t'.join(map(str, r)) + '\n' for r in rows)).encode())
print('arcs with several values', len(multi))
for d, v in res['model_check'].items():
    for c, e in v.items(): print(d, c, {k: 'mean %.3f min %.3f' % (np.mean(x), min(x)) for k, x in e.items() if x})
for d, v in res['wrong_convention_controls'].items(): print(d, {k: round(float(np.mean(x)), 3) for k, x in v.items()})
for d, v in res['tap_settling'].items():
    for c, e in v.items(): print(d, c, 'slack min %.3f max %.3f' % (min(e['slack_ns']), max(e['slack_ns'])))
print({k: [round(float(x), 1) for x in v] for k, v in res['final_arrival_ns'].items()})
