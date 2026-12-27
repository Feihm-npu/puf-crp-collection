#!/usr/bin/env python3
"""Parse the Vivado timing reports of sta_orig.tcl into per-stage delay tables and the tap-settling slack.

  python3 parse_sta.py <sta out dir> <dest dir>

Inputs : <core>_<path>_<corner>.rpt written by report_timing -input_pins -nets (corner = max | min)
Outputs: stage_delays.tsv, arbiter_inputs.tsv, launch.tsv, tap_settling.tsv, sta_summary.json

Conventions (rtl/apuf_core.v, rtl/ff_apuf_core.v of the 2026-09-17 image):
  rail 0 = top_p, rail 1 = bot_p; stage i: top_p[i+1] = LUT3(I0 = top_p[i], I1 = bot_p[i], I2 = challenge[i]),
  bot_p[i+1] = LUT3(I0 = bot_p[i], I1 = top_p[i], I2 = challenge[i]); challenge bit 1 = cross (I1).
  Arbs:   FDCE with D = top_p[64] (rail 0), C = bot_p[64] (rail 1) -> 1 when the rail-0 edge arrives first.
  FF:     feed_q_reg D = top_p[16], C = bot_p[16] (tap after stage 15); feed_q drives I2 of stage 32.
"""
import csv
import glob
import json
import os
import re
import sys

ROW_ARC = re.compile(r'^\s*(\S+)\s+(\w+) \((Prop_\w+)\)\s+([\d.]+)\s+([\d.]+) [rf]\s+(\S+)\s*$')
ROW_NET = re.compile(r'^\s*net \(fo=(\d+), \w+\)\s+([\d.]+)\s+([\d.]+)\s+(\S+)\s*$')
ROW_PIN = re.compile(r'^\s*(\S+)\s+(?:(\w+)\s+)?[rf]\s+(\S+)\s*$')   # input pins have no delay-type word
P = 'system_i/puf_flam_top/inst/'
STAGE_RE = re.compile(r'g_stage\[(\d+)\]\.u_(top|bot)_mux/(I0|I1)$')
CHAIN_PATHS = ('straight_top', 'straight_bot', 'cross_a', 'cross_b')
TAP_PATHS = ('tap_worst_D', 'tap_worst_C', 'tap_straight_top', 'tap_straight_bot', 'tap_cross_a', 'tap_cross_b')


def parse(path):
    """Ordered path events (the part of the report between the two '----' separators of the data path)."""
    with open(path) as f:
        lines = f.read().splitlines()
    if not lines or lines[0].startswith('ERROR'):
        raise RuntimeError('%s: %s' % (path, lines[0] if lines else 'empty'))
    # rows: [header box] 'Location ...' header, sep #1, launch clock path, sep #2, DATA PATH, sep #3, (capture clock path, sep #4)
    events, seps = [], 0
    for ln in lines:
        if ln.startswith('  ----'):
            seps += 1
            continue
        if seps != 2:
            continue
        m = ROW_ARC.match(ln)
        if m:
            events.append(('arc', m.group(6), m.group(3), float(m.group(4)), float(m.group(5)), m.group(1)))
            continue
        m = ROW_NET.match(ln)
        if m:
            events.append(('net', m.group(4), int(m.group(1)), float(m.group(2)), float(m.group(3))))
            continue
        m = ROW_PIN.match(ln)
        if m and re.search(r'/(I[0-6]|D|C|CE|CLR)$', m.group(3)):
            events.append(('pin', m.group(3), m.group(1)))
    return events


def short(name):
    return name[len(P):] if name.startswith(P) else name


def walk(events):
    """One step per input pin: the net that feeds it (delay, arrival) and the arc that follows."""
    steps, net, pin = [], None, None
    for ev in events:
        if ev[0] == 'net':
            net = ev
        elif ev[0] == 'pin':
            pin = ev
            if net is not None:
                steps.append({'pin': short(pin[1]), 'net': short(net[1]), 'fo': net[2], 'net_delay': net[3],
                              'arrival': net[4], 'loc': pin[2]})
            net = None
        elif ev[0] == 'arc':
            if steps and 'arc' not in steps[-1]:
                steps[-1].update(arc=ev[2], arc_delay=ev[3], out=short(ev[1]), out_arrival=ev[4])
            else:
                steps.append({'arc': ev[2], 'arc_delay': ev[3], 'out': short(ev[1]), 'out_arrival': ev[4], 'loc': ev[5], 'pin': ''})
    return steps


def load(outdir, core, pname, corner):
    p = os.path.join(outdir, '%s_%s_%s.rpt' % (core, pname, corner))
    return walk(parse(p)) if os.path.exists(p) else None


def chain_tables(outdir, core, corner):
    """Per-stage arcs and input-net delays from the four forced chain paths; launch and final-arbiter numbers."""
    t = {i: {} for i in range(64)}
    launch, arb = {}, {}
    for pname in CHAIN_PATHS:
        steps = load(outdir, core, pname, corner)
        if not steps:
            continue
        for s in steps:
            m = STAGE_RE.search(s.get('pin', ''))
            if m:
                i, rail, inp = int(m.group(1)), m.group(2), m.group(3)
                d = t[i]
                d['site_' + rail] = s['loc']
                d['%s_%s_arc' % (rail, inp)] = s['arc_delay']
                d['net_%s_to_%s%s' % (s['net'].rsplit('/', 1)[-1].split('_p')[0], rail, inp)] = s['net_delay']
            elif s.get('pin', '').endswith('u_launch_top/I0'):
                launch.update(net_to_launch_top=s['net_delay'], launch_top_arc=s['arc_delay'], top_p0_arrival=s['out_arrival'])
            elif s.get('pin', '').endswith('u_launch_bot/I0'):
                launch.update(net_to_launch_bot=s['net_delay'], launch_bot_arc=s['arc_delay'], bot_p0_arrival=s['out_arrival'])
            elif s.get('pin', '').endswith(('/q_reg/D', '/q_reg/C', '/final_q_reg/D', '/final_q_reg/C')):
                which = s['pin'].rsplit('/', 1)[0].rsplit('/', 1)[-1]
                arb.setdefault(which, {})['%s_%s' % (s['pin'][-1], pname)] = {
                    'input': s['pin'][-1], 'path': pname, 'net': s['net'], 'load_slice': s['loc'], 'net_delay': s['net_delay'], 'arrival': s['arrival']}
        if steps and steps[0].get('out', '').endswith('launch_r_reg/Q'):
            launch['launch_ff_cq'] = steps[0]['arc_delay']
    for pname in ('worst_D', 'worst_C'):
        steps = load(outdir, core, pname, corner)
        if steps:
            last = steps[-1]
            which = last['pin'].rsplit('/', 1)[0].rsplit('/', 1)[-1]
            arb.setdefault(which, {})['%s_worst' % last['pin'][-1]] = {
                'input': last['pin'][-1], 'path': 'worst (path chosen by the tool)', 'net': last['net'], 'load_slice': last['loc'],
                'net_delay': last['net_delay'], 'arrival': last['arrival'], 'logic_levels': len([s for s in steps if 'arc' in s])}
    return t, launch, arb


def tap_tables(outdir, core, corner):
    arb, sel = {}, {}
    for pname in TAP_PATHS:
        steps = load(outdir, core, pname, corner)
        if not steps:
            continue
        last = steps[-1]
        arb['%s_%s' % (last['pin'][-1], pname[4:])] = {
            'input': last['pin'][-1], 'path': pname[4:], 'net': last['net'], 'load_slice': last['loc'], 'net_delay': last['net_delay'], 'arrival': last['arrival']}
    for pname in ('sel_top', 'sel_bot'):
        steps = load(outdir, core, pname, corner)
        if not steps:
            continue
        cq = [s for s in steps if s.get('out', '').endswith('feed_q_reg/Q')]
        i2 = [s for s in steps if s.get('pin', '').endswith('g_stage[32].u_%s_mux/I2' % pname[-3:])]
        cpin = [s for s in steps if s.get('pin', '').endswith('feed_q_reg/C')]
        sel[pname] = {'c_arrival_on_this_path': cpin[0]['arrival'] if cpin else None,
                      'feed_fdce_cq': cq[0]['arc_delay'] if cq else None, 'q_arrival': cq[0]['out_arrival'] if cq else None,
                      'net_q_to_I2': i2[0]['net_delay'] if i2 else None, 'I2_arrival': i2[0]['arrival'] if i2 else None,
                      'I2_arc': i2[0].get('arc_delay') if i2 else None, 'I2_slice': i2[0]['loc'] if i2 else None}
    return arb, sel


def dp_bounds(t, launch):
    """Earliest / latest arrival of each rail signal at every stage boundary over all challenge patterns
    (one corner): A[rail][s] = arrival of the rail signal at net *_p[s]."""
    res = {}
    for mode, ext in (('earliest', min), ('latest', max)):
        A = {0: {0: launch['top_p0_arrival']}, 1: {0: launch['bot_p0_arrival']}}
        for i in range(64):
            d = t[i]
            A[0][i + 1] = ext(A[0][i] + d['net_top_to_topI0'] + d['top_I0_arc'], A[1][i] + d['net_bot_to_topI1'] + d['top_I1_arc'])
            A[1][i + 1] = ext(A[1][i] + d['net_bot_to_botI0'] + d['bot_I0_arc'], A[0][i] + d['net_top_to_botI1'] + d['bot_I1_arc'])
        res[mode] = A
    return res


def f3(x):
    return '%.3f' % x


def main():
    outdir, dest = sys.argv[1], sys.argv[2]
    os.makedirs(dest, exist_ok=True)
    paths = sorted(CHAIN_PATHS + TAP_PATHS + ('worst_D', 'worst_C', 'sel_top', 'sel_bot'), key=len, reverse=True)
    cores = set()
    for p in glob.glob(os.path.join(outdir, '*_max.rpt')):
        b = os.path.basename(p)[:-len('_max.rpt')]
        for pn in paths:
            if b.endswith('_' + pn):
                cores.add(b[:-len(pn) - 1])
                break
    cores = sorted(cores)
    summary = {}
    with open(os.path.join(dest, 'stage_delays.tsv'), 'w', newline='') as f_stage, \
            open(os.path.join(dest, 'arbiter_inputs.tsv'), 'w', newline='') as f_arb, \
            open(os.path.join(dest, 'launch.tsv'), 'w', newline='') as f_launch, \
            open(os.path.join(dest, 'tap_settling.tsv'), 'w', newline='') as f_tap:
        w_stage = csv.writer(f_stage, delimiter='\t')
        w_stage.writerow(['core', 'stage', 'corner', 'slice_top_lut', 'slice_bot_lut', 'top_I0_arc_ns', 'top_I1_arc_ns', 'bot_I0_arc_ns', 'bot_I1_arc_ns',
                          'net_top_to_topI0_ns', 'net_bot_to_botI0_ns', 'net_top_to_botI1_ns', 'net_bot_to_topI1_ns'])
        w_arb = csv.writer(f_arb, delimiter='\t')
        w_arb.writerow(['core', 'corner', 'arbiter', 'input', 'path', 'net', 'load_slice', 'net_delay_ns', 'arrival_ns'])
        w_launch = csv.writer(f_launch, delimiter='\t')
        w_launch.writerow(['core', 'corner', 'launch_ff_cq_ns', 'net_to_launch_top_ns', 'launch_top_lut1_arc_ns', 'top_p0_arrival_ns',
                           'net_to_launch_bot_ns', 'launch_bot_lut1_arc_ns', 'bot_p0_arrival_ns'])
        w_tap = csv.writer(f_tap, delimiter='\t')
        w_tap.writerow(['core', 'corner', 'tap_C_arrival_latest_ns', 'tap_D_arrival_latest_ns', 'tap_decision_margin_ns(latest C - earliest D)',
                        'feed_fdce_cq_ns', 'net_feed_q_to_stage32_topI2_ns', 'net_feed_q_to_stage32_botI2_ns', 'select_arrival_latest_ns',
                        'data_stage32_inputs_earliest_ns', 'data_stage32_inputs_latest_ns', 'slack_same_corner_ns(earliest data - latest select)',
                        'chain_stage15_out_to_stage32_in_ns'])
        for core in cores:
            isff = core.startswith('ff_')
            summary[core] = {}
            for corner in ('max', 'min'):
                t, launch, arb = chain_tables(outdir, core, corner)
                for i in range(64):
                    d = t[i]
                    w_stage.writerow([core, i, corner, d.get('site_top', ''), d.get('site_bot', ''),
                                      d.get('top_I0_arc', ''), d.get('top_I1_arc', ''), d.get('bot_I0_arc', ''), d.get('bot_I1_arc', ''),
                                      d.get('net_top_to_topI0', ''), d.get('net_bot_to_botI0', ''), d.get('net_top_to_botI1', ''), d.get('net_bot_to_topI1', '')])
                w_launch.writerow([core, corner] + [launch.get(k, '') for k in ('launch_ff_cq', 'net_to_launch_top', 'launch_top_arc', 'top_p0_arrival',
                                                                                 'net_to_launch_bot', 'launch_bot_arc', 'bot_p0_arrival')])
                for which, inputs in sorted(arb.items()):
                    for key, v in sorted(inputs.items()):
                        w_arb.writerow([core, corner, which, v['input'], v['path'], v['net'], v['load_slice'], v['net_delay'], v['arrival']])
                bounds = dp_bounds(t, launch)
                summ = {'arbiter_inputs': arb, 'launch': launch}
                final = 'final_q_reg' if isff else 'q_reg'
                if final in arb:
                    dD = max(v['net_delay'] for k, v in arb[final].items() if k.startswith('D_') and not k.endswith('worst'))
                    dC = max(v['net_delay'] for k, v in arb[final].items() if k.startswith('C_') and not k.endswith('worst'))
                    summ['final_arbiter'] = {
                        'D_arrival_earliest_ns': bounds['earliest'][0][64] + dD, 'D_arrival_latest_ns': bounds['latest'][0][64] + dD,
                        'C_arrival_earliest_ns': bounds['earliest'][1][64] + dC, 'C_arrival_latest_ns': bounds['latest'][1][64] + dC,
                        'net_top_p64_to_D_max_of_patterns_ns': dD, 'net_bot_p64_to_C_max_of_patterns_ns': dC}
                if isff:
                    tarp, sel = tap_tables(outdir, core, corner)
                    for key, v in sorted(tarp.items()):
                        w_arb.writerow([core, corner, 'feed_q_reg', v['input'], v['path'], v['net'], v['load_slice'], v['net_delay'], v['arrival']])
                    cS = [v['arrival'] for k, v in tarp.items() if k.startswith('C_')]
                    dS = [v['arrival'] for k, v in tarp.items() if k.startswith('D_')]
                    c_latest, c_earliest, d_latest, d_earliest = max(cS), min(cS), max(dS), min(dS)
                    feed_cq = max(v['feed_fdce_cq'] for v in sel.values())
                    route = {k: v['net_q_to_I2'] for k, v in sel.items()}
                    select_latest = c_latest + feed_cq + max(route.values())
                    d32, e, l = t[32], bounds['earliest'], bounds['latest']
                    data_earliest = min(e[0][32] + d32['net_top_to_topI0'], e[1][32] + d32['net_bot_to_topI1'],
                                        e[1][32] + d32['net_bot_to_botI0'], e[0][32] + d32['net_top_to_botI1'])
                    data_latest = max(l[0][32] + d32['net_top_to_topI0'], l[1][32] + d32['net_bot_to_topI1'],
                                      l[1][32] + d32['net_bot_to_botI0'], l[0][32] + d32['net_top_to_botI1'])
                    summ['tap'] = {'C_arrival_latest_ns': c_latest, 'C_arrival_earliest_ns': c_earliest, 'D_arrival_latest_ns': d_latest, 'D_arrival_earliest_ns': d_earliest,
                                   'decision_margin_ns(latest C - earliest D)': c_latest - d_earliest,
                                   'feed_fdce_cq_ns': feed_cq, 'net_feed_q_to_stage32_I2_ns': route, 'select_path_details': sel,
                                   'select_arrival_latest_ns': select_latest, 'data_stage32_inputs_earliest_ns': data_earliest,
                                   'data_stage32_inputs_latest_ns': data_latest, 'slack_same_corner_ns(earliest data - latest select)': data_earliest - select_latest,
                                   'chain_stage15_out_to_stage32_in_ns': data_earliest - c_earliest}
                    w_tap.writerow([core, corner, f3(c_latest), f3(d_latest), f3(c_latest - d_earliest), f3(feed_cq), f3(route['sel_top']), f3(route['sel_bot']),
                                    f3(select_latest), f3(data_earliest), f3(data_latest), f3(data_earliest - select_latest), f3(data_earliest - c_earliest)])
                summary[core][corner] = summ
    for core in cores:
        if core.startswith('ff_'):
            s_max, s_min = summary[core]['max']['tap'], summary[core]['min']['tap']
            s_max['slack_slow_corner_ns'] = s_max['slack_same_corner_ns(earliest data - latest select)']
            s_max['slack_fast_corner_ns'] = s_min['slack_same_corner_ns(earliest data - latest select)']
            s_max['slack_cross_corner_ns(earliest fast data - latest slow select)'] = s_min['data_stage32_inputs_earliest_ns'] - s_max['select_arrival_latest_ns']
            s_max['tap_settling_slack_ns'] = min(s_max['slack_slow_corner_ns'], s_max['slack_fast_corner_ns'])
    with open(os.path.join(dest, 'sta_summary.json'), 'w') as f:
        json.dump(summary, f, indent=1, sort_keys=True)
    for core in cores:
        if core.startswith('ff_'):
            s = summary[core]['max']['tap']
            print('%s tap settling slack: slow corner %.2f ns, fast corner %.2f ns, cross-corner %.2f ns | tap decision margin %.2f ns | chain(15->32) %.2f ns'
                  % (core, s['slack_slow_corner_ns'], s['slack_fast_corner_ns'], s['slack_cross_corner_ns(earliest fast data - latest slow select)'],
                     s['decision_margin_ns(latest C - earliest D)'], s['chain_stage15_out_to_stage32_in_ns']))
        a = summary[core]['max'].get('final_arbiter', {})
        if a:
            print('%s final arbiter (slow corner): D %.2f..%.2f ns, C %.2f..%.2f ns' % (core, a['D_arrival_earliest_ns'], a['D_arrival_latest_ns'],
                                                                                       a['C_arrival_earliest_ns'], a['C_arrival_latest_ns']))


if __name__ == '__main__':
    main()
