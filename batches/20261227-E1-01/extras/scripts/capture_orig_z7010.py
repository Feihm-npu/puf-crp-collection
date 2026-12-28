#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Measure the 2026-09-17 Zybo image (four 64-stage APUF lanes, four FF(15,32) lanes) on the PYNQ board.

Runs as root on the board (Python 3.6, no extra packages):

  sudo python3 capture_orig_z7010.py --bit /home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit \
      --challenges E1_k64_n10000.csv.gz --repeats 11 --out DIR --warmup-s 600 [--no-program] [--limit N]

What it does
  1. checks the SHA-256 of the bitstream and of the frozen server module puf_server_apuf_ff_20260917.py,
     whose register constants, Mmio class and load_bitstream() are reused unchanged;
  2. records boot id, uptime, FPGA-manager state, the kernel log lines of the FPGA manager, the FPGA
     firmware files in /lib/firmware and the XADC sensors;
  3. programs the PL from the bitstream through the Linux FPGA manager (unless --no-program);
  4. checks the register map of the image: CFG register value, challenge register read-back, and the
     'done' flags of both measurement state machines;
  5. waits --warmup-s seconds;
  6. applies every challenge of the challenge file in file order, --repeats times, in --repeats
     interleaved rounds (per round: the APUF bank, then the FF bank, each over the whole file);
     every single measurement does exactly what the frozen server's measure_apuf_lanes() /
     measure_ff_lanes() do (same registers, same busy poll), and additionally checks the challenge
     read-back and the done flag;
  7. writes the raw response words and the derived bits, plus capture.json with every check and
     timing, into DIR (which must be new or empty).

Register sequence of one measurement (byte offsets, AXI4-Lite, base 0x40000000):
  APUF bank : CHAL_LO=0x00 <- C[31:0], CHAL_HI=0x04 <- C[63:32] (both read back),
              OI_CTRL=0x30 <- 1, poll OI_CTRL[0] until 0, OI_RESP=0x34 -> lanes [5:2], done [1]
  FF bank   : CHAL_LO/CHAL_HI, FF_CTRL=0x40 <- 1, poll FF_CTRL[0] until 0,
              FF_RESP=0x44 -> lanes [3:0], done [5], tap arbiters (feed bits) [9:6]
Bit j of C (j = 0 is the least significant bit) is the select of stage j.  Rail 0 = top_p, rail 1 = bot_p.
"""
import argparse
import datetime
import glob
import gzip
import hashlib
import json
import os
import platform
import struct
import subprocess
import sys
import time

sys.path.insert(0, '/home/xilinx/puf')
import puf_server_apuf_ff_20260917 as fw  # noqa: E402  (the frozen server module)

EXPECTED_BIT_SHA256 = '224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd'
EXPECTED_SERVER_SHA256 = 'a057df2c6136e72ed9ae10be55dbcbc2ab12f8a16f15d656e7bc1e17c488c1c5'
EXPECTED_CFG = 0x00080804            # clr = 4, launch = 8, settle = 8 cycles (reset values of puf_flam_top.v)
XADC = '/sys/bus/iio/devices/iio:device0/'
FPGA_STATE = '/sys/class/fpga_manager/fpga0/state'
BOOT_ID = '/proc/sys/kernel/random/boot_id'
LANES = 4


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
        offset = 0.0
        if os.path.exists(XADC + prefix + '_offset'):
            offset = float(open(XADC + prefix + '_offset').read())
        return (raw + offset) * scale
    return {
        'die_temp_c': round(sensor('in_temp0') / 1000.0, 3),
        'vccint_v': round(sensor('in_voltage0_vccint') / 1000.0, 4),
        'vccaux_v': round(sensor('in_voltage1_vccaux') / 1000.0, 4),
        'vccbram_v': round(sensor('in_voltage2_vccbram') / 1000.0, 4),
        'vccpint_v': round(sensor('in_voltage3_vccpint') / 1000.0, 4),
        'vccpaux_v': round(sensor('in_voltage4_vccpaux') / 1000.0, 4),
        'vccoddr_v': round(sensor('in_voltage5_vccoddr') / 1000.0, 4),
    }


def uptime():
    return float(open('/proc/uptime').read().split()[0])


def fpga_state():
    return open(FPGA_STATE).read().strip()


def kernel_log_fpga():
    out = subprocess.run(['dmesg'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode('utf-8', 'replace')
    return [line for line in out.splitlines() if 'fpga_manager' in line or 'fpga' in line.lower()]


def firmware_table():
    rows = []
    for path in sorted(glob.glob('/lib/firmware/*.bin')):
        st = os.stat(path)
        if st.st_size >= 2 ** 20:          # only full bitstreams (the PYNQ image ships small firmware files too)
            rows.append({'name': os.path.basename(path), 'size': st.st_size,
                         'mtime_utc_unaligned': datetime.datetime.utcfromtimestamp(st.st_mtime).strftime('%Y-%m-%dT%H:%M:%SZ'),
                         'sha256': sha256(path)})
    return rows


def measure(mmio, ctrl, resp, word, timeout_s=1.0):
    """One measurement with the register sequence of the frozen server; returns the raw response word.

    Identical to puf_server_apuf_ff_20260917.measure_apuf_lanes() / measure_ff_lanes() except that the
    challenge registers are read back and the raw response word is returned instead of the lane bits.
    """
    lo, hi = word & 0xFFFFFFFF, (word >> 32) & 0xFFFFFFFF
    mmio.write(fw.REG_CHAL_LO, lo)
    mmio.write(fw.REG_CHAL_HI, hi)
    check(mmio.read(fw.REG_CHAL_LO) == lo and mmio.read(fw.REG_CHAL_HI) == hi, 'challenge register read-back mismatch')
    mmio.write(ctrl, 1)
    mmio.read(ctrl)
    deadline = time.time() + timeout_s
    while True:
        if not (mmio.read(ctrl) & 1):
            break
        if time.time() > deadline:
            raise RuntimeError('measurement timeout (busy stuck) at ctrl 0x%02X' % ctrl)
    return mmio.read(resp)


def decode(word, bank):
    """lane bits [4], tap bits [4] or None, done flag"""
    if bank == 'apuf':
        lanes = [(word >> (2 + i)) & 1 for i in range(LANES)]
        return lanes, None, (word >> 1) & 1, word >> 6           # unused upper bits (must be 0)
    lanes = [word >> i & 1 for i in range(LANES)]
    taps = [(word >> (6 + i)) & 1 for i in range(LANES)]
    return lanes, taps, (word >> 5) & 1, word >> 10


def load_challenges(path, limit):
    words = []
    with gzip.open(path, 'rt', newline='') as f:
        header = f.readline().rstrip('\n')
        check(header == 'challenge_index,challenge_hex', 'unexpected challenge header %r' % header)
        for line in f:
            idx, hexs = line.rstrip('\n').split(',')
            check(int(idx) == len(words), 'challenge_index %s out of order' % idx)
            check(len(hexs) == 16, 'challenge %s is not 16 hex digits' % hexs)
            words.append(int(hexs, 16))
    check(len(set(words)) == len(words), 'duplicate challenges')
    if limit:
        words = words[:limit]
    return words


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--bit', required=True)
    ap.add_argument('--challenges', required=True)
    ap.add_argument('--repeats', type=int, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--warmup-s', type=float, default=600.0)
    ap.add_argument('--no-program', action='store_true')
    ap.add_argument('--limit', type=int, default=0, help='dry run: only the first N challenges')
    ap.add_argument('--host-utc', default='', help='host UTC time when the run was started (the board clock is unaligned)')
    a = ap.parse_args()
    check(a.repeats >= 1 and a.repeats % 2 == 1, 'repeats must be odd')
    check(os.path.isdir(a.out) and not os.listdir(a.out), '--out must exist and be empty')

    out = {'purpose': 'CRP capture of the 2026-09-17 Zybo image: four APUF-64 lanes and four FF(15,32) lanes',
           'script_sha256': sha256(os.path.abspath(__file__)),
           'board_python': platform.python_version(), 'host_utc_at_start': a.host_utc,
           'started_utc_unaligned': utc(), 'boot_id': open(BOOT_ID).read().strip(), 'uptime_s_at_start': uptime(),
           'bit_path': a.bit, 'bit_sha256': sha256(a.bit),
           'server_module_sha256': sha256('/home/xilinx/puf/' + os.path.basename(fw.__file__)),
           'server_fw_version': fw.DEVICE_INFO['fw_version'],
           'challenges_file_sha256': sha256(a.challenges), 'challenges_file': os.path.basename(a.challenges),
           'repeats': a.repeats, 'limit': a.limit, 'warmup_s': a.warmup_s, 'programmed': not a.no_program}
    check(out['bit_sha256'] == EXPECTED_BIT_SHA256, 'bitstream SHA-256 mismatch')
    check(out['server_module_sha256'] == EXPECTED_SERVER_SHA256, 'server module SHA-256 mismatch')
    check(fpga_state() == 'operating', 'FPGA manager is not operating')

    words = load_challenges(a.challenges, a.limit)
    n = len(words)
    out['n_challenges'] = n

    # ---- state before programming -------------------------------------------------------------------------
    out['before_programming'] = {'utc_unaligned': utc(), 'uptime_s': uptime(), 'fpga_state': fpga_state(),
                                 'xadc': xadc(), 'kernel_log_fpga': kernel_log_fpga(), 'firmware_files': firmware_table()}

    # ---- program the PL ----------------------------------------------------------------------------------
    if not a.no_program:
        t0 = time.time()
        fw.load_bitstream(a.bit, 'puf_flam')       # same tag the server uses at start-up
        out['programming'] = {'utc_unaligned': utc(), 'host_utc': a.host_utc, 'uptime_s': uptime(), 'duration_s': round(time.time() - t0, 3),
                              'tag': 'puf_flam', 'method': 'Linux FPGA manager (/sys/class/fpga_manager/fpga0/firmware), .bin written by puf_server_apuf_ff_20260917.load_bitstream',
                              'fpga_state_after': fpga_state()}
        check(fpga_state() == 'operating', 'FPGA manager is not operating after programming')
        time.sleep(1.0)
    mmio = fw.Mmio(0x40000000, 0x1000)

    # ---- register-map checks -----------------------------------------------------------------------------
    def register_checks(tag):
        r = {'utc_unaligned': utc(), 'xadc': xadc()}
        r['cfg'] = '0x%08X' % mmio.read(fw.REG_CFG)
        check(mmio.read(fw.REG_CFG) == EXPECTED_CFG, 'CFG register is not the reset value 0x00080804')
        r['dbg'] = '0x%08X' % mmio.read(fw.REG_DBG)
        for w in (0x0000000000000000, 0xFFFFFFFFFFFFFFFF, 0x123456789ABCDEF0, 0x0000000000000001, 0x8000000000000000):
            mmio.write(fw.REG_CHAL_LO, w & 0xFFFFFFFF)
            mmio.write(fw.REG_CHAL_HI, w >> 32)
            check(mmio.read(fw.REG_CHAL_LO) == (w & 0xFFFFFFFF) and mmio.read(fw.REG_CHAL_HI) == (w >> 32), 'challenge read-back failed')
        r['challenge_readback'] = 'ok on 5 patterns'
        for w in words[:16]:
            raw = measure(mmio, fw.REG_OI_CTRL, fw.REG_OI_RESP, w)
            lanes, _, done, upper = decode(raw, 'apuf')
            check(done == 1 and upper == 0 and set(lanes) <= {0, 1}, 'APUF bank: done flag not set after measurement (raw 0x%08X)' % raw)
            raw = measure(mmio, fw.REG_FF_CTRL, fw.REG_FF_RESP, w)
            lanes, taps, done, upper = decode(raw, 'ff')
            check(done == 1 and upper == 0 and set(lanes + taps) <= {0, 1}, 'FF bank: done flag not set after measurement (raw 0x%08X)' % raw)
        r['done_flags'] = 'set after every measurement (16 challenges x 2 banks)'
        r['cfg_after'] = '0x%08X' % mmio.read(fw.REG_CFG)
        return r

    out['register_checks_before_warmup'] = register_checks('before')
    check(mmio.read(fw.REG_CFG) == EXPECTED_CFG, 'CFG register changed')

    # ---- warm-up -----------------------------------------------------------------------------------------
    out['warmup'] = {'seconds': a.warmup_s, 'started_utc_unaligned': utc(), 'xadc_start': xadc()}
    t_end = time.time() + a.warmup_s
    while time.time() < t_end:
        time.sleep(min(60.0, max(0.0, t_end - time.time())))
        print('[warmup] %s uptime %.0f %s' % (utc(), uptime(), json.dumps(xadc())), flush=True)
    out['warmup'].update({'finished_utc_unaligned': utc(), 'xadc_end': xadc()})
    out['register_checks_after_warmup'] = register_checks('after')
    check(open(BOOT_ID).read().strip() == out['boot_id'], 'boot id changed')

    # ---- capture -----------------------------------------------------------------------------------------
    apuf_words = bytearray(2 * n * a.repeats)        # uint16 per (challenge, repeat), C order
    ff_words = bytearray(2 * n * a.repeats)
    rounds = []
    for r in range(a.repeats):
        for bank, ctrl, resp, buf in (('apuf', fw.REG_OI_CTRL, fw.REG_OI_RESP, apuf_words),
                                      ('ff', fw.REG_FF_CTRL, fw.REG_FF_RESP, ff_words)):
            x0 = xadc()
            t0 = time.time()
            for i, w in enumerate(words):
                raw = measure(mmio, ctrl, resp, w)
                lanes, taps, done, upper = decode(raw, bank)
                check(done == 1 and upper == 0, '%s bank: done flag not set (challenge %d, round %d, raw 0x%08X)' % (bank, i, r, raw))
                struct.pack_into('<H', buf, 2 * (i * a.repeats + r), raw)
            dt = time.time() - t0
            rounds.append({'round': r, 'bank': bank, 'utc_unaligned': utc(), 'duration_s': round(dt, 4),
                           'us_per_measurement': round(1e6 * dt / n, 1), 'xadc_start': x0, 'xadc_end': xadc(),
                           'done_checks': n, 'challenge_readback_checks': n})
            print('[capture] round %d %s %d challenges in %.3f s (%.1f us each)' % (r, bank, n, dt, 1e6 * dt / n), flush=True)
    out['rounds'] = rounds
    out['capture_finished_utc_unaligned'] = utc()

    # ---- post checks -------------------------------------------------------------------------------------
    out['after_capture'] = {'utc_unaligned': utc(), 'uptime_s': uptime(), 'fpga_state': fpga_state(), 'xadc': xadc(),
                            'cfg': '0x%08X' % mmio.read(fw.REG_CFG), 'kernel_log_fpga': kernel_log_fpga()}
    check(out['after_capture']['cfg'] == '0x%08X' % EXPECTED_CFG, 'CFG register changed during the capture')
    check(fpga_state() == 'operating' and open(BOOT_ID).read().strip() == out['boot_id'], 'board state changed')

    # ---- derived arrays and files ------------------------------------------------------------------------
    apuf = struct.unpack('<%dH' % (n * a.repeats), bytes(apuf_words))
    ff = struct.unpack('<%dH' % (n * a.repeats), bytes(ff_words))
    a_lanes, f_lanes, f_taps = bytearray(), bytearray(), bytearray()
    for w in apuf:
        lanes, _, _, _ = decode(w, 'apuf')
        a_lanes.extend(lanes)
    for w in ff:
        lanes, taps, _, _ = decode(w, 'ff')
        f_lanes.extend(lanes)
        f_taps.extend(taps)
    files = {'apuf_respword_u16.bin': bytes(apuf_words), 'ff_respword_u16.bin': bytes(ff_words),
             'apuf_resp_u8.bin': bytes(a_lanes), 'ff_resp_u8.bin': bytes(f_lanes), 'ff_tap_u8.bin': bytes(f_taps)}
    for name, data in files.items():
        with open(os.path.join(a.out, name), 'wb') as f:
            f.write(data)
    out['files'] = {name: {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)} for name, data in files.items()}
    out['shapes'] = {'apuf_respword_u16.bin': [n, a.repeats], 'ff_respword_u16.bin': [n, a.repeats],
                     'apuf_resp_u8.bin': [n, a.repeats, LANES], 'ff_resp_u8.bin': [n, a.repeats, LANES], 'ff_tap_u8.bin': [n, a.repeats, LANES],
                     'layout': 'C order, uint16 little-endian / uint8; axis 0 = challenge in file order, 1 = round, 2 = lane'}
    ones = lambda arr: [sum(arr[LANES * (i * a.repeats + r) + l] for r in range(a.repeats) for i in range(n)) for l in range(LANES)]
    out['ones_per_lane'] = {'apuf': ones(a_lanes), 'ff': ones(f_lanes), 'ff_tap': ones(f_taps)}
    out['total_reads'] = 2 * n * a.repeats
    out['finished_utc_unaligned'] = utc()
    out['status'] = 'complete'
    with open(os.path.join(a.out, 'capture.json'), 'w') as f:
        json.dump(out, f, indent=1, sort_keys=True)
        f.write('\n')
    print('[done] %s' % json.dumps({'n': n, 'repeats': a.repeats, 'ones_per_lane': out['ones_per_lane']}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:  # leave a trace of the failure next to the data
        print('[error] %s: %s' % (type(exc).__name__, exc), file=sys.stderr, flush=True)
        raise
