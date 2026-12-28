#!/usr/bin/env python3
"""Collect prescribed challenge files on an Alveo U200."""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODES = {"apuf_k64": 0, "ff_24_40": 1, "ff_8_12": 2, "ff_4_8": 3, "apuf_k16": 4}
REPEATS = 11
PILOT_ROWS = 256
# Full batches need placements that behave as different devices. Unrelated
# responses differ in about half of the challenges.
MIN_PILOT_DISTANCE = 0.35
# A placement that nearly always gives the same answer carries little information.
PILOT_ONES_RANGE = (0.05, 0.95)
# Early stages must matter about as much as late ones, see calibrate.py.
MIN_EARLY_STAGE_SHARE = 0.7
# The launch must not decide the response either.
MAX_LAUNCH_INFLUENCE = 2.0
# Two placements that answer alike are not two devices.
MAX_PILOT_CORRELATION = 0.8
RACE_NETS = 417
SHELL = "xilinx_u200_xdma_201830_2"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def xrt_report(args, path, *reports):
    command = [args.xrt_smi, "examine", "-d", args.device, "-r", *reports,
               "-f", "JSON", "-o", path]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, timeout=30)
    report = json.loads(path.read_text(encoding="utf-8"))
    devices = report["devices"]
    if len(devices) != 1 or devices[0]["device_id"] != args.device:
        raise RuntimeError("XRT reported an unexpected device")
    return devices[0]


def telemetry(args, path):
    return xrt_report(args, path, "thermal", "electrical")


def fpga_temperature(report):
    return float(next(s["temp_C"] for s in report["thermals"]
                      if s["location_id"] == "fpga0" and s["is_present"] == "true"))


def warmup_observation(report_path, device):
    report = json.loads(report_path.read_text(encoding="utf-8"))
    devices = report["devices"]
    if len(devices) != 1 or devices[0]["device_id"] != device:
        raise RuntimeError("warmup report refers to a different U200")
    if not any(sensor["location_id"] == "fpga0" and sensor["is_present"] == "true"
               for sensor in devices[0]["thermals"]):
        raise RuntimeError("warmup report has no live FPGA temperature reading")
    timestamp = report["schema_version"]["creation_date"]
    observed = dt.datetime.strptime(timestamp, "%a %b %d %H:%M:%S %Y GMT")
    elapsed = (dt.datetime.now(dt.timezone.utc) - observed.replace(tzinfo=dt.timezone.utc)).total_seconds()
    if elapsed < 0:
        raise RuntimeError("warmup report is dated in the future")
    return time.monotonic() - elapsed


def challenge_rows(design, limit):
    path = ROOT / design["challenge_file"]
    if digest(path) != design["challenge_file_sha256"]:
        raise ValueError(f"challenge digest mismatch for {path}")
    with gzip.open(path, "rt", newline="", encoding="ascii") as stream:
        rows = list(itertools.islice(csv.DictReader(stream), limit))
    for index, row in enumerate(rows):
        if int(row["challenge_index"]) != index:
            raise ValueError(f"challenge indices are out of order in {path}")
    return [row["challenge_hex"] for row in rows]


def capture(args, design, work, output=None):
    name = design["design_id"]
    panel = challenge_rows(design, PILOT_ROWS if output is None else None)
    ff = design["type"] == "ff"
    started = utc_now()
    with tempfile.TemporaryFile(mode="w+t", encoding="ascii") as source:
        source.writelines(challenge + "\n" for challenge in panel)
        source.seek(0)
        with subprocess.Popen(
            [args.host, args.image, args.device, str(MODES[name]), args.trim["trim"]],
            stdin=source, stdout=subprocess.PIPE, text=True, encoding="ascii",
        ) as process, ExitStack() as files:
            writers = []
            if output is not None:
                folder = output / name
                folder.mkdir(parents=True)
                header = ["challenge_index", "challenge_hex", "ones", "repeats"]
                if ff:
                    header.append("tap_ones")
                for position in range(args.placements):
                    path = folder / f"U200-P{position:02d}.csv.gz"
                    stream = files.enter_context(gzip.open(path, "wt", newline="", encoding="ascii"))
                    writer = csv.writer(stream, lineterminator="\n")
                    writer.writerow(header)
                    writers.append(writer)

            pairs = list(itertools.combinations(range(args.placements), 2))
            majority_ones = [0] * args.placements
            tap_majority_ones = [0] * args.placements
            disagreeing_reads = [0] * args.placements
            responses = bytearray()
            retried = 0
            count = 0
            try:
                for index, row in enumerate(csv.reader(process.stdout)):
                    if (index >= len(panel) or len(row) != 3 + 2 * args.placements
                            or row[:2] != [str(index), panel[index]] or row[2] not in {"0", "1"}):
                        raise ValueError(f"collector output does not match challenge {index}")
                    values = list(map(int, row[3:]))
                    if not all(0 <= value <= REPEATS for value in values):
                        raise ValueError(f"invalid FPGA repeat count at challenge {index}")
                    majority = [ones > REPEATS // 2 for ones in values[::2]]
                    for p, (ones, tap) in enumerate(zip(values[::2], values[1::2])):
                        majority_ones[p] += majority[p]
                        tap_majority_ones[p] += tap > REPEATS // 2
                        disagreeing_reads[p] += min(ones, REPEATS - ones)
                        if writers:
                            output_row = [index, panel[index], ones, REPEATS]
                            writers[p].writerow(output_row + ([tap] if ff else []))
                    responses.extend(majority)
                    retried += int(row[2])
                    count += 1
            except BaseException:
                process.kill()
                raise
            if process.wait() or count != len(panel) or count == 0:
                raise RuntimeError(f"{name} captured {count}/{len(panel)} complete challenges")

    signs = 2.0 * np.frombuffer(responses, dtype=np.uint8).reshape(count, -1) - 1
    distances = (count - signs.T @ signs) / (2 * count)
    centred = signs - signs.mean(axis=0)
    centred /= np.maximum(np.sqrt((centred ** 2).sum(axis=0)), 1e-9)
    correlations = np.triu(centred.T @ centred, 1)
    first, second = np.unravel_index(np.argmax(correlations), correlations.shape)
    report = {
        "design_id": name,
        "started_utc": started,
        "finished_utc": utc_now(),
        "challenges": count,
        "repeats": REPEATS,
        "retried_challenges": retried,
        "trim": args.trim["trim"],
        "majority_ones_fraction": [ones / count for ones in majority_ones],
        "reliability": [1 - errors / (count * REPEATS) for errors in disagreeing_reads],
        "most_similar_pair": {"placements": f"P{first:02d}/P{second:02d}",
                              "correlation": float(correlations[first, second])},
        "placement_pair_hamming_distance": {
            f"P{a:02d}/P{b:02d}": float(distances[a, b]) for a, b in pairs
        },
    }
    if ff:
        report["tap_majority_ones_fraction"] = [ones / count for ones in tap_majority_ones]
    write_json(work / f"{name}.json", report)
    return report


def load_layout(path):
    with path.open(newline="", encoding="ascii") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    by_position = {}
    for row in rows:
        by_position.setdefault(int(row["position"]), []).append(row)
    count = len(by_position)
    if count < 4 or count > 64 or count % 4 or sorted(by_position) != list(range(count)):
        raise ValueError("invalid position inventory in route report")
    sites = []
    for placement in range(count):
        local = by_position[placement]
        if len(local) != RACE_NETS or any(row["fixed"] != "1" for row in local):
            raise ValueError(f"position {placement} lacks {RACE_NETS} fixed race routes")
        start = next(row["loc"] for row in local if row["cell"] == "launch_upper_trim/delay_lut")
        end = next(row["loc"] for row in local if row["cell"] == "stage[63].lower_join")
        sites.append(f"{start}:{end}")
    if len(set(sites)) != count:
        raise ValueError("duplicate race placements")
    return sites


def complete_batch(args, run, experiment, meta, sites, warmup):
    scratch = run / f".{experiment}"
    extras = scratch / "extras"
    extras.mkdir(parents=True)
    start = telemetry(args, extras / "telemetry-before.json")
    warmup = (time.monotonic() - warmup) / 60
    for design in meta["designs"]:
        print(f"Collecting {experiment} {design['design_id']}", flush=True)
        capture(args, design, extras, scratch / "data")
    end = telemetry(args, extras / "telemetry-after.json")
    shutil.copytree(Path(__file__).parent, extras / "source",
                    ignore=shutil.ignore_patterns("build", "__pycache__", ".gitignore"))
    for filename in ("puf_placement_routes.tsv", "puf_route_status.rpt",
                     "puf_feedback_timing.tsv", "puf_timing_summary.rpt", "puf_race_delays.tsv",
                     "puf_feedback_stage_8.rpt", "puf_feedback_stage_12.rpt", "puf_feedback_stage_40.rpt"):
        shutil.copyfile(args.routes.parent / filename, extras / filename)
    write_json(extras / "trim.json", args.trim)
    stage_delays = args.routes.with_name("puf_stage_delays.tsv")
    if stage_delays.exists():
        subprocess.run([sys.executable, Path(__file__).with_name("stage_table.py"), stage_delays,
                        "--trim", extras / "trim.json", "--out", extras / "sta"], check=True)
    shutil.copytree(run / "pilot", extras / "pilot")
    date = utc_now()[:10]
    batch_id = f"{date.replace('-', '')}-{experiment}-{args.sequence:02d}"
    meta.update(batch_id=batch_id, date_measured=date)
    meta["hardware"].update(
        board_id="U200", fpga_part="xcu200-fsgd2104-2-e", board_model="Xilinx Alveo U200",
        toolchain="Vivado and Vitis 2020.2, XRT 2.19.194",
        rtl_commit="RTL source SHA-256 " + hashlib.sha256(b"".join(
            path.read_bytes() for path in sorted((extras / "source").glob("*.sv"))
        )).hexdigest(),
        clock_mhz=100,
        arbiter_circuit=(
            "D flip-flop arbiter, rail 0 (upper) on D, rail 1 (lower) on CLK, output 1 when rail 0 "
            "arrives first. The tap and final arbiters use the same cells and relative routes. Each rail "
            "passes one buffer LUT and two LUT6 delay selectors before the flip-flop. Their static codes "
            "offset the fixed delay difference between the D and CLK pins and are the same at all placements."
        ),
        notes=(
            "Each stage has six LUT2 cells in two CLEL_R slices of one column. A rail passes a straight or a "
            "cross gate, chosen by the select, and then the OR LUT of its new rail, so only one input of each "
            "LUT changes during a race. The lower rail is the upper rail moved up by three rows, so the "
            "straight paths have the same cells, pins and relative routes. Both rails skip two rows before "
            "stages 27 and 56 to cross a clock row together. All race nets use FIXED_ROUTE with identical "
            "relative routes at every placement. One launch register starts both rails. "
            f"Trim word {args.trim['trim']} was chosen from the mean over placements on random challenges, "
            "see extras/trim.json. "
            "All modes share the physical chain. The 16-stage mode reads the arbiter after stage 15. "
            "FF uses two launches: the first captures the tap, then the controller replaces the "
            "driven stage select with the registered value before the second launch. "
            f"Hardware ID 0x50554605. Timing register 0x00100b{len(sites):02x} encodes "
            f"16 settling cycles, 11 repeats and {len(sites)} placements."
        ),
    )
    rails = start["electrical"]["power_rails"]
    voltage = next(float(rail["voltage"]["volts"]) for rail in rails if rail["id"] == "vccint")
    temperatures = [fpga_temperature(start), fpga_temperature(end)]
    meta["conditions"].update(
        temperature_c=sum(temperatures) / 2, supply_voltage_v=voltage, warmup_minutes=round(warmup, 1),
        notes=(
            f"temperature_c is the FPGA die temperature, {temperatures[0]:g} degC before and "
            f"{temperatures[1]:g} degC after the capture in the XRT telemetry. The card stood at room "
            "temperature, which was not measured. supply_voltage_v is VCCINT. Each placement's 11 repeats "
            "are consecutive within each challenge. Timestamps use host UTC."
        ),
    )
    meta["devices"] = [
        dict(device_id=f"U200-P{p:02d}", board_id="U200", placement=site, notes="")
        for p, site in enumerate(sites)
    ]
    if experiment == "E1":
        timing = args.routes.with_name("puf_feedback_timing.tsv")
        with timing.open(newline="", encoding="ascii") as stream:
            slack = {int(row["stage"]): row["worst_slack_ns"]
                     for row in csv.DictReader(stream, delimiter="\t")}
        for design in meta["designs"]:
            if design["type"] == "ff":
                value = slack[design["ff_stage"]]
                design.update(tap_output_observed=True, tap_settling_checked=bool(value),
                              tap_settling_slack_ns=float(value) if value else None,
                              notes="STA slack is for the registered feedback segment with a 40 ns budget.")
    write_json(scratch / "metadata.json", meta)
    write_json(extras / "provenance.json", {
        "device": args.device, "shell": SHELL, "image_sha256": digest(args.image),
        "collector_sha256": digest(args.host),
        "warmup_basis": "previous telemetry" if args.warmup_report else "image load",
    })
    (scratch / "README.md").write_text(
        f"# {batch_id} Alveo U200\n\n"
        f"Measured {len(sites)} placements on one board with 11 repetitions per challenge. "
        "The CSV rows follow the specified challenge files in order. "
        "See the statistics and model checks in `extras/summary.json`, and the pilot, trim codes, placement "
        "routes, timing, telemetry and acquisition source in `extras/`.\n",
        encoding="utf-8",
    )
    destination = ROOT / "batches" / batch_id
    if destination.exists():
        raise FileExistsError(destination)
    staged = scratch.rename(run / batch_id)
    subprocess.run([sys.executable, Path(__file__).with_name("check_batch.py"), staged], check=True)
    subprocess.run([sys.executable, ROOT / "tools/make_manifest.py", staged], check=True)
    subprocess.run([sys.executable, ROOT / "tools/validate.py", staged], check=True)
    staged.rename(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--routes", type=Path, required=True)
    parser.add_argument("--trim", type=Path, required=True, help="JSON file written by calibrate.py for this image")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--device", default="0000:44:00.1")
    parser.add_argument("--xrt-smi", default="/opt/xilinx/xrt/bin/xrt-smi")
    parser.add_argument("--full", action="store_true", help="collect full panels after the hardware pilot")
    parser.add_argument("--experiment", choices=("E1", "E2", "both"), default="both")
    parser.add_argument("--sequence", type=int, default=1)
    parser.add_argument("--warmup-report", type=Path,
                        help="earlier XRT thermal report from the same continuously powered card")
    args = parser.parse_args()
    if not 1 <= args.sequence <= 99:
        parser.error("--sequence must be between 1 and 99")
    trim_file = args.trim
    args.trim = json.loads(trim_file.read_text(encoding="utf-8"))
    if not re.fullmatch(r"[0-9a-f]{11}", args.trim["trim"]):
        parser.error("the trim file has no 11-digit trim word")
    sites = load_layout(args.routes)
    args.placements = len(sites)
    args.out.mkdir(parents=True, exist_ok=False)
    pilot = args.out / "pilot"
    pilot.mkdir()
    device = xrt_report(args, pilot / "platform.json", "platform", "dynamic-regions")
    if device["platforms"][0]["static_region"]["vbnv"] != SHELL:
        raise RuntimeError("U200 shell does not match the image platform")
    scheduler = Path("/sys/bus/pci/devices", device["device_id"], "kdsstat").read_text()
    if not re.search(r"^contexts:[ \t]+0[ \t]*$", scheduler, re.MULTILINE):
        raise RuntimeError("U200 scheduler did not report zero hardware contexts")
    if args.warmup_report:
        warmup = warmup_observation(args.warmup_report, args.device)
        shutil.copyfile(args.warmup_report, pilot / "warmup.json")
    else:
        warmup = None
    subprocess.run([args.host, args.image, args.device, "load"], check=True, timeout=120)
    if warmup is None:
        warmup = time.monotonic()
    telemetry(args, pilot / "loaded.json")
    remaining = max(0, 600 - (time.monotonic() - warmup))
    if remaining:
        print(f"U200 image loaded. Waiting {remaining:.0f} seconds for warmup.", flush=True)
        time.sleep(remaining)
    telemetry(args, pilot / "before.json")
    conventions = pilot / "conventions.json"
    subprocess.run([sys.executable, Path(__file__).with_name("conventions.py"), "--host", args.host,
                    "--image", args.image, "--trim", trim_file, "--out", conventions,
                    "--device", args.device], timeout=300)
    conventions = json.loads(conventions.read_text(encoding="utf-8"))["all_ok"]
    templates = {}
    experiments = ("E1", "E2") if args.experiment == "both" else (args.experiment,)
    for experiment in experiments:
        meta = json.loads((ROOT / f"docs/metadata_template_{experiment}.json").read_text())
        templates[experiment] = meta
        folder = pilot / experiment
        folder.mkdir()
        for design in meta["designs"]:
            design["conventions_confirmed_against_rtl"] = conventions
            report = capture(args, design, folder)
            ones = report["majority_ones_fraction"]
            distances = list(report["placement_pair_hamming_distance"].values())
            print(f"{experiment} {design['design_id']}: ones {min(ones):.1%}–{max(ones):.1%}, "
                  f"mean pairwise Hamming distance {np.mean(distances):.1%}, "
                  f"minimum {min(distances):.1%}, reliability {np.mean(report['reliability']):.2%}", flush=True)
    telemetry(args, pilot / "after.json")
    if args.full:
        if not conventions:
            raise RuntimeError("the card does not follow the stated stage, bit and arbiter conventions")
        weakest = min(args.trim["early_stage_share"].values())
        if weakest < MIN_EARLY_STAGE_SHARE:
            raise RuntimeError(f"the first stages have only {weakest:.0%} of the influence of the last ones")
        strongest = max(args.trim["launch_influence"].values())
        if strongest > MAX_LAUNCH_INFLUENCE:
            raise RuntimeError(f"the launch has {strongest:.1f} times the influence of a typical stage")
        for experiment, meta in templates.items():
            for design in meta["designs"]:
                report = json.loads((pilot / experiment / f"{design['design_id']}.json").read_text())
                distances = list(report["placement_pair_hamming_distance"].values())
                ones = report["majority_ones_fraction"]
                if min(ones) < PILOT_ONES_RANGE[0] or max(ones) > PILOT_ONES_RANGE[1]:
                    raise RuntimeError(f"pilot has nearly constant placements in {design['design_id']}: "
                                       f"ones {min(ones):.1%} to {max(ones):.1%}")
                pair = report["most_similar_pair"]
                if pair["correlation"] > MAX_PILOT_CORRELATION:
                    raise RuntimeError(f"pilot responses of {pair['placements']} are nearly the same in "
                                       f"{design['design_id']}: correlation {pair['correlation']:.2f}")
                if np.mean(distances) < MIN_PILOT_DISTANCE:
                    raise RuntimeError(f"pilot placements are too similar in {design['design_id']}: "
                                       f"mean Hamming distance {np.mean(distances):.1%}")
        for experiment, meta in templates.items():
            complete_batch(args, args.out, experiment, meta, sites, warmup)


if __name__ == "__main__":
    main()
