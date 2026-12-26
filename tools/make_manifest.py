"""Write batches/<batch_id>/SHA256SUMS for every file of a delivery batch (Python standard library only).

  python3 tools/make_manifest.py batches/<batch_id>

Each line is "<sha256>  <path relative to the batch directory, with forward slashes>", sorted by path,
the same format as `sha256sum`.  Run it after the last data file is written and before `git add`.
"""
import hashlib
import os
import sys


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    batch = sys.argv[1]
    if not os.path.isfile(os.path.join(batch, "metadata.json")):
        sys.exit(f"{batch}: metadata.json not found; is this a batch directory?")
    entries = []
    for dirpath, dirnames, filenames in os.walk(batch):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in filenames:
            if name.startswith("."):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, batch).replace(os.sep, "/")
            if rel == "SHA256SUMS":
                continue
            entries.append((rel, sha256(path)))
    entries.sort()
    with open(os.path.join(batch, "SHA256SUMS"), "w", newline="\n") as f:
        for rel, digest in entries:
            f.write(f"{digest}  {rel}\n")
    print(f"[saved] {os.path.join(batch, 'SHA256SUMS')} ({len(entries)} files)")


if __name__ == "__main__":
    main()
