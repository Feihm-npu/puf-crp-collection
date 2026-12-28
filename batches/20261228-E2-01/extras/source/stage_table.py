#!/usr/bin/env python3
"""Turn the output of stage_delays.tcl into path delays per stage and per arbiter, in ps.

A stage path runs from the output of the previous join LUT to the output of the
join LUT of this stage: net, gate, net, join. The arbiter table gives the path
from the last join LUT to the data or clock pin of the flip-flop for a trim word.
"""
import argparse
import csv
import json
from pathlib import Path

CORNERS = ("fast_min", "fast_max", "slow_min", "slow_max")
ARBITERS = (("tap after stage 24", 24), ("tap after stage 8", 8), ("tap after stage 4", 4),
            ("end of 16 stages", 15), ("end of 64 stages", 63))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("delays", type=Path)
    parser.add_argument("--trim", type=Path, required=True, help="JSON file written by calibrate.py")
    parser.add_argument("--out", type=Path, required=True, help="folder for stage_delays.tsv and arbiter_delays.tsv")
    args = parser.parse_args()
    positions = {}
    with args.delays.open(newline="", encoding="ascii") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            key = (row["kind"], row["from"], row["to"], row["pin"])
            positions.setdefault(int(row["position"]), {})[key] = tuple(int(row[c]) for c in CORNERS)
    first = min(positions)
    delays = positions[first]
    different = {p: sum(delays.get(k) != v for k, v in d.items()) + len(delays.keys() ^ d.keys())
                 for p, d in positions.items()}
    print(f"{len(delays)} delays at each of the positions {sorted(positions)}, "
          f"differences from position {first}: {[different[p] for p in sorted(positions)]}")
    if any(different.values()):
        raise SystemExit("the positions have different delays")

    def path(steps):
        """Sum over (driver, cell, pin) steps of the net delay and the LUT delay of that pin."""
        parts = [delays["net", source, cell, pin] for source, cell, pin in steps]
        parts += [delays["lut", cell, cell, pin] for _, cell, pin in steps if ("lut", cell, cell, pin) in delays]
        return tuple(map(sum, zip(*parts)))

    args.out.mkdir(parents=True, exist_ok=True)
    largest = {"straight": 0, "cross": 0}
    with (args.out / "stage_delays.tsv").open("w", encoding="ascii") as out:
        out.write("stage\tselect\trail_in\trail_out\t" + "\t".join(c + "_ps" for c in CORNERS) + "\n")
        for stage in range(64):
            for select, gate in enumerate(("straight", "cross")):
                pair = []
                for rail, other in (("upper", "lower"), ("lower", "upper")):
                    source = f"stage[{stage - 1}].{rail}_join" if stage else f"launch_{rail}_trim/delay_lut"
                    target = other if select else rail
                    cell, join = f"stage[{stage}].{rail}_{gate}", f"stage[{stage}].{target}_join"
                    total = path([(source, cell, "I0"), (cell, join, "I1" if select else "I0")])
                    pair.append(total)
                    out.write(f"{stage}\t{select}\t{rail}\t{target}\t" + "\t".join(map(str, total)) + "\n")
                largest[gate] = max(largest[gate], *(abs(a - b) for a, b in zip(*pair)))
    print("largest delay difference between the rails in one stage, any corner: "
          f"straight {largest['straight']} ps, cross {largest['cross']} ps")
    word = int(json.loads(args.trim.read_text(encoding="utf-8"))["trim"], 16)
    with (args.out / "arbiter_delays.tsv").open("w", encoding="ascii") as out:
        out.write("arbiter\trail\tpin\ttrim_codes\t" + "\t".join(c + "_ps" for c in CORNERS) + "\n")
        for a, (name, stage) in enumerate(ARBITERS):
            for rail, pin, shift in (("upper", "D", 0), ("lower", "C", 4)):
                codes = [word >> (8 * a + shift + 2 * t) & 3 for t in (0, 1)]
                base = f"arbiters[{a}].arbiter"
                chain = [f"stage[{stage}].{rail}_join", f"{base}/{rail}_buffer",
                         *(f"{base}/trims[{t}].{rail}_trim/delay_lut" for t in (0, 1)), f"{base}/arbiter"]
                pins = ["I0", *(f"I{c}" for c in codes), pin]
                total = path(list(zip(chain, chain[1:], pins)))
                out.write(f"{name}\t{rail}\t{pin}\t{codes[0]},{codes[1]}\t" + "\t".join(map(str, total)) + "\n")


if __name__ == "__main__":
    main()
