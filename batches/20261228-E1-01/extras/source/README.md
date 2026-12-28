# U200 challenge–response acquisition

The Alveo U200 image defaults to 64 fixed placements and a host-supplied challenge.
The four 64-stage modes use the same physical chain, and the 16-stage mode
uses its first 16 stages. The launch is repeated 11 times at each placement.
A feed-forward repetition launches twice. The first launch captures the tap
and the second applies the tap value to the driven stage.

## Layout

Three kinds of delay effect make an arbiter chain useless as a PUF. A fixed delay
difference between the rails is the same at every placement and makes the
placements answer alike. An edge that disturbs its neighbour shrinks the time
difference at every stage, so that only the last stages decide the response. A
large launch skew decides it before the first stage. The stage cell and its
layout avoid all three:

- A rail passes a straight or a cross gate, then the OR LUT of its new rail. The
  gate that is not selected stays low, so only one input of each LUT changes
  during a race. A first version had both rails on one multiplexer LUT, and a
  straight stage kept only 78% of the time difference.
- The lower rail is a copy of the upper rail, three rows higher, with the same
  LUT, input pins and relative routes. In the timing model the straight paths
  have equal delays in 58 of the 64 stages. They differ by up to 7 ps in stages
  27 and 56, where the rails cross a clock row, and by up to 3 ps in stages 12,
  13, 41 and 42. The crossing paths differ by up to 4 ps more. That difference
  is the same in every stage and cancels between neighbouring stages.
- Wires of the two rails that switch together never run through the same rows.
- One register in row 1 starts both rails. A version with a register per rail
  depended on their clock branches, which the clock router chooses. In 13 of 64
  placements the two registers sat on different branches. Their skew was up to
  ten times the spread of a stage delay, and these placements answered alike.
- `race_recipe.tcl` holds the fixed route of every race net.
- The arbiters add one buffer input per rail. Their other cells and routes
  stay off the nodes that the rails use.
- Two delay selectors per rail offset the remaining difference between the data
  and clock pins of the flip-flop. Their codes are static and the same at all
  placements.

Each placement takes 136 rows of one CLEL_R column, starting at row 92. The OR
LUT of stage `s` sits in row `2+2s`, plus two rows from stage 27 and two more
from stage 56. Both rails then cross a clock row between the same two stages.
`post_route.tcl` stops the build if any placement differs from the recipe or
from placement 0. It writes the modelled delays of some stages to
`puf_race_delays.tsv`. `stage_delays.tcl` extracts the delays of all stages from
a routed checkpoint. If its output is next to the other reports as
`puf_stage_delays.tsv`, the runner adds the path delays of every stage and
arbiter to the batch.

## Build and check

```sh
make -C hardware/u200_crp test all
```

The build uses Vivado and Vitis 2020.2, the
`xilinx_u200_xdma_201830_2` platform, and XRT. The tests cover the engine, the
register interface, and the race cell with the vendor's primitive models.
They are independent, so `make -j3 test` runs them side by side.

## Calibration and hardware pilot

```sh
build=hardware/u200_crp/build
routes=$(find "$build/_x" -name puf_placement_routes.tsv -print -quit)
"$build/collect" "$build/puf_quality.xclbin" 0000:44:00.1 load
python3 hardware/u200_crp/calibrate.py \
    --host "$build/collect" --image "$build/puf_quality.xclbin" --out "$build/trim.json"
python3 hardware/u200_crp/run.py \
    --host "$build/collect" --image "$build/puf_quality.xclbin" \
    --routes "$routes" --trim "$build/trim.json" --out "/tmp/u200-crp-pilot-$(date +%s)"
```

`calibrate.py` first trims the launch skew. It then measures all 256 codes of
each arbiter on random challenges and keeps the one whose mean over the
placements is closest to one half. At the end it measures how much the launch,
the early stages and the late stages influence the response. Calibrate a warm
card, once per image.

The runner first calls `conventions.py`. It holds back one rail right before each
arbiter, which must force the output to 0 for the upper rail and to 1 for the
lower one. Then it delays one rail at the launch. The change of the responses
shows which stages lie before each arbiter, which stage the tap bit drives, and
what a select or tap bit of 1 means.

The pilot then reads the first 256 prescribed challenges per experiment and design.
It prints the range of majority-one fractions and mean pairwise Hamming
distance. Its JSON reports include the fraction for each placement, each
pair's distance, the most similar pair, repeat agreement, and retried challenge
counts. The host
checks the loaded image, challenge register readback, and transaction
sequence before consuming repeat counts.

After reviewing the pilot, add `--full` and supply a fresh output directory.
The runner refuses full batches in any of these cases:

- The conventions differ from those in the metadata.
- The first quarter of the stages has less than 70% of the influence of the last.
- The launch and stage 0 have more than twice the influence of a typical stage.
- The mean pairwise distance of any design is below 35%.
- A placement answers one value in more than 95% of the challenges.
- The responses of two placements have a correlation above 0.8.

It writes the E1 and E2 CSVs and runs `check_batch.py`, which puts the
statistics into `extras/summary.json` and tests the data against the additive
delay model, with the stated and with deliberately wrong conventions. After the
manifest and `validate.py`, the batch moves into `batches/`. During one continuous power-on
period, `--warmup-report` accepts earlier XRT thermal telemetry from the same
card. Otherwise the runner measures the 10-minute warmup from image load.

## Register interface

| Offset | Field |
| --- | --- |
| `0x00` | Busy, complete, and failure flags in bits 0 to 2 |
| `0x04` | Hardware ID `0x50554605` |
| `0x08` | Accepted-command sequence number |
| `0x0c` | Settling cycles, repeats, and placements in bytes 2, 1, and 0 |
| `0x10` | Start with mode 0 for APUF-64, 1 for FF (24, 40), 2 for FF (8, 12), 3 for FF (4, 8), or 4 for APUF-16 |
| `0x14`, `0x18` | Writable and readable low and high challenge words |
| `0x1c` | Trim codes, one byte each for the taps after stages 24, 8 and 4 and the 16-stage arbiter. Bits 0 to 3 select the two upper delays, bits 4 to 7 the two lower delays |
| `0x20` | Trim code of the 64-stage arbiter in bits 0 to 7, upper and lower launch delay in bits 8 to 9 and 10 to 11 |
| `0x100` through `0x13c` at 64 placements | Four placements per word. Each byte contains the final ones count in its low nibble and tap ones count in its high nibble |
