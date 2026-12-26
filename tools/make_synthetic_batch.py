"""Write a SIMULATED delivery batch in the exact delivery format (for format checks and dry runs only).

  python3 tools/make_synthetic_batch.py --experiment E1 --out <dir> [--placements 8]
  python3 tools/make_synthetic_batch.py --experiment E2 --out <dir> [--placements 10]

The batch is marked synthetic (batch_id starts with "SYN-", metadata "synthetic": true), so it can never
be mistaken for measured data.  Never commit synthetic batches under batches/.
Devices are placements on one simulated board ("SIM").  The response bits come from a textbook
additive-delay arbiter chain with Gaussian stage delays and Gaussian decision noise; in the FF designs the
tap arbiter decides first and its output selects stage b.  Only the format matters: the values are placeholders.
"""
import argparse
import datetime
import gzip
import hashlib
import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
E1_FILE = "challenges/E1_k64_n10000.csv.gz"
E2_FILES = {64: "challenges/E2_k64_n100000.csv.gz", 16: "challenges/E2_k16_all65536.csv.gz"}
E1_LOOPS = [(24, 40), (8, 12), (4, 8)]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_hex(rel):
    with gzip.open(os.path.join(ROOT, rel), "rt") as f:
        next(f)
        return [line.rstrip("\n").split(",")[1] for line in f]


def hex_to_bits(hexes, k):
    """Challenge strings -> uint8 array (n, k); column j = bit j (LSB = bit 0)."""
    v = np.array([int(h, 16) for h in hexes], dtype=np.uint64)
    return ((v[:, None] >> np.arange(k, dtype=np.uint64)) & np.uint64(1)).astype(np.uint8)


def delay_difference(W, c):
    """Delay difference at the end of the chain: sum_i w_i prod_{j >= i} c_j.  W (n_dev, k), c (n, k) in +-1."""
    x = np.cumprod(c[:, ::-1], axis=1)[:, ::-1]
    return x @ W.T                                                        # (n, n_dev)


def apuf_ones(W, bits, noise, repeats, rng):
    """Counts of output 1 over `repeats` noisy evaluations; bit 1 crosses; output 1 iff delay difference < 0."""
    c = 1.0 - 2.0 * bits
    D = delay_difference(W, c)
    ones = np.zeros(D.shape, dtype=np.int64)
    for _ in range(repeats):
        ones += (D + noise * rng.standard_normal(D.shape) < 0)
    return ones


def ff_ones(W, bits, a, b, noise, repeats, rng):
    """Single-loop FF chain: tap arbiter after stage a; its output 1 makes stage b cross (replace mode)."""
    c = 1.0 - 2.0 * bits
    n, n_dev = c.shape[0], W.shape[0]
    ones = np.zeros((n, n_dev), dtype=np.int64)
    for _ in range(repeats):
        tap = delay_difference(W[:, :a + 1], c[:, :a + 1]) + noise * rng.standard_normal((n, n_dev)) < 0
        for j in range(n_dev):
            cj = c.copy()
            cj[:, b] = np.where(tap[:, j], -1.0, 1.0)
            D = delay_difference(W[j:j + 1], cj)[:, 0]
            ones[:, j] += (D + noise * rng.standard_normal(n) < 0)
    return ones


def write_csv(path, hexes, ones, repeats):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            lines = ["challenge_index,challenge_hex,ones,repeats"]
            lines += [f"{i},{h},{o},{repeats}" for i, (h, o) in enumerate(zip(hexes, ones.tolist()))]
            gz.write(("\n".join(lines) + "\n").encode("ascii"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", choices=["E1", "E2"], required=True)
    ap.add_argument("--out", required=True, help="parent directory; the batch directory is created inside")
    ap.add_argument("--placements", type=int, default=8)
    ap.add_argument("--repeats", type=int, default=11)
    ap.add_argument("--noise", type=float, default=0.5, help="decision noise SD in units of one stage-delay SD")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    date = datetime.date.today().strftime("%Y%m%d")
    batch_id = f"SYN-{date}-{a.experiment}-01"
    batch = os.path.join(a.out, batch_id)
    os.makedirs(batch, exist_ok=False)
    devices = [{"device_id": f"SIM-P{p + 1:02d}", "board_id": "SIM",
                "placement": f"simulated placement {p + 1}", "notes": ""} for p in range(a.placements)]
    n_dev = len(devices)
    common = {"bit_one_means": "cross", "bit_to_stage": "identity", "conventions_confirmed_against_rtl": True,
              "notes": "simulated"}
    designs = []
    if a.experiment == "E1":
        hexes = load_hex(E1_FILE)
        bits = hex_to_bits(hexes, 64)
        sha = sha256(os.path.join(ROOT, E1_FILE))
        for ta, tb in E1_LOOPS:
            designs.append(dict(design_id=f"ff_{ta}_{tb}", type="ff", k=64, tap_after_stage=ta, ff_stage=tb,
                                ff_mode="replace", tap_one_means="cross", arbiters_same_orientation=True,
                                tap_output_observed=False, tap_settling_checked=True, tap_settling_slack_ns=None,
                                challenge_file=E1_FILE, challenge_file_sha256=sha, **common))
        designs.append(dict(design_id="apuf_k64", type="apuf", k=64, challenge_file=E1_FILE,
                            challenge_file_sha256=sha, **common))
        W = rng.standard_normal((n_dev, 64))          # same placements, same stages in every design
        for d in designs:
            if d["type"] == "ff":
                ones = ff_ones(W, bits, d["tap_after_stage"], d["ff_stage"], a.noise, a.repeats, rng)
            else:
                ones = apuf_ones(W, bits, a.noise, a.repeats, rng)
            for j, dv in enumerate(devices):
                write_csv(os.path.join(batch, "data", d["design_id"], dv["device_id"] + ".csv.gz"),
                          hexes, ones[:, j], a.repeats)
    else:
        for k, rel in sorted(E2_FILES.items(), reverse=True):
            hexes = load_hex(rel)
            bits = hex_to_bits(hexes, k)
            d = dict(design_id=f"apuf_k{k}", type="apuf", k=k, challenge_file=rel,
                     challenge_file_sha256=sha256(os.path.join(ROOT, rel)), **common)
            designs.append(d)
            W = rng.standard_normal((n_dev, k))
            ones = apuf_ones(W, bits, a.noise, a.repeats, rng)
            for j, dv in enumerate(devices):
                write_csv(os.path.join(batch, "data", d["design_id"], dv["device_id"] + ".csv.gz"),
                          hexes, ones[:, j], a.repeats)
    meta = {
        "schema_version": 1, "batch_id": batch_id, "experiment": a.experiment, "synthetic": True,
        "supersedes": None, "date_measured": datetime.date.today().isoformat(), "repeats": a.repeats,
        "hardware": {"board_id": "SIM", "fpga_part": "simulated", "board_model": "simulated",
                     "arbiter_circuit": "simulated D flip-flop arbiter, rail 0 on D, rail 1 on CLK",
                     "toolchain": "tools/make_synthetic_batch.py", "rtl_commit": "none", "clock_mhz": None,
                     "notes": f"noise={a.noise} seed={a.seed}"},
        "conditions": {"temperature_c": None, "supply_voltage_v": None, "warmup_minutes": None, "notes": ""},
        "designs": designs, "devices": devices, "missing": [],
    }
    with open(os.path.join(batch, "metadata.json"), "w") as f:
        json.dump(meta, f, indent=2)
    entries = []
    for dirpath, _, filenames in os.walk(batch):
        for name in filenames:
            rel = os.path.relpath(os.path.join(dirpath, name), batch).replace(os.sep, "/")
            if rel != "SHA256SUMS":
                entries.append((rel, sha256(os.path.join(dirpath, name))))
    with open(os.path.join(batch, "SHA256SUMS"), "w") as f:
        f.writelines(f"{h}  {r}\n" for r, h in sorted(entries))
    print(f"[saved] {batch}")


if __name__ == "__main__":
    main()
