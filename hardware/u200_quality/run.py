#!/usr/bin/env python3
"""Collect on-board aggregate counts from the U200 quality image."""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


POSITIONS = 16
REPEATS = 11
SHELL = "xilinx_u200_xdma_201830_2"
XRT_SMI = "/opt/xilinx/xrt/bin/xrt-smi"
TILE = re.compile(r"_X(\d+)Y(\d+)/")
PAIR_IDS = list(combinations(range(POSITIONS), 2))


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_json(path, value):
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def xrt_report(device, *reports):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "xrt.json"
        cmd = [XRT_SMI, "examine", "-d", device, "-f", "JSON", "-o", str(path)]
        for report in reports:
            cmd.extend(("-r", report))
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=30)
        data = json.loads(path.read_text(encoding="utf-8"))
    if len(data["devices"]) != 1 or data["devices"][0]["device_id"] != device:
        raise RuntimeError("XRT reported an unexpected device")
    return data["devices"][0]


def telemetry(device):
    try:
        return xrt_report(device, "thermal", "electrical")
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        return {"error": str(error), "time": timestamp()}


def warmup_observation(path, device):
    report = json.loads(path.read_text(encoding="utf-8"))
    if len(report["devices"]) != 1 or report["devices"][0]["device_id"] != device:
        raise RuntimeError("warmup observation refers to a different U200")
    if not any(sensor["location_id"] == "fpga0" and sensor["is_present"] == "true"
               for sensor in report["devices"][0]["thermals"]):
        raise RuntimeError("warmup observation has no FPGA temperature reading")
    observed = datetime.strptime(report["schema_version"]["creation_date"],
                                 "%a %b %d %H:%M:%S %Y GMT").replace(tzinfo=timezone.utc)
    elapsed = (datetime.now(timezone.utc) - observed).total_seconds()
    if elapsed < 0:
        raise RuntimeError("warmup observation is dated in the future")
    return elapsed


def route_signature(route):
    pips = route.split()
    tiles = [TILE.search(pip) for pip in pips]
    if not pips or any(tile is None for tile in tiles):
        return None
    x0 = min(int(tile[1]) for tile in tiles)
    y0 = min(int(tile[2]) for tile in tiles)
    return tuple(sorted(
        TILE.sub(f"_X{int(tile[1])-x0}Y{int(tile[2])-y0}/", pip)
        for tile, pip in zip(tiles, pips)
    ))


def audit_routes(path):
    footprints = [{} for _ in range(POSITIONS)]
    with path.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            position = int(row["position"])
            key = (int(row["stage"]), row["role"])
            if not 0 <= position < POSITIONS or key in footprints[position]:
                raise RuntimeError("route report contains invalid or duplicate cells")
            footprints[position][key] = row
    expected = {(s, role) for s in range(64) for role in ("upper", "lower")}
    expected |= {(21, "tap_arbiter"), (63, "final_arbiter")}
    if any(footprint.keys() != expected for footprint in footprints):
        raise RuntimeError("route report does not cover all 16 hardware positions")
    # Compare routed inter-stage nets. Arbiter Q nets go to the controller and
    # the stage-63 track nets also feed the pulse arrival/discharge monitors.
    race_nets = expected - {(21, "tap_arbiter"), (63, "final_arbiter"),
                            (63, "upper"), (63, "lower")}
    signatures = [{key: route_signature(footprint[key]["route"]) for key in race_nets}
                  for footprint in footprints]
    complete = {tuple(sorted(signature.items())) for signature in signatures
                if None not in signature.values()}
    comparable = sum(None not in signature.values() for signature in signatures)
    comparison = ("matched" if len(complete) == 1 else "different") if comparable == POSITIONS else "unavailable"
    return {
        "interstage_pip_comparison": comparison,
        "positions_with_complete_routes": comparable,
        "distinct_interstage_routes": len(complete),
        "positions": [
            {"placement_id": f"U200-P{p:02}", "first_stage_site": footprint[0, "upper"]["loc"],
             "last_stage_site": footprint[63, "upper"]["loc"]}
            for p, footprint in enumerate(footprints)
        ],
    }


def check_counts(sample):
    accepted = sample["accepted"]
    placements = sample["placements"]
    pairs = sample["pairs"]
    if len(placements) != POSITIONS or [tuple(row[:2]) for row in pairs] != PAIR_IDS:
        raise RuntimeError("capture does not cover all positions and pairs")
    for disagreement, majority_ones in placements:
        if not 0 <= disagreement <= accepted * (REPEATS // 2) or not 0 <= majority_ones <= accepted:
            raise RuntimeError("invalid placement count")
    for a, b, distance in pairs:
        m, n = placements[a][1], placements[b][1]
        if not abs(m - n) <= distance <= min(m + n, 2 * accepted - m - n) or (m + n - distance) % 2:
            raise RuntimeError("inconsistent Hamming distance and majority-bit totals")


def read_counts(host, image, device, action):
    started = time.monotonic_ns()
    response = subprocess.run([host, image, device, action], text=True, stdout=subprocess.PIPE,
                              check=True, timeout=45)
    elapsed_us = (time.monotonic_ns() - started) // 1000
    sample = json.loads(response.stdout)
    check_counts(sample)
    sample["host_elapsed_us"] = elapsed_us
    return sample


def write_capture(directory, design, sample, metadata):
    directory.mkdir()
    ids = [p["placement_id"] for p in metadata["routing"]["positions"]]
    accepted = sample["accepted"]
    with (directory / "uniqueness_counts.csv").open("w", encoding="ascii", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(("placement_a", "placement_b", "differing_bits", "compared_bits"))
        writer.writerows((ids[a], ids[b], distance, accepted) for a, b, distance in sample["pairs"])
    with (directory / "reliability_counts.csv").open("w", encoding="ascii", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(("placement_id", "disagreeing_reads", "total_reads"))
        writer.writerows((p, counts[0], accepted * REPEATS)
                         for p, counts in zip(ids, sample["placements"]))
    write_json(directory / "metadata.json", {
        **metadata, "design_id": design, "repeats": REPEATS, "challenge_width": 64,
        "feedback": {"tap_after_stage": 21, "controlled_stage": 47, "launches_per_read": 2}
        if design == "ffpuf" else None,
        "status": "complete" if accepted == sample["planned"] else "partial",
        "majority_ones_by_position": dict(zip(ids, (counts[1] for counts in sample["placements"]))),
        **{key: sample[key] for key in ("planned", "accepted", "skipped", "elapsed_us", "host_elapsed_us")},
        "uncompleted": 0, "signal_check_failures": sample["failed_pulses"],
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, type=Path)
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--routes", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--device", default="0000:44:00.1")
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--reuse-loaded-image", action="store_true",
                        help="use the matching xclbin already on an idle U200")
    parser.add_argument("--warmup-report", type=Path,
                        help="earlier XRT thermal JSON for the same continuously powered card")
    args = parser.parse_args()
    host = args.host.resolve(strict=True)
    image = args.image.resolve(strict=True)
    routes = args.routes.resolve(strict=True)
    routing = audit_routes(routes)
    with image.open("rb") as stream:
        image_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    with host.open("rb") as stream:
        host_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    args.out.mkdir(parents=True)
    shutil.copyfile(routes, args.out / "placement_routes.tsv")
    warmup_start = None
    if args.warmup_report:
        warmup_start = time.monotonic() - warmup_observation(args.warmup_report, args.device)
        shutil.copyfile(args.warmup_report, args.out / "warmup_telemetry.json")

    mode = "preflight-only" if args.preflight_only else "full"
    status_file = args.out / "run_status.json"
    status = {"stage": "checking_device", "mode": mode, "device": args.device,
              "reuse_loaded_image": args.reuse_loaded_image,
              "image_sha256": image_sha256, "start_time": timestamp()}
    write_json(status_file, status)
    preflight = {}
    try:
        initial = xrt_report(args.device, "dynamic-regions", "platform")
        platforms = initial.get("platforms") or [{}]
        if platforms[0].get("static_region", {}).get("vbnv") != SHELL:
            raise RuntimeError("unexpected U200 shell")
        if args.reuse_loaded_image:
            # XRT lists a loaded legacy xclbin as a dynamic region even with no clients.
            scheduler = (Path("/sys/bus/pci/devices") / initial["device_id"] / "kdsstat").read_text()
            if not initial["dynamic_regions"]:
                raise RuntimeError("U200 has no loaded image to reuse")
            if not re.search(r"^contexts:\s+0[ \t]*$", scheduler, re.MULTILINE):
                raise RuntimeError("U200 scheduler did not report zero hardware contexts")
            # The host checks the loaded UUID before opening the kernel for each capture.
        else:
            if initial["dynamic_regions"]:
                raise RuntimeError("U200 already has a configured dynamic region")
            status["stage"] = "loading"
            write_json(status_file, status)
            subprocess.run([host, image, args.device, "load"], check=True, timeout=120)
        if warmup_start is None:
            warmup_start = time.monotonic()
        status["stage"] = "preflight"
        write_json(status_file, status)
        for design in ("apuf", "ffpuf"):
            preflight[design] = read_counts(host, image, args.device, design + "-check")
            write_json(args.out / "preflight.json", preflight)
            if preflight[design]["accepted"] != 32:
                raise RuntimeError(f"{design} preflight did not complete all 32 challenges")
            print(f"{design}: U200 preflight passed", flush=True)

        if not args.preflight_only:
            status["stage"] = "warming_up"
            write_json(status_file, status)
            time.sleep(max(0, 600 - (time.monotonic() - warmup_start)))
            for design in ("apuf", "ffpuf"):
                status["stage"] = design
                write_json(status_file, status)
                first = telemetry(args.device)
                start_time = timestamp()
                warmup_seconds = int(time.monotonic() - warmup_start)
                sample = read_counts(host, image, args.device, design)
                end_time = timestamp()
                last = telemetry(args.device)
                write_capture(args.out / design, design, sample, {
                    "board_id": "U200", "device": args.device, "shell": SHELL,
                    "image_sha256": image_sha256, "host_sha256": host_sha256,
                    "start_time": start_time, "end_time": end_time,
                    "warmup_seconds": warmup_seconds,
                    "warmup_basis": "earlier_board_telemetry" if args.warmup_report else (
                        "loaded_image_observation" if args.reuse_loaded_image else "image_load"),
                    "ambient_temperature_c": None, "telemetry_before": first, "telemetry_after": last,
                    "routing": routing, "classification": "hardware_pilot",
                    "preflight_accepted": preflight[design]["accepted"],
                    "preflight_elapsed_us": preflight[design]["elapsed_us"],
                    "preflight_host_elapsed_us": preflight[design]["host_elapsed_us"],
                })
                print(f"{design}: {sample['accepted']}/{sample['planned']} valid challenges", flush=True)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        write_json(status_file, {**status, "result": "failed", "error": str(error), "end_time": timestamp()})
        raise
    write_json(status_file, {**status, "stage": "finished", "result": "complete", "end_time": timestamp()})


if __name__ == "__main__":
    main()
