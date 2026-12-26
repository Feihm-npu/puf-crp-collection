"""Self-test of tools/validate.py: one valid simulated batch and 15 corrupted copies (numpy only).

  python3 tools/selftest_validate.py

Builds the batches in a temporary directory, expects VALID for the clean batch and INVALID for every
corrupted copy, and removes the directory afterwards.  Run it after any change to validate.py.
"""
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(args):
    return subprocess.run([PY] + args, capture_output=True, text=True)


def main():
    tmp = tempfile.mkdtemp(prefix="validate_selftest_")
    try:
        p = run([os.path.join(ROOT, "tools/make_synthetic_batch.py"), "--experiment", "E1", "--out", tmp,
                 "--placements", "4", "--seed", "3"])
        if p.returncode:
            sys.exit(p.stdout + p.stderr)
        bid = [d for d in os.listdir(tmp) if d.startswith("SYN-")][0]
        src = os.path.join(tmp, bid)
        p = run([os.path.join(ROOT, "tools/validate.py"), src, "--no-summary"])
        ok = p.returncode == 0
        print(f"{'VALID' if ok else 'FAILED'}       clean simulated batch")

        def fresh(tag):
            d = os.path.join(tmp, "bad_" + tag, bid)
            shutil.copytree(src, d)
            return d

        def manifest(d):
            subprocess.run([PY, os.path.join(ROOT, "tools/make_manifest.py"), d], check=True, capture_output=True)

        def rewrite(path, fn):
            with gzip.open(path, "rt") as f:
                lines = f.read().splitlines()
            with gzip.open(path, "wt") as f:
                f.write("\n".join(fn(lines)) + "\n")

        def meta_edit(d, fn):
            path = os.path.join(d, "metadata.json")
            m = json.load(open(path))
            fn(m)
            json.dump(m, open(path, "w"), indent=1)

        def first(d, design="ff_24_40"):
            return os.path.join(d, "data", design, "SIM-P01.csv.gz")

        def set_ones(lines, row, value):
            f = lines[row].split(",")
            f[2] = str(value)
            return lines[:row] + [",".join(f)] + lines[row + 1:]

        def flip_hex(lines, row):
            f = lines[row].split(",")
            f[1] = f[1][::-1]
            return lines[:row] + [",".join(f)] + lines[row + 1:]

        cases = []
        d = fresh("ones"); rewrite(first(d), lambda L: set_ones(L, 5, 12)); manifest(d); cases.append(("ones > repeats", d))
        d = fresh("header"); rewrite(first(d), lambda L: ["idx,challenge_hex,ones,repeats"] + L[1:]); manifest(d); cases.append(("wrong header", d))
        d = fresh("missing"); os.remove(first(d)); manifest(d); cases.append(("missing data file", d))
        d = fresh("sum"); rewrite(first(d, "apuf_k64"), lambda L: set_ones(L, 7, 11 - int(L[7].split(",")[2]))); cases.append(("file changed after the manifest", d))
        d = fresh("hex"); rewrite(first(d), lambda L: flip_hex(L, 3)); manifest(d); cases.append(("challenge_hex differs in one row", d))
        d = fresh("field"); meta_edit(d, lambda m: m["designs"][0].pop("arbiters_same_orientation")); manifest(d); cases.append(("metadata field missing", d))
        d = fresh("bid"); meta_edit(d, lambda m: m.update(batch_id=bid.replace("-E1-", "-E2-"))); manifest(d); cases.append(("batch_id differs from directory", d))
        d = fresh("extra"); open(os.path.join(d, "scratch.txt"), "w").write("x"); manifest(d); cases.append(("unexpected top-level file", d))
        d = fresh("rows"); rewrite(first(d), lambda L: L[:-1]); manifest(d); cases.append(("one row short", d))
        d = fresh("tap"); meta_edit(d, lambda m: m["designs"][0].update(tap_after_stage=50)); manifest(d); cases.append(("tap_after_stage >= ff_stage", d))
        d = fresh("syn"); meta_edit(d, lambda m: m.update(synthetic=False)); manifest(d); cases.append(("SYN- batch marked as measured", d))
        d = fresh("csha"); meta_edit(d, lambda m: m["designs"][1].update(challenge_file_sha256="0" * 64)); manifest(d); cases.append(("wrong challenge-file checksum", d))
        d = fresh("null"); meta_edit(d, lambda m: m["hardware"].update(board_id=None)); manifest(d); cases.append(("unfilled template field", d))
        d = fresh("conf"); meta_edit(d, lambda m: m["designs"][2].update(conventions_confirmed_against_rtl=False)); manifest(d); cases.append(("conventions not confirmed against the RTL", d))
        d = fresh("board"); meta_edit(d, lambda m: m["devices"][1].update(board_id="OTHER")); manifest(d); cases.append(("two boards in one batch", d))
        for name, d in cases:
            p = run([os.path.join(ROOT, "tools/validate.py"), d, "--no-summary"])
            errs = [ln for ln in p.stdout.splitlines() if ln.startswith("ERROR")]
            good = p.returncode == 1 and bool(errs)
            ok &= good
            print(f"{'REJECTED' if good else 'NOT REJECTED':12s} {name}: {errs[0][7:110] if errs else p.stdout[-120:]}")
        print("SELFTEST PASSED" if ok else "SELFTEST FAILED")
        sys.exit(0 if ok else 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
