#!/usr/bin/env python3
"""Check the convention fields of batch 20261227-E1-01 against the measurement with the STA delay model of the image.

  python3 sta_model_check.py --batch <batch dir>            (needs numpy)

The per-stage delays of extras/sta/parsed/{stage_delays,launch,arbiter_inputs}.tsv (Vivado 2025.2, routed
checkpoint of the image) are summed along the two rails for every challenge of the batch, the arbiter is modelled
as "output 1 iff rail 0 (D) arrives before rail 1 (C)", and the prediction is compared with the measured majority
votes.  This is done for the declared conventions and for the three alternatives that a mistake of the convention
fields could produce (bit 1 = straight, reversed bit order, both).  A convention is right only if its prediction is
far above the 50 % of unrelated responses; a wrong tap stage / orientation shows up in the FF predictions.
"""
import argparse
import csv
import gzip
import json
import os

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', required=True)
    a = ap.parse_args()
    sta = os.path.join(a.batch, 'extras', 'sta', 'parsed')
    cap = os.path.join(a.batch, 'extras', 'capture')
    n, R = 10000, 11
    A = np.fromfile(os.path.join(cap, 'apuf_resp_u8.bin'), dtype=np.uint8).reshape(n, R, 4)
    F = np.fromfile(os.path.join(cap, 'ff_resp_u8.bin'), dtype=np.uint8).reshape(n, R, 4)
    Tt = np.fromfile(os.path.join(cap, 'ff_tap_u8.bin'), dtype=np.uint8).reshape(n, R, 4)
    ma, mf, mt = A.sum(1) > R // 2, F.sum(1) > R // 2, Tt.sum(1) > R // 2
    with gzip.open('/home/fei-zl-share/fei_space/puf_exp/puf-crp-collection/challenges/E1_k64_n10000.csv.gz', 'rt') as fh:
        r = csv.reader(fh)
        next(r)
        hx = [row[1] for row in r]
    vals = np.array([int(h, 16) for h in hx], dtype=np.uint64)
    bits = ((vals[:, None] >> np.arange(64, dtype=np.uint64)) & 1).astype(np.int8)

    tab = {}
    for r in csv.DictReader(open(os.path.join(sta, 'stage_delays.tsv')), delimiter='\t'):
        tab.setdefault((r['core'], r['corner']), {})[int(r['stage'])] = {k: float(v) for k, v in r.items() if k.endswith('_ns')}
    launch = {(r['core'], r['corner']): r for r in csv.DictReader(open(os.path.join(sta, 'launch.tsv')), delimiter='\t')}
    arb = {}
    for r in csv.DictReader(open(os.path.join(sta, 'arbiter_inputs.tsv')), delimiter='\t'):
        if 'worst' not in r['path']:
            arb.setdefault((r['core'], r['corner'], r['arbiter']), {}).setdefault(r['input'], set()).add(float(r['net_delay_ns']))

    def chain(core, corner, sel, upto=64):
        """Rail arrivals at the boundaries 0..upto; sel (n,64) = effective select of every stage (1 = cross)."""
        t, L = tab[(core, corner)], launch[(core, corner)]
        A0, A1 = [np.full(n, float(L['top_p0_arrival_ns']))], [np.full(n, float(L['bot_p0_arrival_ns']))]
        for s in range(upto):
            d, c = t[s], sel[:, s].astype(bool)
            A0.append(np.where(c, A1[s] + d['net_bot_to_topI1_ns'] + d['top_I1_arc_ns'], A0[s] + d['net_top_to_topI0_ns'] + d['top_I0_arc_ns']))
            A1.append(np.where(c, A0[s] + d['net_top_to_botI1_ns'] + d['bot_I1_arc_ns'], A1[s] + d['net_bot_to_botI0_ns'] + d['bot_I0_arc_ns']))
        return A0, A1

    def predict(core, corner, cb, ff):
        if not ff:
            A0, A1 = chain(core, corner, cb)
            dD, dC = min(arb[(core, corner, 'q_reg')]['D']), min(arb[(core, corner, 'q_reg')]['C'])
            margin = (A1[64] + dC) - (A0[64] + dD)
            return {'final': margin > 0, 'margin': margin}
        A0, A1 = chain(core, corner, cb, 32)
        dD, dC = min(arb[(core, corner, 'feed_q_reg')]['D']), min(arb[(core, corner, 'feed_q_reg')]['C'])
        tmargin = (A1[16] + dC) - (A0[16] + dD)
        tap = tmargin > 0                              # tap_one_means = cross
        sel = cb.copy()
        sel[:, 32] = tap.astype(np.int8)               # ff_mode = replace
        B0, B1 = chain(core, corner, sel)
        dD, dC = min(arb[(core, corner, 'final_q_reg')]['D']), min(arb[(core, corner, 'final_q_reg')]['C'])
        margin = (B1[64] + dC) - (B0[64] + dD)
        return {'final': margin > 0, 'margin': margin, 'tap': tap, 'tap_margin': tmargin}

    hyps = [('identity, bit 1 = cross (declared)', bits), ('identity, bit 1 = straight', 1 - bits),
            ('reversed bit order, bit 1 = cross', bits[:, ::-1]), ('reversed bit order, bit 1 = straight', 1 - bits[:, ::-1])]
    out = {'model': 'STA delays of the routed checkpoint (extras/sta/parsed), arbiter: 1 iff rail 0 reaches D before rail 1 reaches C; '
                    'feed-forward: tap after stage 15, tap output 1 = cross at stage 32 (replace)', 'n_challenges': n, 'repeats': R,
          'accuracy_of_predicted_majority_vs_measured_majority': {}, 'declared_convention_details': {}}
    for name, cb in hyps:
        for corner in ('max', 'min'):
            pa = [predict('apuf_lane%d' % l, corner, cb, False) for l in range(4)]
            pf = [predict('ff_lane%d' % l, corner, cb, True) for l in range(4)]
            out['accuracy_of_predicted_majority_vs_measured_majority']['%s [%s corner]' % (name, 'slow' if corner == 'max' else 'fast')] = {
                'orig_apuf_k64': [round(float((p['final'] == ma[:, l]).mean()), 4) for l, p in enumerate(pa)],
                'orig_ff_15_32_final': [round(float((p['final'] == mf[:, l]).mean()), 4) for l, p in enumerate(pf)],
                'orig_ff_15_32_tap': [round(float((p['tap'] == mt[:, l]).mean()), 4) for l, p in enumerate(pf)]}
    for corner in ('max', 'min'):
        det = {}
        for l in range(4):
            p = predict('apuf_lane%d' % l, corner, bits, False)
            m, pr, meas = p['margin'], p['final'], ma[:, l]
            order = np.argsort(np.abs(m))
            q = predict('ff_lane%d' % l, corner, bits, True)
            mq = np.argsort(np.abs(q['margin']))
            det['apuf_lane%d' % l] = {'margin_C_minus_D_ns_mean': round(float(m.mean()), 3), 'margin_sd_ns': round(float(m.std()), 3),
                                      'accuracy_all': round(float((pr == meas).mean()), 4),
                                      'accuracy_quartile_largest_abs_margin': round(float((pr[order[-n // 4:]] == meas[order[-n // 4:]]).mean()), 4),
                                      'predicted_ones': round(float(pr.mean()), 4), 'measured_ones': round(float(meas.mean()), 4)}
            det['ff_lane%d' % l] = {'final_margin_ns_mean': round(float(q['margin'].mean()), 3), 'final_margin_sd_ns': round(float(q['margin'].std()), 3),
                                    'final_accuracy_all': round(float((q['final'] == mf[:, l]).mean()), 4),
                                    'final_accuracy_quartile_largest_abs_margin': round(float((q['final'][mq[-n // 4:]] == mf[mq[-n // 4:], l]).mean()), 4),
                                    'tap_margin_ns_mean': round(float(q['tap_margin'].mean()), 3), 'tap_margin_sd_ns': round(float(q['tap_margin'].std()), 3),
                                    'tap_accuracy_all': round(float((q['tap'] == mt[:, l]).mean()), 4),
                                    'tap_accuracy_quartile_largest_abs_margin': round(float((q['tap'][np.argsort(np.abs(q['tap_margin']))[-n // 4:]] == mt[np.argsort(np.abs(q['tap_margin']))[-n // 4:], l]).mean()), 4)}
        out['declared_convention_details']['slow corner' if corner == 'max' else 'fast corner'] = det
    with open(os.path.join(a.batch, 'extras', 'sta', 'sta_model_vs_measurement.json'), 'w') as f:
        json.dump(out, f, indent=1)
    for k, v in out['accuracy_of_predicted_majority_vs_measured_majority'].items():
        print('%-55s APUF %s FF %s tap %s' % (k, v['orig_apuf_k64'], v['orig_ff_15_32_final'], v['orig_ff_15_32_tap']))


if __name__ == '__main__':
    main()
