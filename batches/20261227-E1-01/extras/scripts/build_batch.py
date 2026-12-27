#!/usr/bin/env python3
"""Build batches/<batch_id>/ from the raw capture of capture_orig_z7010.py (host side, needs numpy).

  python3 build_batch.py --capture DIR --batch batches/20261227-E1-01 --date 2026-12-27 [--sta PARSED_DIR] [--placements PLACEMENTS.json]

Checks the capture record (hashes, counts, done / read-back checks), derives the per-challenge counts and writes
data/orig_apuf_k64/lane<k>.csv.gz and data/orig_ff_15_32/lane<k>.csv.gz (challenge_index, challenge_hex, ones,
repeats[, tap_ones]) exactly as docs/data_format.md requires, and writes metadata.json from the capture record
plus the placement / STA information.  Everything else that goes into extras/ is copied by the caller.
"""
import argparse
import csv
import gzip
import hashlib
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = '/home/fei-zl-share/fei_space/puf_exp/puf-crp-collection'
CHALLENGE_FILE = 'challenges/E1_k64_n10000.csv.gz'
CHALLENGE_SHA256 = 'e0d3529e20d888dacf1d055151668cb8bf796354e55fe3c75deebe918e34eafc'
LANES = 4
DESIGNS = [('orig_apuf_k64', 'apuf'), ('orig_ff_15_32', 'ff')]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def check(cond, msg):
    if not cond:
        raise SystemExit('BUILD ABORTED: ' + msg)


def load_hexes():
    with gzip.open(os.path.join(REPO, CHALLENGE_FILE), 'rt', newline='') as f:
        r = csv.reader(f)
        check(next(r) == ['challenge_index', 'challenge_hex'], 'challenge header')
        rows = [(int(a), b) for a, b in r]
    check([a for a, _ in rows] == list(range(len(rows))), 'challenge order')
    return [b.lower() for _, b in rows]


def write_csv(path, hexes, ones, repeats, taps=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=9) as gz:
            lines = ['challenge_index,challenge_hex,ones,repeats' + (',tap_ones' if taps is not None else '')]
            for i, (h, o) in enumerate(zip(hexes, ones.tolist())):
                lines.append('%d,%s,%d,%d%s' % (i, h, o, repeats, (',%d' % taps[i]) if taps is not None else ''))
            gz.write(('\n'.join(lines) + '\n').encode('ascii'))


def stats(resp, repeats):
    """resp (n, repeats, lanes) uint8 -> per-lane uniformity / reliability / stability, pairwise uniqueness."""
    ones = resp.sum(axis=1, dtype=np.int64)
    maj = 2 * ones > repeats
    unif = maj.mean(axis=0)
    rel = np.maximum(ones, repeats - ones).mean(axis=0) / repeats
    stable = ((ones == 0) | (ones == repeats)).mean(axis=0)
    L = resp.shape[2]
    hd = [float((maj[:, a] != maj[:, b]).mean()) for a in range(L) for b in range(a + 1, L)]
    ties = int((2 * ones == repeats).sum())
    return {'uniformity_per_lane': unif.round(4).tolist(), 'reliability_per_lane': rel.round(4).tolist(),
            'fully_stable_fraction_per_lane': stable.round(4).tolist(), 'pairwise_hamming_distance': [round(x, 4) for x in hd],
            'mean_pairwise_hamming_distance': round(float(np.mean(hd)), 4), 'majority_ties': ties,
            'ones_total_per_lane': ones.sum(axis=0).tolist(), 'readings': int(resp.size)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--capture', required=True, help='directory with capture.json and the *_u8.bin / *_u16.bin files')
    ap.add_argument('--batch', required=True, help='batch directory to create (must not exist)')
    ap.add_argument('--date', required=True, help='measurement end date YYYY-MM-DD')
    ap.add_argument('--sta', default=None, help='parsed STA directory (sta_summary.json)')
    ap.add_argument('--placements', default=None, help='placements.json of the STA step')
    ap.add_argument('--extra-meta', default=None, help='JSON with notes / text fields for metadata.json')
    ap.add_argument('--allow-limit', action='store_true', help='dry run only: accept a limited / short capture')
    a = ap.parse_args()
    check(not os.path.exists(a.batch), 'batch directory exists')
    cap = json.load(open(os.path.join(a.capture, 'capture.json')))
    check(cap['status'] == 'complete', 'capture status')
    check(cap['bit_sha256'] == '224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd', 'bitstream hash')
    check(cap['server_module_sha256'] == 'a057df2c6136e72ed9ae10be55dbcbc2ab12f8a16f15d656e7bc1e17c488c1c5', 'server hash')
    check(cap['challenges_file_sha256'] == CHALLENGE_SHA256, 'challenge file hash')
    n, R = cap['n_challenges'], cap['repeats']
    check(R % 2 == 1 and (R >= 5 or a.allow_limit), 'repeats')
    check(cap['limit'] == 0 or a.allow_limit, 'limit set')
    for name, info in cap['files'].items():
        p = os.path.join(a.capture, name)
        check(sha256(p) == info['sha256'] and os.path.getsize(p) == info['bytes'], 'raw file %s' % name)
    check(len(cap['rounds']) == 2 * R and all(r['done_checks'] == n and r['challenge_readback_checks'] == n for r in cap['rounds']), 'round records')
    hexes = load_hexes()
    check(len(hexes) == n or a.allow_limit, 'challenge count %d vs %d' % (len(hexes), n))
    if a.allow_limit:
        hexes = hexes[:n]
    arr = {name: np.fromfile(os.path.join(a.capture, name), dtype=np.uint8 if name.endswith('u8.bin') else '<u2') for name in cap['files']}
    aw = arr['apuf_respword_u16.bin'].reshape(n, R)
    fw = arr['ff_respword_u16.bin'].reshape(n, R)
    apuf = arr['apuf_resp_u8.bin'].reshape(n, R, LANES)
    ff = arr['ff_resp_u8.bin'].reshape(n, R, LANES)
    tap = arr['ff_tap_u8.bin'].reshape(n, R, LANES)
    # the raw words must reproduce the derived bits
    check(np.array_equal(apuf, np.stack([(aw >> (2 + l)) & 1 for l in range(LANES)], axis=2)), 'apuf bits vs words')
    check(np.array_equal(ff, np.stack([(fw >> l) & 1 for l in range(LANES)], axis=2)), 'ff bits vs words')
    check(np.array_equal(tap, np.stack([(fw >> (6 + l)) & 1 for l in range(LANES)], axis=2)), 'tap bits vs words')
    check(np.all(((aw >> 1) & 1) == 1) and np.all(((fw >> 5) & 1) == 1), 'done flags in every word')
    check(np.all(aw < 64) and np.all(fw < 1024), 'unused bits zero')
    check(np.isin(apuf, [0, 1]).all() and np.isin(ff, [0, 1]).all() and np.isin(tap, [0, 1]).all(), 'binary')

    os.makedirs(a.batch)
    data = {'orig_apuf_k64': apuf, 'orig_ff_15_32': ff}
    for did, kind in DESIGNS:
        ones = data[did].sum(axis=1, dtype=np.int64)
        for l in range(LANES):
            write_csv(os.path.join(a.batch, 'data', did, 'lane%d.csv.gz' % l), hexes, ones[:, l], R,
                      tap[:, :, l].sum(axis=1, dtype=np.int64) if kind == 'ff' else None)
    summary = {'orig_apuf_k64': stats(apuf, R), 'orig_ff_15_32': stats(ff, R), 'ff_tap_arbiter': stats(tap, R),
               'xor_of_4_lanes': {'orig_apuf_k64': stats((np.bitwise_xor.reduce(apuf, axis=2))[:, :, None], R),
                                  'orig_ff_15_32': stats((np.bitwise_xor.reduce(ff, axis=2))[:, :, None], R)},
               'rounds': cap['rounds'], 'n_challenges': n, 'repeats': R}
    # per-round agreement with the majority (drift between rounds)
    for did, resp in data.items():
        ones = resp.sum(axis=1, dtype=np.int64)
        maj = 2 * ones > R
        summary[did]['agreement_with_majority_per_round'] = [(resp[:, r, :] == maj).mean(axis=0).round(4).tolist() for r in range(R)]
    json.dump(summary, open(os.path.join(a.batch, 'extras_summary.json'), 'w'), indent=1)
    for did in summary:
        if did in ('rounds', 'n_challenges', 'repeats'):
            continue
        s = summary[did]
        print(did, json.dumps({k: v for k, v in s.items() if k != 'rounds'}))
    print('build ok:', a.batch)


if __name__ == '__main__':
    main()
