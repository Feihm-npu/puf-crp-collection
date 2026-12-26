# Z7010 raw PUF capture

On 2026-12-25, one Zybo Z7-10 (XC7Z010) measured the same 1,024 distinct 64-bit challenges on four APUF circuits and four feed-forward APUF circuits. Five rounds yielded 40,960 raw response bits. Each round read the APUF bank followed by the feed-forward bank in the same challenge order.

| File | Shape | Contents |
|---|---|---|
| `challenges.npy` | `(1024, 64)` | One challenge per row, with the least significant bit in column 0 |
| `apuf_lanes.npy` | `(5, 1024, 4)` | Raw APUF bits, indexed by round, challenge row, and physical lane |
| `ff_lanes.npy` | `(5, 1024, 4)` | Raw feed-forward APUF bits in the same axis order. The installed design uses tap stage 15 and driven stage 32, both zero-based. |
| `metadata.json` | | Board and firmware provenance, read order, capture times, and XADC telemetry |
| `SHA256SUMS` | | SHA-256 checksums for the arrays and metadata |

All arrays contain binary `int8` values and can be read with `numpy.load(path, allow_pickle=False)`. Run `sha256sum -c SHA256SUMS` from this directory to verify the files.

During the [2026-12-26 retest](../20261226-Z7010-repeatability/README.md), both saved response arrays in this collection were confirmed to contain only zeros. The raw files are retained for provenance. Use the retest arrays for same-boot reliability and within-chip uniqueness. Die temperature was approximately 54.8–55.0 °C and VCCINT was 993.2 mV at the capture endpoints.
