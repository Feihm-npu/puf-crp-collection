#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reproduce the all-zero responses of the 2026-12-25 capture (collections/20261225-Z7010).

The kernel log of the board shows that between 2026-12-25 00:07:51 and 11:44:04 (host time) the PL held
puf_E2_apuf_k16.bin, the last image of the unified_fpga pilot, while the frozen server of the 2026-09-17
image kept running.  This script loads that same .bin again (it is still in /lib/firmware), runs the
unchanged server functions measure_apuf_lanes() / measure_ff_lanes() / measure_one() on the first
challenges of the 12-25 panel, records what they return, and then restores the 2026-09-17 image.

Runs as root on the board:  sudo python3 repro_zero_1225.py --out repro.json
"""
import argparse
import datetime
import hashlib
import json
import os
import struct
import subprocess
import sys
import time

sys.path.insert(0, '/home/xilinx/puf')
import puf_server_apuf_ff_20260917 as fw  # noqa: E402

PILOT_BIN = 'puf_E2_apuf_k16.bin'
ORIGINAL_BIT = '/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit'
ORIGINAL_SHA = '224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd'
FPGA_MAN = fw.FPGA_MAN
FPGA_MAN_FLAGS = fw.FPGA_MAN_FLAGS


def utc():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()



def klog():
    out = subprocess.run(['dmesg'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode('utf-8', 'replace')
    return [l for l in out.splitlines() if 'fpga_manager' in l]


def regs(mmio):
    return {'0x%02X' % off: '0x%08X' % mmio.read(off) for off in (0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x30, 0x34, 0x40, 0x44)}


def run_server_functions(mmio, words):
    res = {}
    for name, fn in (('measure_apuf_lanes', fw.measure_apuf_lanes), ('measure_ff_lanes', fw.measure_ff_lanes), ('measure_one', fw.measure_one)):
        rows = []
        t0 = time.time()
        for w in words:
            t1 = time.time()
            try:
                rows.append({'challenge': '0x%016X' % w, 'result': fn(mmio, w), 'us': round(1e6 * (time.time() - t1), 1)})
            except Exception as exc:
                rows.append({'challenge': '0x%016X' % w, 'error': '%s: %s' % (type(exc).__name__, exc), 'us': round(1e6 * (time.time() - t1), 1)})
                break
        res[name] = {'rows': rows, 'total_s': round(time.time() - t0, 4)}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--challenges', required=True, help='JSON list of 64-bit challenge words')
    ap.add_argument('--no-restore', action='store_true')
    a = ap.parse_args()
    words = [w & 0xFFFFFFFFFFFFFFFF for w in json.load(open(a.challenges))][:8]
    rep = {'utc_unaligned': utc(), 'boot_id': open('/proc/sys/kernel/random/boot_id').read().strip(), 'uptime_s': float(open('/proc/uptime').read().split()[0]),
           'pilot_bin': PILOT_BIN, 'pilot_bin_sha256': sha256('/lib/firmware/' + PILOT_BIN), 'challenges': ['0x%016X' % w for w in words],
           'kernel_log_fpga_before': klog()[-6:]}
    check = open(fw.FPGA_MAN_FLAGS.replace('flags', 'state')).read().strip()
    rep['fpga_state_before'] = check
    mmio = fw.Mmio(0x40000000, 0x1000)
    rep['regs_original_image'] = regs(mmio)
    rep['server_functions_on_original_image'] = run_server_functions(mmio, words)

    # ---- put the pilot image back into the PL exactly as the pilot left it on 2026-12-25 00:07:51 ---------
    with open(FPGA_MAN_FLAGS, 'w') as f:
        f.write('0')
    t0 = time.time()
    with open(FPGA_MAN, 'w') as f:
        f.write(PILOT_BIN)
    time.sleep(0.5)
    rep['pilot_image_load'] = {'utc_unaligned': utc(), 'uptime_s': float(open('/proc/uptime').read().split()[0]), 'duration_s': round(time.time() - t0, 3),
                               'fpga_state': open(fw.FPGA_MAN.replace('firmware', 'state')).read().strip()}
    mmio = fw.Mmio(0x40000000, 0x1000)
    rep['regs_pilot_image'] = regs(mmio)
    rep['server_functions_on_pilot_image'] = run_server_functions(mmio, words)
    rep['regs_pilot_image_after'] = regs(mmio)

    # ---- restore the 2026-09-17 image ----------------------------------------------------------------------
    if not a.no_restore:
        check = sha256(ORIGINAL_BIT) == ORIGINAL_SHA
        t0 = time.time()
        fw.load_bitstream(ORIGINAL_BIT, 'puf_flam')
        time.sleep(0.5)
        rep['restore'] = {'utc_unaligned': utc(), 'uptime_s': float(open('/proc/uptime').read().split()[0]), 'duration_s': round(time.time() - t0, 3),
                          'bit_sha256': ORIGINAL_SHA, 'fpga_state': open(fw.FPGA_MAN.replace('firmware', 'state')).read().strip()}
        mmio = fw.Mmio(0x40000000, 0x1000)
        rep['regs_original_image_after_restore'] = regs(mmio)
        rep['server_functions_on_original_image_after_restore'] = run_server_functions(mmio, words)
    rep['kernel_log_fpga_after'] = klog()[-8:]
    with open(a.out, 'w') as f:
        json.dump(rep, f, indent=1)
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()
