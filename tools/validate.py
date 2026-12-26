"""Validate one delivery batch against docs/data_format.md and print summary statistics.

  python3 tools/validate.py batches/<batch_id>            # needs Python 3.8+ and numpy only
  python3 tools/validate.py batches/<batch_id> --no-summary

Exit code 0: the batch is valid (warnings may still be printed).  Exit code 1: at least one error.
The summaries are the uniformity, reliability and uniqueness of each design.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_VERSION = 1
BATCH_RE = re.compile(r"^(SYN-)?[0-9]{8}-E[12]-[0-9]{2}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
HEADER = ["challenge_index", "challenge_hex", "ones", "repeats"]
HEADER_TAP = HEADER + ["tap_ones"]
ALLOWED_TOP = {"metadata.json", "SHA256SUMS", "README.md", "notes.md"}
BOARDS = {"Z7010", "U200"}          # the two boards of this study (user, 2026-12-04); one board per batch
ALLOWED_DIRS = {"data", "extras"}


class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def err(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def need(d, key, typ, rep, where, allow_none=False, choices=None):
    if key not in d:
        rep.err(f"{where}: missing field '{key}'")
        return None
    v = d[key]
    if v is None:
        if not allow_none:
            rep.err(f"{where}: field '{key}' must not be null")
        return None
    if typ is int and isinstance(v, bool) or not isinstance(v, typ):
        rep.err(f"{where}: field '{key}' has type {type(v).__name__}, expected {typ}")
        return None
    if choices is not None and v not in choices:
        rep.err(f"{where}: field '{key}' = {v!r}, expected one of {sorted(choices, key=str)}")
        return None
    return v


def read_challenges(path, rep):
    with gzip.open(path, "rt", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] != ["challenge_index", "challenge_hex"]:
        rep.err(f"{path}: unexpected header {rows[0] if rows else None}")
        return None
    hexes = [r[1].lower() for r in rows[1:]]
    idx = [int(r[0]) for r in rows[1:]]
    if idx != list(range(len(idx))):
        rep.err(f"{path}: challenge_index is not 0..n-1")
    return hexes


def check_metadata(meta, batch_name, rep):
    w = "metadata.json"
    if need(meta, "schema_version", int, rep, w) != SCHEMA_VERSION:
        rep.err(f"{w}: schema_version must be {SCHEMA_VERSION}")
    bid = need(meta, "batch_id", str, rep, w)
    if bid is not None:
        if not BATCH_RE.match(bid):
            rep.err(f"{w}: batch_id {bid!r} does not match YYYYMMDD-E<1|2>-NN")
        if bid != batch_name:
            rep.err(f"{w}: batch_id {bid!r} differs from the directory name {batch_name!r}")
    exp = need(meta, "experiment", str, rep, w, choices={"E1", "E2"})
    if bid and exp and f"-{exp}-" not in bid:
        rep.err(f"{w}: batch_id {bid!r} does not contain the experiment {exp}")
    synthetic = need(meta, "synthetic", bool, rep, w)
    if synthetic:
        rep.warn("synthetic = true: this batch is simulated, not measured")
    if bid and synthetic is not None and bool(bid.startswith("SYN-")) != bool(synthetic):
        rep.err(f"{w}: batch_id must start with 'SYN-' exactly when synthetic = true")
    need(meta, "supersedes", str, rep, w, allow_none=True)
    d = need(meta, "date_measured", str, rep, w)
    if d is not None and not DATE_RE.match(d):
        rep.err(f"{w}: date_measured {d!r} is not YYYY-MM-DD")
    rp = need(meta, "repeats", int, rep, w)
    if rp is not None:
        if rp < 1:
            rep.err(f"{w}: repeats must be >= 1")
        elif rp % 2 == 0:
            rep.warn(f"repeats = {rp} is even; majority votes can tie (odd values are requested)")
        elif rp < 5:
            rep.warn(f"repeats = {rp} is below the minimum of 5 requested in docs/data_format.md")
    hw = need(meta, "hardware", dict, rep, w)
    if hw is not None:
        for key in ("fpga_part", "board_model", "toolchain", "rtl_commit"):
            v = need(hw, key, str, rep, w + ".hardware")
            if v is not None and not v.strip():
                rep.err(f"{w}.hardware: '{key}' is empty")
        board = need(hw, "board_id", str, rep, w + ".hardware")
        if board is not None and synthetic is False and board not in BOARDS:
            rep.err(f"{w}.hardware: board_id {board!r} must be one of {sorted(BOARDS)} for measured data")
        if board is not None and not ID_RE.match(board):
            rep.err(f"{w}.hardware: board_id {board!r} must match {ID_RE.pattern}")
        arb = need(hw, "arbiter_circuit", str, rep, w + ".hardware")
        if arb is not None and not arb.strip():
            rep.err(f"{w}.hardware: 'arbiter_circuit' is empty")
        need(hw, "clock_mhz", (int, float), rep, w + ".hardware", allow_none=True)
    cond = need(meta, "conditions", dict, rep, w)
    if cond is not None:
        for key in ("temperature_c", "supply_voltage_v"):
            need(cond, key, (int, float), rep, w + ".conditions", allow_none=True)
    designs = need(meta, "designs", list, rep, w) or []
    devices = need(meta, "devices", list, rep, w) or []
    missing = need(meta, "missing", list, rep, w) or []
    return exp, rp, designs, devices, missing


def check_design(dsg, exp, rep):
    w = f"design {dsg.get('design_id', '?')}"
    did = need(dsg, "design_id", str, rep, w)
    if did is not None and not ID_RE.match(did):
        rep.err(f"{w}: design_id must match {ID_RE.pattern}")
    typ = need(dsg, "type", str, rep, w, choices={"ff", "apuf"})
    k = need(dsg, "k", int, rep, w, choices={16, 64})
    need(dsg, "bit_one_means", str, rep, w, choices={"straight", "cross"})
    bts = dsg.get("bit_to_stage")
    if bts is None:
        rep.err(f"{w}: missing field 'bit_to_stage'")
    elif isinstance(bts, list):
        if k is not None and sorted(bts) != list(range(k)):
            rep.err(f"{w}: bit_to_stage list must be a permutation of 0..k-1")
    elif bts not in ("identity", "reversed"):
        rep.err(f"{w}: bit_to_stage must be 'identity', 'reversed' or a list")
    cf = need(dsg, "challenge_file", str, rep, w)
    need(dsg, "challenge_file_sha256", str, rep, w)
    conf = need(dsg, "conventions_confirmed_against_rtl", bool, rep, w)
    if conf is False:
        rep.err(f"{w}: conventions_confirmed_against_rtl = false; confirm bit_to_stage, bit_one_means and "
                f"(FF) ff_mode, tap_one_means, arbiters_same_orientation against the RTL before measuring")
    if typ == "ff":
        if exp == "E2":
            rep.err(f"{w}: Feed-Forward designs belong to E1")
        a = need(dsg, "tap_after_stage", int, rep, w)
        b = need(dsg, "ff_stage", int, rep, w)
        if None not in (a, b, k) and not 0 <= a < b < k:
            rep.err(f"{w}: need 0 <= tap_after_stage < ff_stage < k")
        mode = need(dsg, "ff_mode", str, rep, w, choices={"replace", "xor"})
        if mode == "replace":
            need(dsg, "tap_one_means", str, rep, w, choices={"straight", "cross"})
        need(dsg, "arbiters_same_orientation", bool, rep, w)
        need(dsg, "tap_output_observed", bool, rep, w)
        settle = need(dsg, "tap_settling_checked", bool, rep, w)
        if settle is False:
            rep.warn(f"{w}: tap_settling_checked = false; the timing condition of docs/E1_feedforward.md "
                     f"section 3, item 6 is unverified (deliver as usual)")
        if "tap_settling_slack_ns" not in dsg:
            rep.err(f"{w}: missing field 'tap_settling_slack_ns' (STA slack of the tap-to-stage-b path, or null)")
        else:
            slack = need(dsg, "tap_settling_slack_ns", (int, float), rep, w, allow_none=True)
            if slack is not None and slack < 0:
                rep.warn(f"{w}: tap_settling_slack_ns = {slack} < 0; the timing condition of docs/E1_feedforward.md "
                         f"section 3, item 6 is not met (deliver as usual)")
    return did, typ, k, cf


def read_data(path, hexes, repeats, tap_allowed, rep, label=None):
    """Return (ones, tap_ones or None) as int arrays, or None after recording errors."""
    name = label or path
    try:
        with gzip.open(path, "rb") as raw:
            text = io.TextIOWrapper(raw, encoding="ascii", newline="")
            reader = csv.reader(text)
            header = next(reader, None)
            rows = list(reader)
    except (OSError, UnicodeDecodeError, EOFError, csv.Error) as e:
        rep.err(f"{name}: cannot read as gzip-compressed ASCII CSV ({e})")
        return None
    if header not in (HEADER, HEADER_TAP):
        rep.err(f"{name}: header {header} is not {','.join(HEADER)}[,tap_ones]")
        return None
    has_tap = header == HEADER_TAP
    if has_tap and not tap_allowed:
        rep.err(f"{name}: tap_ones is present but the design does not declare tap_output_observed = true")
    if len(rows) != len(hexes):
        rep.err(f"{name}: {len(rows)} rows, expected {len(hexes)} (one per challenge of the challenge file)")
        return None
    ncol = len(header)
    try:
        if any(len(r) != ncol for r in rows):
            rep.err(f"{name}: some rows do not have {ncol} columns")
            return None
        idx = np.fromiter((int(r[0]) for r in rows), dtype=np.int64, count=len(rows))
        ones = np.fromiter((int(r[2]) for r in rows), dtype=np.int64, count=len(rows))
        reps = np.fromiter((int(r[3]) for r in rows), dtype=np.int64, count=len(rows))
        tap = np.fromiter((int(r[4]) for r in rows), dtype=np.int64, count=len(rows)) if has_tap else None
    except ValueError as e:
        rep.err(f"{name}: non-integer value ({e})")
        return None
    if not np.array_equal(idx, np.arange(len(rows))):
        rep.err(f"{name}: challenge_index must run 0..n-1 in file order")
    bad = [i for i, r in enumerate(rows) if r[1].lower() != hexes[i]]
    if bad:
        rep.err(f"{name}: challenge_hex differs from the challenge file at {len(bad)} rows (first row {bad[0]})")
    if np.any(reps != repeats):
        rep.err(f"{name}: repeats differs from metadata.repeats = {repeats} in {int((reps != repeats).sum())} rows")
    if np.any(ones < 0) or np.any(ones > reps):
        rep.err(f"{name}: ones outside [0, repeats] in {int(((ones < 0) | (ones > reps)).sum())} rows")
    if tap is not None and (np.any(tap < 0) or np.any(tap > reps)):
        rep.err(f"{name}: tap_ones outside [0, repeats]")
    return ones, tap


def check_manifest(batch, rep):
    man = os.path.join(batch, "SHA256SUMS")
    if not os.path.isfile(man):
        rep.err("SHA256SUMS is missing (run python3 tools/make_manifest.py <batch>)")
        return
    listed = {}
    with open(man, newline="") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n").rstrip("\r")
            if not line:
                continue
            m = re.match(r"^([0-9a-f]{64})  (.+)$", line)
            if not m:
                rep.err(f"SHA256SUMS line {n}: expected '<sha256>  <path>'")
                continue
            listed[m.group(2)] = m.group(1)
    present = []
    for dirpath, dirnames, filenames in os.walk(batch):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith("."):
                continue
            rel = os.path.relpath(os.path.join(dirpath, name), batch).replace(os.sep, "/")
            if rel != "SHA256SUMS":
                present.append(rel)
    for rel in present:
        if rel not in listed:
            rep.err(f"SHA256SUMS does not list {rel}")
        elif sha256(os.path.join(batch, rel)) != listed[rel]:
            rep.err(f"SHA256SUMS: checksum mismatch for {rel}")
    for rel in listed:
        if rel not in present:
            rep.err(f"SHA256SUMS lists {rel}, which does not exist")
    for rel in present:
        top = rel.split("/")[0]
        if "/" not in rel and rel not in ALLOWED_TOP:
            rep.err(f"unexpected file {rel} (allowed at top level: {sorted(ALLOWED_TOP)})")
        elif "/" in rel and top not in ALLOWED_DIRS:
            rep.err(f"unexpected directory {top}/ (allowed: data/, extras/)")
        size = os.path.getsize(os.path.join(batch, rel))
        if size > 50 * 2 ** 20:
            rep.err(f"{rel} is {size / 2 ** 20:.1f} MiB; files must stay at or below 50 MiB (split by device)")


def summarize(design_id, data, repeats):
    """Summary statistics over the devices of one design."""
    ids = sorted(data)
    maj = np.stack([(2 * data[d][0] > repeats).astype(np.int8) for d in ids])            # (D, n)
    ties = sum(int((2 * data[d][0] == repeats).sum()) for d in ids)
    unif = maj.mean(axis=1)
    rel = np.stack([np.maximum(data[d][0], repeats - data[d][0]) / repeats for d in ids]).mean(axis=1)
    stable = np.stack([(data[d][0] == 0) | (data[d][0] == repeats) for d in ids]).mean(axis=1)
    D = len(ids)
    if D >= 2:
        m = maj.astype(np.float64)
        n = m.shape[1]
        s = m.sum(axis=0)
        # mean pairwise fractional Hamming distance from per-challenge counts
        uniq = float((s * (D - s)).sum() / (n * D * (D - 1) / 2))
    else:
        uniq = float("nan")
    print(f"  {design_id}: {D} devices, {maj.shape[1]} challenges, repeats {repeats}")
    print(f"    uniformity (fraction of majority bits = 1): mean {unif.mean():.4f}, range [{unif.min():.4f}, {unif.max():.4f}]")
    print(f"    reliability (agreement of single evaluations with the majority): mean {rel.mean():.4f}, min {rel.min():.4f}")
    print(f"    fully stable challenges: mean {stable.mean():.4f}; majority ties {ties}")
    print(f"    uniqueness (mean pairwise fractional Hamming distance): {uniq:.4f}")
    taps = [data[d][1] for d in ids if data[d][1] is not None]
    if taps:
        tu = np.array([(2 * t > repeats).mean() for t in taps])
        print(f"    tap arbiter uniformity: mean {tu.mean():.4f}, range [{tu.min():.4f}, {tu.max():.4f}]")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("batch", help="path to batches/<batch_id>")
    ap.add_argument("--no-summary", action="store_true")
    a = ap.parse_args()
    batch = os.path.normpath(a.batch)
    rep = Report()
    meta_path = os.path.join(batch, "metadata.json")
    if not os.path.isfile(meta_path):
        print(f"ERROR: {meta_path} not found")
        sys.exit(1)
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"ERROR: metadata.json is not valid UTF-8 JSON ({e})")
        sys.exit(1)
    exp, repeats, designs, devices, missing = check_metadata(meta, os.path.basename(batch), rep)
    hw_board = meta.get("hardware", {}).get("board_id") if isinstance(meta.get("hardware"), dict) else None

    dev_ids = []
    for i, dv in enumerate(devices):
        w = f"device #{i}"
        did = need(dv, "device_id", str, rep, w)
        if did is not None and not ID_RE.match(did):
            rep.err(f"{w}: device_id {did!r} must match {ID_RE.pattern}")
        bid = need(dv, "board_id", str, rep, w)
        if bid is not None and not bid.strip():
            rep.err(f"{w}: board_id is empty")
        need(dv, "placement", str, rep, w)
        dev_ids.append(did)
    if len(set(dev_ids)) != len(dev_ids):
        rep.err("devices: device_id values are not unique")
    if not devices:
        rep.err("devices: list is empty")
    boards = {dv.get("board_id") for dv in devices}
    if devices and hw_board is not None and boards != {hw_board}:
        rep.err(f"devices: every board_id must equal hardware.board_id = {hw_board!r} (one board per batch); "
                f"found {sorted(str(b) for b in boards)}")

    miss = set()
    for i, m in enumerate(missing):
        w = f"missing #{i}"
        miss.add((need(m, "design_id", str, rep, w), need(m, "device_id", str, rep, w)))
        need(m, "reason", str, rep, w)

    design_ids, challenge_cache, all_data = [], {}, {}
    if not designs:
        rep.err("designs: list is empty")
    for dsg in designs:
        did, typ, k, cf = check_design(dsg, exp, rep)
        design_ids.append(did)
        if None in (did, typ, k, cf) or repeats is None:
            continue
        cpath = os.path.join(ROOT, cf)
        if not os.path.isfile(cpath):
            rep.err(f"design {did}: challenge_file {cf} not found in the repository")
            continue
        digest = sha256(cpath)
        if digest != dsg.get("challenge_file_sha256"):
            rep.err(f"design {did}: challenge_file_sha256 does not match {cf}")
            continue
        sums = os.path.join(ROOT, "challenges", "SHA256SUMS")
        with open(sums) as f:
            official = {ln.split()[1]: ln.split()[0] for ln in f if ln.strip()}
        if official.get(os.path.basename(cf)) != digest:
            rep.err(f"design {did}: {cf} is not one of the official challenge files (challenges/SHA256SUMS)")
            continue
        if cf not in challenge_cache:
            challenge_cache[cf] = read_challenges(cpath, rep)
        hexes = challenge_cache[cf]
        if hexes is None:
            continue
        if len(hexes[0]) != k // 4:
            rep.err(f"design {did}: k = {k} but {cf} holds {4 * len(hexes[0])}-bit challenges")
            continue
        all_data[did] = {}
        tap_allowed = typ == "ff" and dsg.get("tap_output_observed") is True
        for dev in dev_ids:
            if dev is None:
                continue
            path = os.path.join(batch, "data", did, f"{dev}.csv.gz")
            if (did, dev) in miss:
                if os.path.exists(path):
                    rep.err(f"{path} exists but ({did}, {dev}) is listed under 'missing'")
                continue
            if not os.path.isfile(path):
                rep.err(f"missing data file data/{did}/{dev}.csv.gz (add it or list it under 'missing')")
                continue
            got = read_data(path, hexes, repeats, tap_allowed, rep, label=f"data/{did}/{dev}.csv.gz")
            if got is not None:
                all_data[did][dev] = got
    if len(set(design_ids)) != len(design_ids):
        rep.err("designs: design_id values are not unique")
    # data files that belong to no declared design or device
    data_root = os.path.join(batch, "data")
    if os.path.isdir(data_root):
        for d in sorted(os.listdir(data_root)):
            if d not in design_ids:
                rep.err(f"data/{d}/ does not correspond to a declared design")
                continue
            for fn in sorted(os.listdir(os.path.join(data_root, d))):
                if not fn.endswith(".csv.gz") or fn[:-7] not in dev_ids:
                    rep.err(f"data/{d}/{fn} does not correspond to a declared device")
    check_manifest(batch, rep)

    for wmsg in rep.warnings:
        print(f"WARNING: {wmsg}")
    for emsg in rep.errors:
        print(f"ERROR: {emsg}")
    if rep.errors:
        print(f"INVALID: {len(rep.errors)} error(s), {len(rep.warnings)} warning(s)")
        sys.exit(1)
    print(f"VALID: batch {meta['batch_id']} ({exp}), board {hw_board}, {len(designs)} design(s), "
          f"{len(dev_ids)} device(s), {len(rep.warnings)} warning(s)")
    if not a.no_summary:
        print("Summaries:")
        for did, data in all_data.items():
            if data:
                summarize(did, data, repeats)
    sys.exit(0)


if __name__ == "__main__":
    main()
