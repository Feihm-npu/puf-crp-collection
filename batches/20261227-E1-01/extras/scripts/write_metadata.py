#!/usr/bin/env python3
"""Write metadata.json of batch 20261227-E1-01 from the capture record, the placement and the STA tables.

  python3 write_metadata.py --batch <batch dir> --capture <capture dir> --sta <parsed sta dir> --placements placements.json \
      --crosscheck crosscheck_tcp.json --date 2026-12-27
"""
import argparse
import csv
import hashlib
import json
import os
import statistics

CHALLENGE_FILE = 'challenges/E1_k64_n10000.csv.gz'
CHALLENGE_SHA256 = 'e0d3529e20d888dacf1d055151668cb8bf796354e55fe3c75deebe918e34eafc'
RTL = {
    'apuf_core.v': 'a57d907b0d510b81eb8888a424313c17302ccfa54fdee16f6fe1ddf99d9714fb',
    'ff_apuf_core.v': '4eb6135edf43855854c6516891391a312313a7895ebd9915151337a8e7e51bbc',
    'puf_flam_top.v': 'f8d2394cb3618810f8987073a2b459c2920e4f770e2914c49cb44f88c37a65ed',
    'puf4x4_core.v': 'f4ed6372c114c2315ff5e6dec9c9ec30909b129936e35af73c12683c95d8da86',
    'tpdoa_race_core.v': '43f05cde2591783b6e4b85427849fa519b523d6a7846f24b25179ac41d7c9e46',
}
LANES = 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', required=True)
    ap.add_argument('--capture', required=True)
    ap.add_argument('--sta', required=True)
    ap.add_argument('--placements', required=True)
    ap.add_argument('--crosscheck', required=True)
    ap.add_argument('--date', required=True)
    a = ap.parse_args()
    cap = json.load(open(os.path.join(a.capture, 'capture.json')))
    plc = json.load(open(a.placements))
    sta = json.load(open(os.path.join(a.sta, 'sta_summary.json')))
    xc = json.load(open(a.crosscheck))
    assert cap['status'] == 'complete' and cap['n_challenges'] == 10000 and cap['repeats'] == 11
    rounds = cap['rounds']
    temps = [r[k]['die_temp_c'] for r in rounds for k in ('xadc_start', 'xadc_end')]
    vccs = [r[k]['vccint_v'] for r in rounds for k in ('xadc_start', 'xadc_end')]
    boot_utc = '2026-12-21T12:09:57Z (20:09:57 +08:00, boot_id %s)' % cap['boot_id']
    prog = cap['programming']
    # host UTC of the programming and of the capture, from the uptime offset (boot at 2026-12-21T12:09:57Z +- 1 s)
    import datetime
    boot = datetime.datetime(2026, 12, 21, 12, 9, 57, tzinfo=datetime.timezone.utc)
    def host_utc(up):
        return (boot + datetime.timedelta(seconds=up)).strftime('%Y-%m-%dT%H:%M:%SZ')
    prog_utc = host_utc(prog['uptime_s'])
    # the rounds carry only the unaligned board clock; the board clock is 2020-12-06T18:46:21Z <-> uptime 509365.0
    board_clock_offset = datetime.datetime(2020, 12, 6, 18, 46, 21, 162000, tzinfo=datetime.timezone.utc) - datetime.timedelta(seconds=prog['uptime_s'])
    def host_utc_of_board(ts):
        t = datetime.datetime.strptime(ts, '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=datetime.timezone.utc)
        return (t - board_clock_offset + boot).strftime('%Y-%m-%dT%H:%M:%SZ')
    first = host_utc_of_board(rounds[0]['utc_unaligned'])
    last = host_utc_of_board(cap['capture_finished_utc_unaligned'])
    xadc = 'XADC die temperature %.2f..%.2f C (mean %.2f), VCCINT %.4f..%.4f V (mean %.4f)' % (
        min(temps), max(temps), statistics.mean(temps), min(vccs), max(vccs), statistics.mean(vccs))

    def core_placement(kind, k):
        p = plc['%s_lane%d' % (kind, k)]
        inst = ('g_oi_apuf[%d].u_oi_core' if kind == 'apuf' else 'g_ff_apuf[%d].u_ff_core') % k
        arb = ', '.join('%s %s/%s' % (n, v[0], v[1]) for n, v in sorted(p['flip_flops'].items()))
        launch = ', '.join('%s %s' % (n.split('/')[-1], v) for n, v in sorted(p['lut1_buffers'].items()) if n.endswith(('u_launch_top', 'u_launch_bot')))
        return ('%s %s: %d LUT3 switches + 2 LUT1 launch buffers (%s) + arbiter FF %s; %d slices in %s, default placement and routing of Vivado 2025.2 '
                '(no pblock, no locked pins or routes); per-stage sites in extras/sta/stage_sites.tsv, routes in extras/sta/out/nets.tsv'
                % ('orig_apuf_k64' if kind == 'apuf' else 'orig_ff_15_32', inst, 128, launch, arb, p['n_slices'], p['bbox']))

    devices = []
    for k in range(LANES):
        devices.append({'device_id': 'lane%d' % k, 'board_id': 'Z7010',
                        'placement': core_placement('apuf', k) + ' | ' + core_placement('ff', k),
                        'notes': 'lane index k = bit k of OI_RESP[5:2] (APUF bank) and of FF_RESP[3:0] / FF_RESP[9:6] (FF bank, final / tap arbiter); '
                                 'the two designs of one lane are different cores at different sites and share only the challenge register and the launch signal of their bank'})

    tap = {k: sta['ff_lane%d' % k]['max']['tap'] for k in range(LANES)}
    slack_min = min(min(v['slack_slow_corner_ns'], v['slack_fast_corner_ns']) for v in tap.values())
    arb_rows = [r for r in csv.DictReader(open(os.path.join(a.sta, 'arbiter_inputs.tsv')), delimiter='\t') if r['corner'] == 'max']

    def net_delay(core, which, inp):
        return [float(r['net_delay_ns']) for r in arb_rows if r['core'] == core and r['arbiter'] == which and r['input'] == inp and 'worst' not in r['path']]

    def rng(v):
        return '%.2f..%.2f ns' % (min(v), max(v)) if len(set(v)) > 1 else '%.2f ns' % v[0]

    ff_notes = []
    for k in range(LANES):
        t = tap[k]
        ff_notes.append('lane%d: C (rail 1) at tap arbiter latest %.2f ns, select at stage-32 I2 %.2f ns, earliest racing edge at stage-32 inputs %.2f ns (slow corner) -> slack %.2f ns slow / %.2f ns fast'
                        % (k, t['C_arrival_latest_ns'], t['select_arrival_latest_ns'], t['data_stage32_inputs_earliest_ns'], t['slack_slow_corner_ns'], t['slack_fast_corner_ns']))
    meta = {
        'schema_version': 1,
        'batch_id': os.path.basename(os.path.normpath(a.batch)),
        'experiment': 'E1',
        'synthetic': False,
        'supersedes': None,
        'date_measured': a.date,
        'repeats': 11,
        'hardware': {
            'board_id': 'Z7010',
            'fpga_part': 'xc7z010clg400-1',
            'board_model': 'Digilent Zybo Z7-10 (PYNQ 2.5.6 image, Python 3.6.5)',
            'arbiter_circuit': ('D flip-flop arbiter (FDCE): rail 0 (top_p) on D, rail 1 (bot_p) on CLK, asynchronous active-high clear arb_clr; '
                                'Q = 1 when the rail-0 edge arrives first. Same circuit and orientation for the final arbiter of every APUF lane (q_reg), '
                                'the final arbiter of every FF lane (final_q_reg) and the tap arbiter of the FF lanes (feed_q_reg) — the default of '
                                'docs/E1_feedforward.md section 3, item 4 (rtl/apuf_core.v lines 72-80, rtl/ff_apuf_core.v lines 26-32 and 55-61)'),
            'toolchain': ('Vivado v2025.2 (64-bit) SW Build 6299465 for the bitstream (header UserID=0XFFFFFFFF, Version=2025.2, 2026/09/17 16:57:21); '
                          'measurement: PYNQ 2.5.6, Linux FPGA manager (/sys/class/fpga_manager/fpga0) and /dev/mem register access'),
            'rtl_commit': ('not under version control (fpga/ is not a Git repository); the RTL of the image is identified by SHA-256: '
                           + ', '.join('%s %s' % (k, v[:16]) for k, v in RTL.items())
                           + '; build script bd/build_ff.tcl; bitstream system_wrapper_apuf_ff_20260917.bit SHA-256 %s; full values in extras/rtl/build_manifest.json' % cap['bit_sha256']),
            'clock_mhz': 100,
            'notes': ('Original image system_wrapper_apuf_ff_20260917.bit (SHA-256 %s): block design ps7 (M_AXI_GP0, FCLK0 100 MHz) + puf_flam_top AXI4-Lite slave at 0x40000000. '
                      'The image contains five 64-stage APUF cores and four 64-stage FF(15,32) cores written in plain RTL (two LUT3 #(.INIT(8\'hCA)) switches per stage with DONT_TOUCH, '
                      'LUT1 launch buffers, FDCE arbiters) and implemented by Vivado 2025.2 with default settings: no stage macro, no pblock, no relative placement, no LOCK_PINS, '
                      'no route locking, no user constraints (only the generated dont_touch.xdc). Each core occupies 38-48 slices scattered over about SLICE_X0..X31/Y17..Y37. '
                      'This batch reads the four APUF cores g_oi_apuf[0..3].u_oi_core (register OI_RESP[5:2], start OI_CTRL <- 1) and the four FF cores g_ff_apuf[0..3].u_ff_core '
                      '(register FF_RESP[3:0], tap arbiters FF_RESP[9:6], start FF_CTRL <- 1); the fifth APUF u_core (shared core of the flam/ct families) is not part of the batch. '
                      'Challenge: CHAL_LO 0x00 <- C[31:0], CHAL_HI 0x04 <- C[63:32], bit j = challenge_q[j] = select of stage j; both registers are read back before every measurement. '
                      'CFG register 0x10 = 0x00080804 during the whole batch (arb_clr 4 cycles, launch 8 cycles, settle 8 cycles = reset values of puf_flam_top.v); there is no hardware-ID register in this image, '
                      'the image was identified by the bitstream hash, the kernel log of the FPGA manager, the CFG value, the challenge read-back and the done flags (OI_RESP[1], FF_RESP[5]) that were 1 after every measurement. '
                      'The FF loop is single-launch: the tap arbiter latches the race after stage 15 during the same measurement and its output drives the select of stage 32 (replace mode); '
                      'the PL was programmed from the .bit through the Linux FPGA manager at %s (host UTC) and warmed up 600 s; same boot as the 2026-12-26 retest (booted %s).'
                      % (cap['bit_sha256'], prog_utc, boot_utc)),
        },
        'conditions': {
            'temperature_c': round(statistics.mean(temps), 2),
            'supply_voltage_v': round(statistics.mean(vccs), 4),
            'warmup_minutes': 10,
            'notes': ('Room temperature and nominal voltage only; %s during the 22 passes (per-pass readings in extras/capture/capture.json); the board had been powered for 5.9 days (uptime) and the PL '
                      'had been programmed 10 min before the first reading. Repeats measured in 11 interleaved rounds: in every round all 10^4 challenges in file order on the APUF bank, then on the FF bank '
                      '(consecutive challenges about 165 us apart, one pass 1.6-1.9 s); challenge %d..%d of challenges/E1_k64_n10000.csv.gz, capture %s to %s host UTC (the board clock is not synchronised and shows 2020-12-06, '
                      'all times are host UTC). Cross-check: the frozen TCP server (puf_server_apuf_ff_20260917.py, families apuf_lanes/ff_lanes) read the first %d challenges at %s host UTC (one minute after the capture) and agreed with the '
                      'majority votes on 99.7-99.95 %% of the readings per lane (extras/crosscheck_tcp.json).' % (xadc, 0, cap['n_challenges'] - 1, first, last, xc['n_challenges'], xc['utc'][:19] + 'Z')),
        },
        'designs': [
            {
                'design_id': 'orig_apuf_k64', 'type': 'apuf', 'k': 64,
                'challenge_file': CHALLENGE_FILE, 'challenge_file_sha256': CHALLENGE_SHA256,
                'bit_to_stage': 'identity', 'bit_one_means': 'cross',
                'conventions_confirmed_against_rtl': True,
                'notes': ('Original-image APUF, four lanes = g_oi_apuf[0..3].u_oi_core (rtl/apuf_core.v, N_STAGES = 64). Checked against the RTL: challenge_q[j] drives I2 of both LUT3 of stage j '
                          '(identity); LUT3 INIT 8\'hCA gives O = I2 ? I1 : I0 with I1 = the other rail, so bit 1 = cross; arbiter FDCE with D = top_p[64] (rail 0), CLK = bot_p[64] (rail 1), output 1 when rail 0 is first. '
                          'Lane k = OI_RESP[2+k]. ones = final arbiter output of the lane, 11 repeats. Uniformity per lane 0.522/0.607/0.587/0.563, reliability >= 0.998, mean pairwise Hamming distance 0.429 (0.343..0.508).'),
            },
            {
                'design_id': 'orig_ff_15_32', 'type': 'ff', 'k': 64,
                'challenge_file': CHALLENGE_FILE, 'challenge_file_sha256': CHALLENGE_SHA256,
                'bit_to_stage': 'identity', 'bit_one_means': 'cross',
                'tap_after_stage': 15, 'ff_stage': 32, 'ff_mode': 'replace', 'tap_one_means': 'cross',
                'arbiters_same_orientation': True,
                'conventions_confirmed_against_rtl': True,
                'tap_output_observed': True, 'tap_settling_checked': True,
                'tap_settling_slack_ns': round(slack_min, 2),
                'notes': ('Original-image feed-forward APUF, four lanes = g_ff_apuf[0..3].u_ff_core (rtl/ff_apuf_core.v, N_STAGES = 64, FEED_TAP = 15, FEED_STAGE = 32). Checked against the RTL: '
                          'feed_q_reg is an FDCE with D = top_p[FEED_TAP+1] = top_p[16] and CLK = bot_p[16], i.e. the tap arbiter sits on the outputs of stage 15 (tap_after_stage = 15) and outputs 1 when rail 0 is first, '
                          'the same orientation as the final arbiter; stage_sel of stage 32 = feed_q and challenge[32] is unused (ff_mode = replace); feed_q = 1 makes the LUT3 of stage 32 take I1 = cross (tap_one_means = cross). '
                          'tap_ones = FF_RESP[9:6] (feed_q of the lane, read with the final response of the same measurement). tap_settling_slack_ns = earliest arrival of the racing edges at the four data inputs of stage 32 minus '
                          'the latest arrival of the tap output at the two I2 pins of stage 32, over all challenge patterns and both process corners (extras/sta/tap_settling.tsv); per lane %s. '
                          'Lane k = FF_RESP[k]. Uniformity per lane 0.613/0.611/0.631/0.600, reliability >= 0.998, mean pairwise Hamming distance 0.405 (0.378..0.436); tap arbiter uniformity 0.480/0.573/0.538/0.668.'
                          % '; '.join(ff_notes)),
            },
        ],
        'devices': devices,
        'missing': [],
    }
    with open(os.path.join(a.batch, 'metadata.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
        f.write('\n')
    print(json.dumps({'first': first, 'last': last, 'prog_utc': prog_utc, 'xadc': xadc, 'slack_min': slack_min, 'T': meta['conditions']['temperature_c'], 'V': meta['conditions']['supply_voltage_v']}))


if __name__ == '__main__':
    main()
