#!/usr/bin/env python3
"""Check on the card which stages, bits and signs every design uses.

The first part checks the arbiters. It delays one rail right before an arbiter
by far more than the stages can add. The output must then be 0 at every
placement if the upper rail is late, and 1 if the lower rail is late.

The second part checks the stages. Delaying one rail at the launch shifts the
final time difference by a fixed amount. Its sign is the parity of the crossed
stages between the launch and the arbiter, so the response correlates with the
product of the select signs of exactly these stages. Another arbiter position,
bit order or feedback stage gives no correlation. The wrong meaning of a select
or tap bit gives a negative one. This does not rest on knowing which rail the
launch codes delay: with 16 or 64 stages both meanings of a select bit give the
same parity, with the 5, 9 or 25 stages before a tap they give opposite ones.
"""
import argparse
import json
import random
from pathlib import Path

import numpy as np

from calibrate import ARBITERS, REPEATS, SEED, challenges, sweep, trim_word

# Launch codes that delay the upper or the lower rail, through pin 0 of its delay
# LUT and pin 3 of the other one. The two codes differ by 14 to 31 ps in the
# corners of the timing model. Pins 0 and 1 differ by more there but hardly on the
# card: their signals arrive together, which the model does not cover.
UPPER_LATE, LOWER_LATE = 0xc, 0x3
# Arbiter codes that delay the upper rail by 170 ps or the lower rail by 144 ps.
UPPER_BLOCKED, LOWER_BLOCKED = 0x82, 0x28
DESIGNS = {
    "apuf_k64": {"mode": 0, "stages": 64},
    "ff_24_40": {"mode": 1, "stages": 64, "tap": 24, "feedback": 40},
    "ff_8_12": {"mode": 2, "stages": 64, "tap": 8, "feedback": 12},
    "ff_4_8": {"mode": 3, "stages": 64, "tap": 4, "feedback": 8},
    "apuf_k16": {"mode": 4, "stages": 16},
}


def judge(name, correlation, expected):
    """The correlation must be clear at the expected stage and nowhere else."""
    others = np.delete(correlation, expected)
    found = float(correlation[expected])
    largest = int(np.argmax(np.abs(correlation)))
    ok = largest == expected and found > 0.05 and np.abs(others).max() < 0.25 * found
    print(f"{name}: correlation {found:+.3f} at stage {expected}, at most "
          f"{np.abs(others).max():.3f} at any other stage: {'ok' if ok else 'WRONG'}", flush=True)
    return {"expected_stage": expected, "strongest_stage": largest, "correlation": round(found, 4),
            "largest_elsewhere": round(float(np.abs(others).max()), 4), "ok": bool(ok)}


def orientation(args, rng, name):
    """Majority-one fractions of an arbiter with the upper and with the lower rail held back."""
    arbiter = ARBITERS[name]
    panel = challenges(rng, arbiter["mode"], 256)
    late = []
    for code in (UPPER_BLOCKED, LOWER_BLOCKED):
        final, tap = sweep(args, arbiter["mode"], [(trim_word({name: code}), c) for c in panel])
        late.append(float(((tap if arbiter["tap"] else final) > REPEATS // 2).mean()))
    ok = late[0] < 0.01 and late[1] > 0.99
    print(f"{name}: ones {late[0]:.1%} with the upper rail late, {late[1]:.1%} with the lower rail late: "
          f"{'ok' if ok else 'WRONG'}", flush=True)
    return {"ones_upper_late": round(late[0], 5), "ones_lower_late": round(late[1], 5), "ok": bool(ok)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--trim", type=Path, required=True, help="JSON file written by calibrate.py for this image")
    parser.add_argument("--out", type=Path, required=True, help="new JSON file with the results")
    parser.add_argument("--device", default="0000:44:00.1")
    parser.add_argument("--challenges", type=int, default=4096)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists")
    arbiters = int(json.loads(args.trim.read_text(encoding="utf-8"))["trim"], 16) & (1 << 40) - 1
    rng = random.Random(SEED + 1)
    arbiter_results = {name: orientation(args, rng, name) for name in ARBITERS}
    results = {}
    for name, design in DESIGNS.items():
        stages = design["stages"]
        panel = challenges(rng, design["mode"], args.challenges)
        rows = [(f"{launch << 40 | arbiters:011x}", c) for launch in (LOWER_LATE, UPPER_LATE) for c in panel]
        final, tap = sweep(args, design["mode"], rows)
        # Response signs, indexed by launch code, challenge and placement.
        final, tap = (np.where(x > REPEATS // 2, 1.0, -1.0).reshape(2, args.challenges, -1) for x in (final, tap))
        selects = np.array([[1.0 - 2 * (c >> s & 1) for s in range(stages)] for c in panel])
        parity = np.cumprod(selects, axis=1)
        results[name] = {}
        if "tap" in design:
            shift = (tap[0] - tap[1]).mean(axis=1) / 2
            results[name]["tap"] = judge(f"{name} tap after", parity.T @ shift / len(panel), design["tap"])
            # The tap bit replaces one select. Try every stage as the replaced one.
            shift = (tap[1] * final[1] - tap[0] * final[0]).mean(axis=1) / 2
            results[name]["feedback"] = judge(f"{name} tap bit drives",
                                              (selects * parity[:, -1:]).T @ shift / len(panel), design["feedback"])
        else:
            shift = (final[0] - final[1]).mean(axis=1) / 2
            results[name]["final"] = judge(f"{name} arbiter after", parity.T @ shift / len(panel), stages - 1)
    checks = [check["ok"] for design in results.values() for check in design.values()]
    checks += [check["ok"] for check in arbiter_results.values()]
    args.out.write_text(json.dumps({
        "method": " ".join(__doc__.split()),
        "launch_codes": {"upper_late": UPPER_LATE, "lower_late": LOWER_LATE},
        "challenges": args.challenges,
        "all_ok": all(checks),
        "arbiter_codes": {"upper_late": UPPER_BLOCKED, "lower_late": LOWER_BLOCKED},
        "arbiters": arbiter_results,
        "designs": results,
    }, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(0 if all(checks) else 1)


if __name__ == "__main__":
    main()
