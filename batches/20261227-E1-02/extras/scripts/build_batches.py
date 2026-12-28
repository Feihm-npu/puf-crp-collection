#!/usr/bin/env python3
"""Build batches/<date>-E1-NN and batches/<date>-E2-NN from one capture of capture_multi_z7010.py (host side, numpy).

  python3 build_batches.py --capture DIR --sta PARSED --sta-raw STA_OUT --meta META.json --repo REPO --e1 ID --e2 ID

Checks the capture record (file hashes, sequence counters, challenge file hashes), writes one csv.gz per design and placement,
metadata.json, extras/summary.json and the raw response words.  META.json holds the text fields and hashes.
"""
import argparse, collections, csv, glob, gzip, hashlib, json, os, re
from concurrent.futures import ProcessPoolExecutor
import numpy as np

sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
LOOPS = {'ff_24_40': (24, 40, 1), 'ff_8_12': (8, 12, 2), 'ff_4_8': (4, 8, 4)}


def check(c, m):
    if not c: raise SystemExit('BUILD ABORTED: ' + m)


def gz(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=9) as f: f.write(data)


def write(job):
    path, hexes, ones, R, tap = job
    h = 'challenge_index,challenge_hex,ones,repeats' + (',tap_ones' if tap is not None else '') + '\n'
    gz(path, (h + ''.join('%d,%s,%d,%d%s\n' % (i, x, ones[i], R, '' if tap is None else ',%d' % tap[i]) for i, x in enumerate(hexes))).encode())


def bits(w, n): return ((w[..., None] >> np.arange(n, dtype=np.uint32)) & 1).astype(np.uint8)


def stats(b):
    R, D = b.shape[1], b.shape[2]; o = b.sum(1, dtype=np.int64); m = 2 * o > R
    f = m.astype(np.float32) * 2 - 1; hd = ((1 - f.T @ f / len(m)) / 2)[np.triu_indices(D, 1)]
    r4 = lambda v: np.round(v, 4).tolist()
    return {'ones_fraction_per_placement': r4(m.mean(0)), 'reliability_per_placement': r4(np.maximum(o, R - o).mean(0) / R),
            'fully_stable_per_placement': r4(((o == 0) | (o == R)).mean(0)), 'pairwise_hamming': {'mean': round(float(hd.mean()), 4), 'min': round(float(hd.min()), 4), 'max': round(float(hd.max()), 4), 'pairs': len(hd)},
            'fraction_of_challenges_with_equal_response_on_all_placements': round(float((m.all(1) | ~m.any(1)).mean()), 4),
            'agreement_with_majority_per_round': r4([(b[:, r] == m).mean() for r in range(R)])}, m


def main():
    ap = argparse.ArgumentParser()
    for x in ('capture', 'sta', 'sta-raw', 'meta', 'repo', 'e1', 'e2'): ap.add_argument('--' + x, required=True)
    a = ap.parse_args(); cap = json.load(open(a.capture + '/capture.json')); T = json.load(open(a.meta))
    check(cap['status'] == 'complete' and cap['limit'] == 0 and cap['warmup_s'] >= 600, 'capture incomplete, limited or not warmed up')
    check(cap['bit_sha256'] == T['bit_sha256'] and cap['id_register'] == '0x02204003', 'image')
    for n, i in cap['files'].items(): check(sha(a.capture + '/' + n) == i['sha256'], 'raw file ' + n)
    official = {l.split()[1]: l.split()[0] for l in open(a.repo + '/challenges/SHA256SUMS')}
    sta = json.load(open(a.sta + '/sta_model_vs_measurement.json'))
    sites = collections.defaultdict(lambda: collections.defaultdict(str))
    for f in glob.glob(a.sta_raw + '/cells_*.tsv'):
        for r in csv.DictReader(open(f), delimiter='\t'): sites[r['core']][r['cell']] = r['site'] + '/' + r['bel'].split('.')[-1]
    def place(core, k):
        s = sites[core]; xy = [tuple(map(int, re.findall(r'\d+', v.split('/')[0]))) for v in s.values()]; g = '' if k == 16 else 'g_switch.'
        arb = 'q_reg' if k == 16 else 'final_q_reg'
        return '%s: %d slices in SLICE_X%d..X%d / Y%d..Y%d, stage 0 top %s, stage %d top %s, final arbiter %s' % (core, len(set(xy)), min(x for x, _ in xy), max(x for x, _ in xy),
               min(y for _, y in xy), max(y for _, y in xy), s['g_stage[0].%su_top_mux' % g], k - 1, s['g_stage[%d].%su_top_mux' % (k - 1, g)], s[arb])
    jobs = []
    for exp, bid in (('E1', a.e1), ('E2', a.e2)):
        B = a.repo + '/batches/' + bid; check(not os.path.exists(B + '/metadata.json') and not os.path.exists(B + '/data'), B + ' exists')
        npos = 32 if exp == 'E1' else 64; ids = ['Z7010-P%02d' % p for p in range(npos)]; summ, maj, designs, missing = {}, {}, [], []
        for d in (['ff_24_40', 'ff_8_12', 'ff_4_8', 'apuf_k64'] if exp == 'E1' else ['apuf_k64', 'apuf_k16']):
            j = cap['jobs'][exp + '_' + d]; R, n, P = j['repeats'], j['n_challenges'], j['positions']; k = 16 if d == 'apuf_k16' else 64
            cf = j['challenge_file']; check(official[cf] == j['challenge_file_sha256'] and R == 11, 'challenge file ' + d)
            check((j['seq_after'] - j['seq_before']) % 2 ** 32 == n * R and j['mode'] == (LOOPS[d][2] if d in LOOPS else 0), 'counter / mode ' + d)
            hexes = [l.split(',')[1].lower() for l in gzip.open(a.repo + '/challenges/' + cf, 'rt').read().split()[1:]]; check(len(hexes) == n, 'rows ' + d)
            pre = a.capture + '/' + exp + '_' + d
            b = bits(np.load(pre + '_resp_u32.npy'), 32)
            if P > 32: b = np.concatenate([b, bits(np.load(pre + '_resp_hi_u32.npy'), P - 32)], 2)
            check(b.shape == (n, R, P), 'shape ' + d); summ[d], maj[d] = stats(b); ones = b.sum(1, dtype=int); tap = None
            c = dict(design_id=d, type='ff' if d in LOOPS else 'apuf', k=k, challenge_file='challenges/' + cf, challenge_file_sha256=j['challenge_file_sha256'], bit_to_stage='identity', bit_one_means='cross')
            if d in LOOPS:
                t = bits(np.load(pre + '_tap_u32.npy'), 32); tap = t.sum(1, dtype=int); summ[d]['tap'], _ = stats(t); st = sta['tap_settling'][d]
                slack = min(min(st[x]['slack_ns']) for x in st)
                c.update(tap_after_stage=LOOPS[d][0], ff_stage=LOOPS[d][1], ff_mode='replace', tap_one_means='cross', arbiters_same_orientation=True, tap_output_observed=True, tap_settling_checked=True, tap_settling_slack_ns=round(slack, 2))
            s = summ[d]; mc = sta['model_check'][d]['slow']
            c.update(conventions_confirmed_against_rtl=True, notes=T['design_notes'][d if k == 64 else 'apuf_k16'] + ' Measured: ones fraction %.3f..%.3f, reliability >= %.4f, mean pairwise Hamming distance %.3f (%.3f..%.3f). STA delay model with these conventions predicts %.1f %% of the majority responses.' % (
                min(s['ones_fraction_per_placement']), max(s['ones_fraction_per_placement']), min(s['reliability_per_placement']), s['pairwise_hamming']['mean'], s['pairwise_hamming']['min'], s['pairwise_hamming']['max'], 100 * np.mean(mc['final'])))
            designs.append(c)
            for p in range(P): jobs.append(('%s/data/%s/%s.csv.gz' % (B, d, ids[p]), hexes, ones[:, p].tolist(), R, None if tap is None else tap[:, p].tolist()))
            missing += [dict(design_id=d, device_id=i, reason='the image holds %d placements of this design (%s..%s)' % (P, ids[0], ids[P - 1])) for i in ids[P:]]
            for f in glob.glob(pre + '_*.npy'): gz('%s/extras/capture/%s.gz' % (B, os.path.basename(f)), open(f, 'rb').read())
        if exp == 'E1': summ['same_placement_difference_from_apuf_k64'] = {d: round(float((maj[d] != maj['apuf_k64']).mean()), 4) for d in LOOPS}
        used = [j for n, j in cap['jobs'].items() if n.startswith(exp)]; x = [r['xadc'] for j in used for r in j['rounds']]
        tc, vc = [q['die_temp_c'] for q in x], [q['vccint_v'] for q in x]
        devs = [dict(device_id=i, board_id='Z7010', placement=(place('pos64_%02d' % p, 64) if p < 32 else '') + (('; ' if p < 32 else '') + place('pos16_%02d' % p, 16) if exp == 'E2' else ''),
                     notes=T['device_note_' + exp]) for p, i in enumerate(ids)]
        meta = dict(schema_version=1, batch_id=bid, experiment=exp, synthetic=False, supersedes=None, date_measured=bid[:4] + '-' + bid[4:6] + '-' + bid[6:8], repeats=11, hardware=T['hardware'],
                    conditions=dict(temperature_c=round(float(np.mean(tc)), 2), supply_voltage_v=round(float(np.mean(vc)), 4), warmup_minutes=10,
                    notes=T['conditions_note'] + ' XADC die temperature %.2f..%.2f C (temperature_c = mean; ambient not measured), VCCINT %.4f..%.4f V (supply_voltage_v = mean).' % (min(tc), max(tc), min(vc), max(vc))),
                    designs=designs, devices=devs, missing=missing)
        json.dump(meta, open(B + '/metadata.json', 'w'), indent=1, ensure_ascii=False); json.dump(summ, open(B + '/extras/summary.json', 'w'), indent=1)
        for d in designs: s = summ[d['design_id']]; print(bid, d['design_id'], s['pairwise_hamming'], 'ones', min(s['ones_fraction_per_placement']), max(s['ones_fraction_per_placement']), 'rel', min(s['reliability_per_placement']), 'stable', min(s['fully_stable_per_placement']), 'slack', d.get('tap_settling_slack_ns'))
        print(summ.get('same_placement_difference_from_apuf_k64', ''))
    with ProcessPoolExecutor(8) as ex: list(ex.map(write, jobs, chunksize=2))
    print(len(jobs), 'data files')


main()
