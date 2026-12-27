#!/usr/bin/env python3
"""Cross-check the direct-register capture against the frozen TCP server path (host side, needs numpy).

  python3 crosscheck_tcp.py --capture DIR --out crosscheck_tcp.json [--n 2000] [--host 192.168.1.2] [--port 3040]

The frozen server (puf_server_apuf_ff_20260917.py, families apuf_lanes / ff_lanes) is asked through its
PUF-COLP v1 protocol for the first N challenges of the challenge file; its lane bits are compared with the
per-round bits of the capture (same register sequence, measured minutes earlier) and with their majority vote.
The agreement is expected to be close to the reliability of the devices (noise ~0.2 %), and far from the
~50 % that unrelated responses would give.
"""
import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np

sys.path.insert(0, '/home/fei-zl-share/fei_space/puf_exp')
from pc.puf_collector.device import TcpPufDevice  # noqa: E402

CHALLENGE_FILE = '/home/fei-zl-share/fei_space/puf_exp/puf-crp-collection/challenges/E1_k64_n10000.csv.gz'
FAMILY = {'apuf': 'apuf_lanes', 'ff': 'ff_lanes'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--capture', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--n', type=int, default=2000)
    ap.add_argument('--host', default='192.168.1.2')
    ap.add_argument('--port', type=int, default=3040)
    a = ap.parse_args()
    with gzip.open(CHALLENGE_FILE, 'rt', newline='') as f:
        r = csv.reader(f)
        next(r)
        hexes = [row[1].lower() for row in r][:a.n]
    vals = np.array([int(h, 16) for h in hexes], dtype=np.uint64)
    bits = ((vals[:, None] >> np.arange(64, dtype=np.uint64)) & 1).astype(np.int8)
    cap = json.load(open(os.path.join(a.capture, 'capture.json')))
    n, R = cap['n_challenges'], cap['repeats']
    raw = {k: np.fromfile(os.path.join(a.capture, k), dtype=np.uint8).reshape(n, R, 4) for k in ('apuf_resp_u8.bin', 'ff_resp_u8.bin')}
    out = {'utc': datetime.now(timezone.utc).isoformat(), 'host': a.host, 'port': a.port, 'n_challenges': len(hexes),
           'challenge_file_sha256': hashlib.sha256(open(CHALLENGE_FILE, 'rb').read()).hexdigest(), 'repeats_of_capture': R}
    dev = TcpPufDevice(a.host, a.port)
    try:
        hello = dev.hello()
        out['hello'] = hello
        for key, fam in FAMILY.items():
            dev.configure(fam, 0, 20260917)
            xor, lanes = dev.collect_chunk(fam, bits)
            check = np.array_equal(xor, np.bitwise_xor.reduce(lanes, axis=1))
            cap_bits = raw[key + '_resp_u8.bin'][:len(hexes)]
            ones = cap_bits.sum(axis=1, dtype=np.int64)
            maj = 2 * ones > R
            agree_maj = (lanes == maj).mean(axis=0)
            agree_round = (lanes[:, None, :] == cap_bits).mean(axis=(0, 1))
            out[fam] = {'lanes_shape': list(lanes.shape), 'xor_consistent': bool(check),
                        'ones_per_lane': lanes.sum(axis=0).tolist(),
                        'agreement_with_capture_majority_per_lane': agree_maj.round(4).tolist(),
                        'agreement_with_each_capture_round_per_lane': agree_round.round(4).tolist(),
                        'challenges_where_tcp_differs_from_majority_per_lane': (lanes != maj).sum(axis=0).tolist()}
    finally:
        dev.close()
    with open(a.out, 'w') as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
