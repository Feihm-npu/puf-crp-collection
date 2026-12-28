#!/usr/bin/env python3
"""Statistics and model checks of a finished batch, from its data files only.

The additive delay model of an arbiter PUF is fitted to every placement of the
APUF designs and tested on challenges that the fit has not seen. The FF designs
are predicted without a new fit, from the model of `apuf_k64` at the same
placement and the recorded tap bits. The same is done with deliberately wrong
conventions, which must agree much less often.

In an FF design the tap bit is the sign of the delay that stages 0 to a have
added. Applied to stage b, it turns their contribution into its absolute value,
with a sign that depends on the later challenge bits only. All placements share
this sign, so even ideal FF placements differ in fewer responses than APUF
placements. `folded_sign_correlation` is the measured correlation of the
responses with it.
"""
import argparse
import csv
import gzip
import json
import os
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TRAINING = 8000


def read_counts(path):
    with gzip.open(path, "rt", encoding="ascii") as stream:
        tap = "tap_ones" in stream.readline()
        table = np.loadtxt(stream, delimiter=",", usecols=(2, 4) if tap else (2,), dtype=np.uint8, ndmin=2)
    return table[:, 0], table[:, 1] if tap else None


def read_challenges(path, stages):
    with gzip.open(ROOT / path, "rt", encoding="ascii") as stream:
        values = np.array([int(row[1], 16) for row in list(csv.reader(stream))[1:]], dtype=np.uint64)
    return ((values[:, None] >> np.arange(stages, dtype=np.uint64)) & np.uint64(1)).astype(np.int8)


def features(selects):
    """Sign with which the delay added before each stage reaches the arbiter, and a constant."""
    signs = np.cumprod((1.0 - 2 * selects)[:, ::-1], axis=1)[:, ::-1]
    return np.hstack([signs, np.ones((len(signs), 1))])


def fit(x, ones, repeats):
    """Logistic regression on repeat counts by Newton steps with a small ridge."""
    weights = np.zeros(x.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-np.clip(x @ weights, -30, 30)))
        gradient = x.T @ (ones - repeats * p) - 1e-2 * weights
        curvature = (x * (repeats * p * (1 - p) + 1e-9)[:, None]).T @ x + 1e-2 * np.eye(len(weights))
        step = np.linalg.solve(curvature, gradient)
        weights += step * min(1, 5 / np.abs(step).max())
        if np.abs(step).max() < 1e-4:
            break
    return weights


def held_out(x, ones, repeats):
    """Share of unseen challenges whose majority response the fitted model gives."""
    weights = fit(x[:TRAINING], ones[:TRAINING].astype(float), repeats)
    return float(((x[TRAINING:] @ weights > 0) == (ones[TRAINING:] > repeats // 2)).mean()), weights


def agreement(x, weights, response):
    return float(((x @ weights > 0) == response).mean())


def moved(selects, tap, stage):
    """Selects of an FF design with the tap bit in the given stage."""
    selects = selects.copy()
    selects[:, stage] = tap
    return selects


def placement(job):
    """All model checks of one placement. Returns {design: {check: value}} and the weights."""
    folder, designs, device, repeats = job
    result, weights, chain = {}, {}, None
    data = {d["design_id"]: read_counts(folder / "data" / d["design_id"] / f"{device}.csv.gz") for d in designs}
    for d in designs:
        if d["type"] != "apuf":
            continue
        name, c, ones = d["design_id"], SELECTS[d["design_id"]], data[d["design_id"]][0]
        right, weights[name] = held_out(features(c), ones, repeats)
        result[name] = {
            "model": right,
            "wrong: bit order reversed": held_out(features(c[:, ::-1]), ones, repeats)[0],
            "wrong: bits one stage early": held_out(features(np.roll(c, -1, axis=1)), ones, repeats)[0],
            "wrong: bits one stage late": held_out(features(np.roll(c, 1, axis=1)), ones, repeats)[0],
        }
        if name == "apuf_k64":
            chain = weights[name]
    for d in designs:
        if d["type"] != "ff":
            continue
        name, a, b = d["design_id"], d["tap_after_stage"], d["ff_stage"]
        c, (ones, tap) = SELECTS[name], data[name]
        response, tap_bit = ones > repeats // 2, (tap > repeats // 2).astype(np.int8)
        result[name] = {
            "model": agreement(features(moved(c, tap_bit, b)), chain, response),
            "wrong: external bit used": agreement(features(c), chain, response),
            "wrong: tap bit inverted": agreement(features(moved(c, 1 - tap_bit, b)), chain, response),
            "wrong: tap bit one stage early": agreement(features(moved(c, tap_bit, b - 1)), chain, response),
            "wrong: tap bit one stage late": agreement(features(moved(c, tap_bit, b + 1)), chain, response),
            "tap model": held_out(features(c[:, :a + 1]), tap, repeats)[0],
            "tap wrong: one stage early": held_out(features(c[:, :a]), tap, repeats)[0],
            "tap wrong: one stage late": held_out(features(c[:, :a + 2]), tap, repeats)[0],
        }
    return device, result, weights, data


SELECTS = {}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--out", type=Path, help="default: extras/summary.json of the batch")
    args = parser.parse_args()
    meta = json.loads((args.batch / "metadata.json").read_text(encoding="utf-8"))
    designs, repeats = meta["designs"], meta["repeats"]
    devices = [d["device_id"] for d in meta["devices"]]
    for d in designs:
        SELECTS[d["design_id"]] = read_challenges(d["challenge_file"], d["k"])
    with Pool(min(12, os.cpu_count() or 1)) as pool:
        results = pool.map(placement, [(args.batch, designs, device, repeats) for device in devices], chunksize=1)
    counts = {d["design_id"]: np.stack([data[d["design_id"]][0] for _, _, _, data in results], axis=1)
              for d in designs}
    summary = {}
    for d in designs:
        name = d["design_id"]
        ones = counts[name]
        majority = ones > repeats // 2
        share = majority.mean(axis=0)
        reliability = np.maximum(ones, repeats - ones).mean(axis=0) / repeats
        signs = 2.0 * majority - 1
        pairs = np.triu_indices(len(devices), 1)
        distances = ((len(signs) - signs.T @ signs) / (2 * len(signs)))[pairs]
        centred = signs - signs.mean(axis=0)
        centred /= np.maximum(np.sqrt((centred ** 2).sum(axis=0)), 1e-9)
        correlations = (centred.T @ centred)[pairs]
        closest = int(np.argmax(correlations))
        entry = summary[name] = {
            "placements": len(devices), "challenges": len(ones), "repeats": repeats,
            "ones": {"min": share.min(), "mean": share.mean(), "max": share.max(),
                     "by_placement": [round(float(x), 4) for x in share]},
            "reliability": {"min": reliability.min(), "mean": reliability.mean()},
            "hamming_distance": {"mean": distances.mean(), "min": distances.min(), "max": distances.max()},
            "most_similar_pair": {"devices": [devices[pairs[0][closest]], devices[pairs[1][closest]]],
                                  "correlation": correlations[closest], "hamming_distance": distances[closest]},
        }
        if d["type"] == "ff":
            tap = np.stack([data[name][1] for _, _, _, data in results], axis=1) > repeats // 2
            entry["tap_ones"] = {"min": tap.mean(axis=0).min(), "max": tap.mean(axis=0).max(),
                                 "by_placement": [round(float(x), 4) for x in tap.mean(axis=0)]}
            entry["differs_from_apuf_k64"] = (majority != (counts["apuf_k64"] > repeats // 2)).mean()
            later = [j for j in range(d["tap_after_stage"] + 1, d["k"]) if j != d["ff_stage"]]
            folded = -np.prod(1.0 - 2 * SELECTS[name][:, later], axis=1) @ signs / len(signs)
            entry["folded_sign_correlation"] = {"min": folded.min(), "mean": folded.mean(), "max": folded.max()}
        else:
            quarter = d["k"] // 4
            weight = np.array([w[name] for _, _, w, _ in results])
            weight = weight - weight.mean(axis=0)
            spread = np.sqrt((weight ** 2).mean(axis=0))
            entry["stage_weight_spread"] = [round(float(x), 3) for x in spread]
            entry["launch_to_stage_spread"] = spread[0] / np.sqrt((spread[1:d["k"]] ** 2).mean())
            entry["early_to_late_spread"] = np.sqrt((spread[1:quarter] ** 2).mean()
                                                    / (spread[d["k"] - quarter + 1:d["k"]] ** 2).mean())
        entry["agreement"] = {
            check: {"mean": np.mean([r[name][check] for _, r, _, _ in results]),
                    "min": np.min([r[name][check] for _, r, _, _ in results]),
                    "max": np.max([r[name][check] for _, r, _, _ in results])}
            for check in results[0][1][name]
        }
        print(f"{name}: ones {share.min():.1%} to {share.max():.1%}, Hamming distance {distances.mean():.1%} "
              f"({distances.min():.1%} to {distances.max():.1%}), reliability {reliability.mean():.2%} "
              f"(lowest {reliability.min():.2%})")
        print(f"    most similar placements {' and '.join(entry['most_similar_pair']['devices'])}: "
              f"correlation {correlations[closest]:.2f}, Hamming distance {distances[closest]:.1%}")
        for check, value in entry["agreement"].items():
            print(f"    {check}: {value['mean']:.1%} ({value['min']:.1%} to {value['max']:.1%})")
        if "early_to_late_spread" in entry:
            print(f"    weight spread of the first quarter of the stages against the last: {entry['early_to_late_spread']:.2f}, "
                  f"of the launch and stage 0 against a later stage: {entry['launch_to_stage_spread']:.2f}")
        if "tap_ones" in entry:
            print(f"    tap ones {entry['tap_ones']['min']:.1%} to {entry['tap_ones']['max']:.1%}, "
                  f"differs from apuf_k64 in {entry['differs_from_apuf_k64']:.1%}, "
                  f"correlation with the folded sign {entry['folded_sign_correlation']['mean']:.2f}")
    out = args.out or args.batch / "extras/summary.json"
    out.write_text(json.dumps(summary, indent=2, default=lambda x: round(float(x), 5)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
