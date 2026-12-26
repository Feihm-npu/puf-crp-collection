"""Generate the challenge files in challenges/ (deterministic; the committed files are authoritative).

  python3 tools/make_challenges.py            # writes challenges/*.csv.gz and challenges/SHA256SUMS

Format of every file (gzip-compressed CSV, header line included):
  challenge_index,challenge_hex
  0,9f1c0a5e7d3b2f01
  ...
challenge_hex is the challenge as an unsigned integer C = sum_j bit_j * 2^j, written with k/4 lowercase
hex digits, most significant digit first.  Bit j (j = 0 is the least significant bit) drives stage j,
and stage 0 is the first stage after the launch point (docs/data_format.md).
Example for k = 64: "0000000000000001" sets bit 0 (stage 0) to 1 and every other bit to 0.

Files:
  E1_k64_n10000.csv.gz    10^4 uniform challenges, shared by every E1 design and device
  E2_k64_n100000.csv.gz   10^5 uniform challenges for the 64-stage APUF (E2)
  E2_k16_all65536.csv.gz  all 2^16 challenges of the 16-stage APUF, in a fixed shuffled order
"""
import gzip
import hashlib
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "challenges")

SPECS = [
    # name, k, n (None = all 2^k), seed
    ("E1_k64_n10000", 64, 10_000, 2026120401),
    ("E2_k64_n100000", 64, 100_000, 2026120402),
    ("E2_k16_all65536", 16, None, 2026120403),
]


def uniform_unique(k, n, seed):
    rng = np.random.default_rng(seed)
    seen, vals = set(), []
    while len(vals) < n:
        hi = rng.integers(0, 2 ** 32, size=n, dtype=np.uint64)
        lo = rng.integers(0, 2 ** 32, size=n, dtype=np.uint64)
        for v in ((hi << np.uint64(32)) | lo).tolist() if k == 64 else (lo & np.uint64(2 ** k - 1)).tolist():
            if v not in seen:
                seen.add(v)
                vals.append(v)
                if len(vals) == n:
                    break
    return vals


def write(name, k, vals):
    width = k // 4
    path = os.path.join(OUT, name + ".csv.gz")
    # mtime=0 and no file name in the gzip header keep the bytes, and hence the SHA256, reproducible
    with open(path, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            gz.write(b"challenge_index,challenge_hex\n")
            gz.write("".join(f"{i},{v:0{width}x}\n" for i, v in enumerate(vals)).encode())
    return path


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    os.makedirs(OUT, exist_ok=True)
    lines = []
    for name, k, n, seed in SPECS:
        if n is None:
            vals = np.random.default_rng(seed).permutation(2 ** k).tolist()
        else:
            vals = uniform_unique(k, n, seed)
        assert len(set(vals)) == len(vals)
        path = write(name, k, vals)
        lines.append(f"{sha256(path)}  {os.path.basename(path)}")
        print(f"[saved] {path}  ({len(vals)} challenges, k={k}, seed={seed})")
    with open(os.path.join(OUT, "SHA256SUMS"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("[saved] challenges/SHA256SUMS")


if __name__ == "__main__":
    main()
