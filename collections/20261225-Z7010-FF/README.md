# Z7010 feed-forward PUF capture

On 2026-12-25, one Zybo Z7-10 (XC7Z010) measured three 64-stage feed-forward PUF designs with loop positions `(24,40)`, `(8,12)`, and `(4,8)`. Each design used the same 1,024 challenges from the [first raw capture](../20261225-Z7010/README.md). Every challenge was read five consecutive times at eight sampled placements per design, yielding 122,880 raw final response bits across the three designs.

| File | Shape | Contents |
|---|---|---|
| `challenges.npy` | `(1024, 64)` | One challenge per row. Column 0 holds the least significant bit. |
| `ff_24_40.npy`, `ff_8_12.npy`, `ff_4_8.npy` | `(5, 1024, 8)` each | Final response bits indexed by repeat, challenge row, and placement. The placement axis orders hardware slots `0, 4, 8, 12, 16, 20, 24, 28`. |
| `metadata.json` | | Bitstream digests, hardware slot coordinates, acquisition times, and XADC telemetry |
| `SHA256SUMS` | | SHA-256 checksums for the arrays and metadata |

All arrays contain binary `int8` values and can be loaded with `numpy.load(path, allow_pickle=False)`. Run `sha256sum -c SHA256SUMS` in this directory to verify the files.

The capture supports same-boot reliability and within-chip uniqueness for each design. Cross-board uniqueness and reliability across power cycles or varying environmental conditions require further measurements.
