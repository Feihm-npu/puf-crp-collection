#!/usr/bin/env python3
"""Choose the arbiter and launch trim codes shared by every U200 placement.

Each arbiter has one 8-bit code for all placements. The codes only remove the
delay difference that the common layout adds, so they are chosen from the
average over placements, on random challenges drawn from a fixed seed.

The last step checks that every stage matters, and none too much. Edges that
disturb each other shrink the time difference between the rails at each stage.
The response then depends on the last stages only, which neither the ones
fraction nor the distance between placements shows. A launch skew that differs
between placements has the opposite effect: it adds to the first stage alone.
"""
import argparse
import json
import random
import subprocess
from pathlib import Path

import numpy as np

REPEATS = 11
SEED = 20261228
# Arbiter order in the trim word: byte 0 is the tap after stage 24.
ARBITERS = {
    "tap_24": {"byte": 0, "mode": 1, "tap": True},
    "tap_8": {"byte": 1, "mode": 2, "tap": True},
    "tap_4": {"byte": 2, "mode": 3, "tap": True},
    "final_k16": {"byte": 3, "mode": 4, "tap": False},
    "final_k64": {"byte": 4, "mode": 0, "tap": False},
}


def trim_word(codes, launch=0):
    value = launch << 40
    for name, code in codes.items():
        value |= code << (8 * ARBITERS[name]["byte"])
    return f"{value:011x}"


def sweep(args, mode, rows):
    """Measure (trim word, challenge) pairs and return final and tap ones counts."""
    digits = 4 if mode == 4 else 16
    text = "".join(f"{trim} {challenge:0{digits}x}\n" for trim, challenge in rows)
    done = subprocess.run([args.host, args.image, args.device, str(mode), "sweep"],
                          input=text, stdout=subprocess.PIPE, text=True, check=True)
    lines = done.stdout.splitlines()
    if len(lines) != len(rows):
        raise RuntimeError(f"mode {mode} returned {len(lines)} of {len(rows)} measurements")
    counts = np.array([line.split(",")[3:] for line in lines], dtype=np.int64)
    if counts.min() < 0 or counts.max() > REPEATS:
        raise ValueError("invalid repeat count")
    return counts[:, ::2], counts[:, 1::2]


def challenges(rng, mode, count):
    return [rng.getrandbits(16 if mode == 4 else 64) for _ in range(count)]


def majority_fractions(args, rng, name, codes, launch, count):
    """Majority-one fraction of one arbiter, per code and placement."""
    arbiter = ARBITERS[name]
    panel = challenges(rng, arbiter["mode"], count)
    rows = [(trim_word(dict.fromkeys(ARBITERS, code), launch), c) for code in codes for c in panel]
    final, tap = sweep(args, arbiter["mode"], rows)
    ones = (tap if arbiter["tap"] else final) > REPEATS // 2
    return ones.reshape(len(codes), count, -1).mean(axis=1)


def centre(args, rng, name, launch):
    """The code with the mean over placements closest to one half."""
    coarse = majority_fractions(args, rng, name, range(256), launch, 64).mean(axis=1)
    nearest = [int(code) for code in np.argsort(np.abs(coarse - 0.5), kind="stable")[:8]]
    fine = majority_fractions(args, rng, name, nearest, launch, 1024)
    best = int(np.argmin(np.abs(fine.mean(axis=1) - 0.5)))
    return nearest[best], fine[best], coarse


def launch_correlation(args, rng, codes, launches, count):
    """Mean correlation of the 16-stage response with the parity of the challenge.

    A launch skew passes through every stage, so it is the only delay whose
    sign follows the full parity.
    """
    panel = challenges(rng, 4, count)
    rows = [(trim_word(codes, launch), c) for launch in launches for c in panel]
    final, _ = sweep(args, 4, rows)
    response = np.where(final > REPEATS // 2, 1, -1).reshape(len(launches), count, -1)
    parity = np.array([1 - 2 * (c.bit_count() & 1) for c in panel])
    return (response * parity[None, :, None]).mean(axis=1).mean(axis=1)


def stage_influence(args, rng, trim, mode, stages, count):
    """Typical correlation of the response with the delay sign of each stage.

    A stage contributes with the sign given by the parity of its own select and
    all later ones. These signs are uncorrelated on random challenges, so the
    correlation is proportional to the delay that the stage adds.
    """
    panel = challenges(rng, mode, count)
    final, _ = sweep(args, mode, [(trim, c) for c in panel])
    response = np.where(final > REPEATS // 2, 1.0, -1.0)
    signs = np.array([[1.0 - 2 * (c >> s & 1) for s in range(stages)] for c in panel])
    signs = np.cumprod(signs[:, ::-1], axis=1)[:, ::-1]
    power = ((signs.T @ response / count) ** 2).mean(axis=1) - 1 / count
    return np.sqrt(np.maximum(power, 0))


def early_stage_share(influence):
    """Influence of the first quarter of the stages relative to the last quarter.

    Stage 0 also carries the launch skew and is left out.
    """
    quarter = len(influence) // 4
    return float(np.sqrt((influence[1:quarter] ** 2).mean() / (influence[-quarter:] ** 2).mean()))


def launch_influence(influence):
    """Influence of the launch skew and stage 0 relative to a typical later stage."""
    return float(influence[0] / np.sqrt((influence[1:] ** 2).mean()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new JSON file with the trim word")
    parser.add_argument("--device", default="0000:44:00.1")
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists")
    rng = random.Random(SEED)
    # The launch code comes first, because a launch skew widens the distribution
    # that the arbiter codes are centred on. It needs a rough 16-stage code.
    codes, record = dict.fromkeys(ARBITERS, 0), {}
    codes["final_k16"] = centre(args, rng, "final_k16", 0)[0]
    correlation = launch_correlation(args, rng, codes, range(16), 2048)
    launch = int(np.argmin(np.abs(correlation)))
    print(f"launch: code 0x{launch:x}, parity correlation {correlation[launch]:+.3f}, "
          f"equal codes {correlation[0]:+.3f}", flush=True)
    for name in ARBITERS:
        codes[name], ones, coarse = centre(args, rng, name, launch)
        record[name] = {
            "code": codes[name],
            "mean_majority_ones": float(ones.mean()),
            "placement_range": [float(ones.min()), float(ones.max())],
            "all_codes_mean_majority_ones": [round(float(x), 5) for x in coarse],
        }
        print(f"{name}: code 0x{codes[name]:02x}, mean ones {ones.mean():.1%}, "
              f"placements {ones.min():.1%} to {ones.max():.1%}; "
              f"all codes span {coarse.min():.1%} to {coarse.max():.1%}", flush=True)
    trim = trim_word(codes, launch)
    influence, shares, first = {}, {}, {}
    for name, mode, stages in (("apuf_k16", 4, 16), ("apuf_k64", 0, 64)):
        profile = stage_influence(args, rng, trim, mode, stages, 4096)
        influence[name] = [round(float(x), 4) for x in profile]
        shares[name] = round(early_stage_share(profile), 3)
        first[name] = round(launch_influence(profile), 3)
        print(f"{name}: the first quarter of the stages has {shares[name]:.0%} of the influence "
              f"of the last quarter, the launch and stage 0 have {first[name]:.2f} times that of a "
              "typical stage", flush=True)
    args.out.write_text(json.dumps({
        "trim": trim,
        "seed": SEED,
        "arbiters": record,
        "launch": {"code": launch, "parity_correlation": [round(float(x), 5) for x in correlation]},
        "early_stage_share": shares,
        "launch_influence": first,
        "stage_influence": influence,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"trim word {trim}")


if __name__ == "__main__":
    main()
