# FPGA PUF repeatability and within-chip uniqueness

## Live Zybo Z7-10 results

On 2026-12-26, each design was tested on 1,024 distinct, randomly sampled challenges with 11 consecutive reads per challenge and placement. The four 64-stage test images shared one sample. The 16-stage image used a separate sample drawn without replacement, and the two designs in the original image shared their own 64-bit sample. The Zybo was already powered and warm. Board sensor readings during the pilot ranged from 55.2 to 56.4 °C for die temperature and 0.9924 to 0.9939 V for VCCINT.

| Design | Placements | Repeatability | Mean inter-placement Hamming distance |
| --- | ---: | ---: | ---: |
| Original 64-stage APUF | 4 | 99.86% | 42.74% |
| Original FF (15, 32) | 4 | 99.74% | 41.28% |
| 64-stage APUF test image | 32 | 99.79% | 2.78% |
| FF (24, 40) | 32 | 99.72% | 3.60% |
| FF (8, 12) | 32 | 99.82% | 2.67% |
| FF (4, 8) | 32 | 99.74% | 3.53% |
| 16-stage APUF test image | 64 | 99.81% | 2.64% |

The five test images produced closely matching majority responses across placements. Every tested placement produced both majority values over its sample. The original image was restored, and all four lanes in both original designs responded during the post-restore check.

## Archived U200 results

The U200 did not enumerate on the host during the pilot. The results below were recomputed from the U200 archive’s count files. The archived run covered 16 placements per design, 10,000 challenges, and 11 reads per challenge and placement. Its route audit found 16 distinct normalized inter-stage routes, so the measurements include placement and routing differences. [Archived U200 run summary](https://github.com/Feihm-npu/puf-crp-collection/blob/17e3afd4cbb997633bbe4d03afe21375ad96dcb4/measurements/u200-quality/20261226-110440/summary.md)

| Design | Placements | Repeatability | Mean inter-placement Hamming distance |
| --- | ---: | ---: | ---: |
| 64-stage APUF | 16 | 99.74% | 32.39% |
| FF (21, 47) | 16 | 99.71% | 32.62% |

## Counting method and provenance

Repeatability is the fraction of reads that agreed with the majority response for the same challenge at the same placement. Within-chip uniqueness is the fraction of differences between majority responses when each challenge is compared across every unordered pair of placements on the board. The live pilot covers same-boot behavior on a single chip. [Aggregate counts](counts.csv)

The live test retained only aggregate counts. For the five test images, hardware ID, challenge register readback, and the completion counter were checked during the run. The image hashes below identify the bitstreams used in the pilot. The FF test images differ from those in the earlier eight-placement Zybo archive.

| Image | SHA-256 |
| --- | --- |
| Original Zybo image containing both designs | `224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd` |
| `apuf_k64.bit` | `a3eaae6d31778fe7f432ebda496b89904c4d4adf6573b02747f3df3ac87f73f9` |
| `ff_24_40.bit` | `cdb865f7e9fe68a36cda91f182f80aa903d02b2e3c30098980b57dbd4fde60d6` |
| `ff_8_12.bit` | `d47f9e6a6185f71b9f46b0389e821ba759aad24781cf926a07aded32aab48a68` |
| `ff_4_8.bit` | `b3fb3d491df5aa7b9720124c4e73478aa515d3b5de6248066ecee6a0e471d81f` |
| `apuf_k16.bit` | `eec88dcf7ac3b75882b71c2aa3f506c97ecf6d4a6a3f5a8c14884c183470d8e3` |
