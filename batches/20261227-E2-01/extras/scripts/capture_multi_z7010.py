#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Measure the Z7010 E1/E2 image built the way of the 2026-09-17 image (puf_orig_multi: N64 placements of a
configurable 64-stage chain, N16 placements of apuf_core with 16 stages).

Runs as root on the board (Python 3.6, numpy):

  sudo python3 capture_multi_z7010.py --bit X.bit --expect-sha256 H --plan PLAN.json --out DIR --warmup-s 600 \
      [--no-program] [--limit N] [--host-utc T]

PLAN.json = {"jobs": [{"name": ..., "bank": 0|1, "mode": 0|1|2|4, "challenge_file": "x.csv.gz", "repeats": 11,
                       "read_taps": true|false}, ...]}
  bank 0 = the N64 placements (k = 64), mode = value of the MODE register (0 plain APUF, 1 tap after stage 24
  drives stage 40, 2 tap after stage 8 drives stage 12, 4 tap after stage 4 drives stage 8);
  bank 1 = the N16 placements of apuf_core(16); the challenge is challenge[15:0].

In modes 1, 2, 4 the image runs two launches per measurement: the first latches the tap arbiter, which is stored and drives
the select of stage b; the second launch is the race whose final arbiter is the response.

Per challenge and repeat: CHAL_LO/CHAL_HI <- C, CTRL <- 1 (bank 0) or 2 (bank 1), poll the sequence counter of
the bank until it has advanced by one (the measurement is complete), read the response word(s) and, if read_taps,
the tap word of the active loop.  Everything is recorded (raw words, per job), the derived bits are made on the
host.  Register access uses a ctypes view of /dev/mem (about 1 us per access).
"""
import argparse
import ctypes
import datetime
import glob
import gzip
import hashlib
import json
import mmap
import os
import platform
import struct
import subprocess
import sys
import time

sys.path.insert(0, '/home/xilinx/puf')
import puf_server_apuf_ff_20260917 as fw  # noqa: E402  load_bitstream(), constants of the frozen server

import numpy as np  # noqa: E402

EXPECTED_SERVER_SHA256 = 'a057df2c6136e72ed9ae10be55dbcbc2ab12f8a16f15d656e7bc1e17c488c1c5'
XADC = '/sys/bus/iio/devices/iio:device0/'
FPGA_STATE = '/sys/class/fpga_manager/fpga0/state'
BOOT_ID = '/proc/sys/kernel/random/boot_id'
BASE = 0x40000000
# word offsets (bytes)
R_ID, R_CHAL_LO, R_CHAL_HI, R_CTRL, R_MODE, R_CFG = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14
R_RESP64, R_TAP1, R_TAP2, R_TAP3, R_RESP16 = 0x18, 0x20, 0x28, 0x30, 0x38
R_SEQ0, R_SEQ1 = 0x40, 0x44
TAP_WORD = {1: R_TAP1, 2: R_TAP2, 4: R_TAP3}


def utc():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def check(cond, reason):
    if not cond:
        raise RuntimeError(reason)


def xadc():
    def sensor(prefix):
        raw = float(open(XADC + prefix + '_raw').read())
        scale = float(open(XADC + prefix + '_scale').read())
        off = float(open(XADC + prefix + '_offset').read()) if os.path.exists(XADC + prefix + '_offset') else 0.0
        return (raw + off) * scale
    return {'die_temp_c': round(sensor('in_temp0') / 1000.0, 3), 'vccint_v': round(sensor('in_voltage0_vccint') / 1000.0, 4),
            'vccbram_v': round(sensor('in_voltage2_vccbram') / 1000.0, 4), 'vccpint_v': round(sensor('in_voltage3_vccpint') / 1000.0, 4)}


def uptime():
    return float(open('/proc/uptime').read().split()[0])


def fpga_state():
    return open(FPGA_STATE).read().strip()


def kernel_log_fpga():
    out = subprocess.run(['dmesg'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode('utf-8', 'replace')
    return [l for l in out.splitlines() if 'fpga_manager' in l]


def firmware_table():
    rows = []
    for path in sorted(glob.glob('/lib/firmware/*.bin')):
        st = os.stat(path)
        if st.st_size >= 2 ** 20:
            rows.append({'name': os.path.basename(path), 'size': st.st_size, 'sha256': sha256(path)})
    return rows


class Regs(object):
    """32-bit register access to the PL through /dev/mem with a ctypes view of an mmap."""
    def __init__(self, base):
        fd = os.open('/dev/mem', os.O_RDWR | os.O_SYNC)
        self.mm = mmap.mmap(fd, 4096, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=base)
        os.close(fd)
        self.p = (ctypes.c_uint32 * 1024).from_buffer(self.mm)

    def rd(self, off):
        return self.p[off >> 2]

    def wr(self, off, val):
        self.p[off >> 2] = val & 0xFFFFFFFF


def load_challenges(path, limit):
    words = []
    with gzip.open(path, 'rt', newline='') as f:
        header = f.readline().rstrip('\n')
        check(header == 'challenge_index,challenge_hex', 'unexpected challenge header %r' % header)
        for line in f:
            idx, hexs = line.rstrip('\n').split(',')
            check(int(idx) == len(words), 'challenge_index %s out of order' % idx)
            words.append(int(hexs, 16))
    if limit:
        words = words[:limit]
    return words


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bit', required=True)
    ap.add_argument('--expect-sha256', required=True)
    ap.add_argument('--plan', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--warmup-s', type=float, default=600.0)
    ap.add_argument('--no-program', action='store_true')
    ap.add_argument('--limit', type=int, default=0, help='dry run: only the first N challenges of every job')
    ap.add_argument('--host-utc', default='')
    a = ap.parse_args()
    check(os.path.isdir(a.out) and not os.listdir(a.out), '--out must exist and be empty')
    plan = json.load(open(a.plan))['jobs']
    out = {'purpose': 'CRP capture of the Z7010 E1/E2 image puf_orig_multi (configurable 64-stage chain x N64, apuf_core(16) x N16)',
           'script_sha256': sha256(os.path.abspath(__file__)), 'board_python': platform.python_version(), 'numpy': np.__version__,
           'host_utc_at_start': a.host_utc, 'started_utc_unaligned': utc(), 'boot_id': open(BOOT_ID).read().strip(), 'uptime_s_at_start': uptime(),
           'bit_path': a.bit, 'bit_sha256': sha256(a.bit), 'server_module_sha256': sha256('/home/xilinx/puf/' + os.path.basename(fw.__file__)),
           'warmup_s': a.warmup_s, 'programmed': not a.no_program, 'limit': a.limit, 'plan': plan, 'jobs': {}}
    check(out['bit_sha256'] == a.expect_sha256, 'bitstream SHA-256 mismatch')
    check(out['server_module_sha256'] == EXPECTED_SERVER_SHA256, 'server module SHA-256 mismatch')
    check(fpga_state() == 'operating', 'FPGA manager is not operating')
    out['before_programming'] = {'utc_unaligned': utc(), 'uptime_s': uptime(), 'fpga_state': fpga_state(), 'xadc': xadc(),
                                 'kernel_log_fpga': kernel_log_fpga(), 'firmware_files': firmware_table()}
    if not a.no_program:
        t0 = time.time()
        fw.load_bitstream(a.bit, 'puf_multi')      # .bin through the Linux FPGA manager, as the server does at start-up
        out['programming'] = {'utc_unaligned': utc(), 'uptime_s': uptime(), 'duration_s': round(time.time() - t0, 3), 'tag': 'puf_multi',
                              'fpga_state_after': fpga_state(), 'bin_sha256': sha256('/lib/firmware/puf_multi.bin')}
        check(fpga_state() == 'operating', 'FPGA manager is not operating after programming')
        time.sleep(1.0)
    r = Regs(BASE)
    idw = r.rd(R_ID)
    out['id_register'] = '0x%08X' % idw
    check((idw >> 24) == 0x02 and (idw & 0xFF) == 0x03, 'ID register 0x%08X is not the puf_orig_multi signature' % idw)
    n64, n16 = (idw >> 16) & 0xFF, (idw >> 8) & 0xFF
    out['n64'], out['n16'] = n64, n16
    out['cfg_register'] = '0x%08X' % r.rd(R_CFG)
    check(r.rd(R_CFG) == 0x00080804, 'CFG register is not the reset value')
    out['seq_at_start'] = [r.rd(R_SEQ0), r.rd(R_SEQ1)]

    # challenge read-back and mode register checks
    for w in (0x0000000000000000, 0xFFFFFFFFFFFFFFFF, 0x123456789ABCDEF0, 0x0000000000000001):
        r.wr(R_CHAL_LO, w & 0xFFFFFFFF)
        r.wr(R_CHAL_HI, w >> 32)
        check(r.rd(R_CHAL_LO) == (w & 0xFFFFFFFF) and r.rd(R_CHAL_HI) == (w >> 32), 'challenge read-back failed')
    r.wr(R_MODE, 3)
    check(r.rd(R_MODE) == 0, 'MODE accepted a non-one-hot value')
    r.wr(R_MODE, 4)
    check(r.rd(R_MODE) == 4, 'MODE did not accept 4')
    r.wr(R_MODE, 0)
    out['register_checks'] = 'challenge read-back on 4 patterns, MODE one-hot filter: ok'

    # ---- warm-up ------------------------------------------------------------------------------------------
    out['warmup'] = {'seconds': a.warmup_s, 'started_utc_unaligned': utc(), 'xadc_start': xadc()}
    t_end = time.time() + a.warmup_s
    while time.time() < t_end:
        time.sleep(min(60.0, max(0.0, t_end - time.time())))
        print('[warmup] %s uptime %.0f %s' % (utc(), uptime(), json.dumps(xadc())), flush=True)
    out['warmup'].update({'finished_utc_unaligned': utc(), 'xadc_end': xadc()})
    check(open(BOOT_ID).read().strip() == out['boot_id'], 'boot id changed')
    check(r.rd(R_ID) == idw and r.rd(R_CFG) == 0x00080804, 'registers changed during warm-up')

    # ---- jobs ---------------------------------------------------------------------------------------------
    for job in plan:
        name, bank, mode, reps = job['name'], job['bank'], job['mode'], job['repeats']
        check(reps >= 1 and reps % 2 == 1, 'repeats must be odd')
        check(bank in (0, 1) and mode in (0, 1, 2, 4), 'bad job %s' % name)
        check(bank == 0 or mode == 0, 'bank 1 has no loops')
        words = load_challenges(job['challenge_file'], a.limit)
        n = len(words)
        chal = np.array(words, dtype=np.uint64)
        r.wr(R_MODE, mode)
        check(r.rd(R_MODE) == mode, 'MODE read-back')
        ctrl = 1 if bank == 0 else 2
        r_seq, r_resp = (R_SEQ0, R_RESP64) if bank == 0 else (R_SEQ1, R_RESP16)
        resp = np.zeros((n, reps), dtype=np.uint32)
        resp_hi = np.zeros((n, reps), dtype=np.uint32) if bank == 1 else None
        taps = np.zeros((n, reps), dtype=np.uint32) if (bank == 0 and job.get('read_taps') and mode != 0) else None
        r_tap = TAP_WORD[mode] if taps is not None else None
        rd, wr = r.rd, r.wr
        seq_expect = rd(r_seq)
        seq0 = seq_expect
        polls = 0
        npos = n64 if bank == 0 else n16
        x0 = xadc()
        t_started = utc()
        t0 = time.time()
        checkpoints = []
        for rep in range(reps):
            tr = time.time()
            for i in range(n):
                c = int(chal[i])
                lo, hi = c & 0xFFFFFFFF, c >> 32
                wr(R_CHAL_LO, lo)
                wr(R_CHAL_HI, hi)
                if (i & 63) == 0:
                    check(rd(R_CHAL_LO) == lo and rd(R_CHAL_HI) == hi, 'challenge read-back mismatch (job %s, challenge %d)' % (name, i))
                seq_expect += 1
                wr(R_CTRL, ctrl)
                k = 0
                while rd(r_seq) != seq_expect:            # the counter advances when the measurement is complete
                    k += 1
                    polls += 1
                    if k > 5000000:
                        raise RuntimeError('measurement timeout in job %s (challenge %d, round %d)' % (name, i, rep))
                w = rd(r_resp)
                if resp_hi is not None:
                    resp_hi[i, rep] = rd(r_resp + 4)
                resp[i, rep] = w
                if r_tap is not None:
                    taps[i, rep] = rd(r_tap)
            checkpoints.append({'round': rep, 'utc_unaligned': utc(), 'duration_s': round(time.time() - tr, 4), 'xadc': xadc()})
            print('[capture] %s round %d/%d %d challenges in %.2f s (%.1f us each)' % (name, rep + 1, reps, n, time.time() - tr, 1e6 * (time.time() - tr) / n), flush=True)
        dt = time.time() - t0
        files = {}
        np.save(os.path.join(a.out, name + '_resp_u32.npy'), resp, allow_pickle=False)
        files[name + '_resp_u32.npy'] = os.path.getsize(os.path.join(a.out, name + '_resp_u32.npy'))
        if resp_hi is not None:
            np.save(os.path.join(a.out, name + '_resp_hi_u32.npy'), resp_hi, allow_pickle=False)
            files[name + '_resp_hi_u32.npy'] = os.path.getsize(os.path.join(a.out, name + '_resp_hi_u32.npy'))
        if taps is not None:
            np.save(os.path.join(a.out, name + '_tap_u32.npy'), taps, allow_pickle=False)
            files[name + '_tap_u32.npy'] = os.path.getsize(os.path.join(a.out, name + '_tap_u32.npy'))
        bits = np.zeros((n, reps, npos), dtype=np.uint8)
        for b in range(npos):
            w = resp if b < 32 else resp_hi
            bits[:, :, b] = ((w >> (b % 32)) & 1).astype(np.uint8)
        # bits of positions that do not exist must read 0
        for w, used in ((resp, min(npos, 32)), (resp_hi, max(0, npos - 32))):
            if w is not None and used < 32:
                check(int(np.max(w >> used)) == 0, 'unused response bits set in job %s' % name)
        if taps is not None and n64 < 32:
            check(int(np.max(taps >> n64)) == 0, 'unused tap bits set in job %s' % name)
        ones = bits.sum(axis=(0, 1), dtype=np.int64).tolist()
        out['jobs'][name] = {'bank': bank, 'mode': mode, 'repeats': reps, 'n_challenges': n, 'challenge_file': job['challenge_file'],
                             'challenge_file_sha256': sha256(job['challenge_file']), 'started_utc_unaligned': t_started,
                             'finished_utc_unaligned': utc(), 'duration_s': round(dt, 3), 'us_per_measurement': round(1e6 * dt / (n * reps), 2),
                             'seq_before': seq0, 'seq_after': rd(r_seq), 'polls': polls, 'xadc_start': x0, 'xadc_end': xadc(),
                             'ones_per_position': ones, 'unused_bits_zero': True, 'positions': npos, 'files': files, 'rounds': checkpoints}
        check(out['jobs'][name]['seq_after'] == seq_expect, 'sequence counter mismatch')
        print('[job done] %s ones per position %s' % (name, ones), flush=True)
    out['after_capture'] = {'utc_unaligned': utc(), 'uptime_s': uptime(), 'fpga_state': fpga_state(), 'xadc': xadc(), 'id': '0x%08X' % r.rd(R_ID),
                            'cfg': '0x%08X' % r.rd(R_CFG), 'seq': [r.rd(R_SEQ0), r.rd(R_SEQ1)], 'kernel_log_fpga': kernel_log_fpga()[-3:]}
    check(r.rd(R_CFG) == 0x00080804 and fpga_state() == 'operating', 'board state changed')
    out['files'] = {fn: {'sha256': sha256(os.path.join(a.out, fn)), 'bytes': os.path.getsize(os.path.join(a.out, fn))} for fn in sorted(os.listdir(a.out))}
    out['finished_utc_unaligned'] = utc()
    out['status'] = 'complete'
    with open(os.path.join(a.out, 'capture.json'), 'w') as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write('\n')
    print('[done] %s' % json.dumps({k: v['ones_per_position'][:8] for k, v in out['jobs'].items()}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('[error] %s: %s' % (type(exc).__name__, exc), file=sys.stderr, flush=True)
        raise
