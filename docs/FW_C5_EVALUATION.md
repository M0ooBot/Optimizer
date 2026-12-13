# C5 evaluation runtime and replay

The archived C5 trial `evaluation-a98640351aea43c1a0bcac408357a177` took
2,433.16 seconds (40 min 33 s) inside the Optimizer. It used stock AVL 3.52
and four allowed workers on WSL2. Use the saved run's `inputs/` directory
to replay the evaluated geometry, installation workbook, intent and catalog.
The input hashes in the saved result make it possible to check all four.

## Where the time went

| Archived C5 measurement | Seconds | Calls |
| --- | ---: | ---: |
| AVL task time | 4,568 | 213 |
| Lifting-line task time | 968 | 133 |
| Section stall polars task time | 472 | 72 |
| W10 hand-launch batch elapsed | 1,874 | 2 day screens |
| W5 roll-authority batch elapsed | 497 | 24 signed helix settings |
| CG scan elapsed | 0.044 | 0 verified stations |

Task times sum across independent workers. Batch durations include dispatch
and waiting and overlap each other. The archived `case_batch` exclusive
total of 1,733 seconds is the sum across batches of time outside the union
of each batch's worker intervals. It includes queued work and can count
the same elapsed time in several batches. New results label those rows
with the batch name. The archived AVL rows grouped solely by launch speed
include both W5 and W10. New results time the W10 limit and direct climb
solves and the independent W5 helix settings separately.

| Saved trial | AVL vortices | Mean AVL call | W5 roll batch | W10 screen batch | Combined batch time outside worker intervals |
| --- | ---: | ---: | ---: | ---: | ---: |
| C3 | 4,056 | 12.8 s | No batch recorded | 866 s | 114 s |
| C4 | 4,296 | 17.4 s | 385 s | 1,247 s | 1,245 s |
| C5 | 4,752 | 21.4 s | 497 s | 1,874 s | 1,733 s |

The vortex counts come from the archived bundles using the same lattice
rules. A larger lattice costs more per AVL state. C4 and C5 also had more
long-running work in concurrent batches, where submitting evidence and
waiting for a slot adds to each batch's elapsed time.

C5 exercised the complete nominal flight matrix, all six W7 variations,
and the CG decision. Its installed pack travel intervals for the three
mass levels have no common station inside the root chord, so the CG
decision was open and required no station trims. The controlled scheduler
tests cover bounded CG scans and interrupted evidence across worker counts.

The W10 check can now use the existing shallow-climb evidence first. It
needs a trimmed full-throttle state with surplus thrust, a verified
reduced-throttle equilibrium at the angle limit, both commands within
travel, and a lower bound that meets the minimum rate. The preliminary
proof also requires surplus thrust above the steady-climb force tolerance
and a throttle share strictly between zero and one. When the evidence is
inconclusive the direct full-throttle climb still runs. In an isolated warm
C5 probe the bound used six AVL executions and three lifting-line calls in
142 seconds with the upstream OpenBLAS build. The three W10 screen objects
matched the archived warm-day objects exactly, including the 2.49 m/s
climb-rate bound at 15°. The archived full evaluation uses stock AVL.

The stock and upstream OpenBLAS builds produced the same parsed results
for a separate seven-state C5 probe. Stock took 167.02 seconds in total.
OpenBLAS took 169.65 seconds, with a faster initial factorization and
slower subsequent W10 states in this probe.

A W5 case still evaluates both signed helix settings at every required
pitch-band offset. It can send the opposite directions through the same
AVL process at the same moment reference. The solver factorization is
reused for the second setting. Nominal trims have first claim on worker
slots so W4 and W5 can start while the independent W10 screens run.
W7 keeps the fine mesh and all six
variation results when the full evaluator separates dense lifting-line
loading and lower-memory polar work. A waiting large task can leave a
free slot for a small task when that slot can be used without deferring
the large task's admission after a worker finishes.

## Four-CPU stock replay

`evaluation-07d4da22132e45919d45b032a819d619` returned in **1,211.19
seconds** over MCP, including input snapshot and result publication. The
Optimizer recorded 1,208.85 seconds, 2.01× faster than its archived
2,433.16 seconds. It ran on an Intel Core Ultra 9 285 with 24 logical CPUs
and 23.47 GiB visible in WSL2. The custom ceiling was four CPUs. Four workers
and four AVL children ran concurrently. The sampled peak process-tree RSS
was 8.65 GiB and the lowest sampled WSL available memory was 10.26 GiB.
[Machine-readable measurements](../tools/data/fw_runtime_c5_issue21.json)

| Measurement | Archived | Four-CPU replay |
| --- | ---: | ---: |
| AVL calls / task time | 213 / 4,568 s | 124 / 3,010 s |
| W7 stall batch elapsed | 379.56 s | 307.23 s |
| Nominal trim batch elapsed | 178.23 s | 281.24 s |
| W5 roll-authority batch elapsed | 496.57 s | 501.69 s |
| W10 hand-launch batch elapsed | 1,874.33 s | 132.38 s |
| Full-throttle batch elapsed | 922.34 s | 900.66 s |
| Cruise evidence batch elapsed | 632.85 s | 581.01 s |
| CG scan elapsed | 0.044 s | 0.048 s |

This replay used the same archived inputs and stock AVL executable. It
returned all 16 off/on trims, eight full-throttle trims, all six W7
variations and the same open CG outcome. The full-record audit reported
zero differences with absolute tolerance `1e-12` and relative tolerance
`1e-8`. An additional exact comparison of evidence fields reported
22 changed floating-point values with maximum absolute change `4.44e-16`.
All report verdicts, reasons and settings were equal.

The replay certified both W10 angle limits in 12 AVL calls. W5 accounted for
64 AVL calls and 1,756.35 AVL task-seconds, 58% of the replay's AVL time.
Full-throttle trims and cruise evidence spent 680.72 and 448.38 seconds
outside their own worker intervals, respectively. These batch intervals
overlap. They show why dispatch and evidence dependencies matter at
four slots even after the W10 improvement.

The four disjoint solver timing subtotals are 3,009.60 seconds for AVL,
346.71 for lifting line outside W7, 268.13 for W7 section loading, and
336.10 for W7 stall polars. Holding these measured costs fixed, their
sum divided by four slots gives **990.13 seconds for evaluation alone**
with perfect occupancy. This idealized floor omits other work. A
different CPU ceiling or solver build can change the per-task costs.
This replay preceded the changes that split dense W7 and polar
reservations, pair opposite W5 settings in one AVL process and move
the nominal trims ahead of W10.

## Replay and compare

Run this in the working tree with the project's Python environment active.
Set `archive` to the path of the saved C5 run directory.

```sh
archive=/path/to/evaluation-a98640351aea43c1a0bcac408357a177
scratch=$(mktemp -d)
cp -a "$archive/inputs" "$scratch/"
python tools/benchmark_mvp.py \
  "$scratch/inputs/designs" "$scratch/inputs/catalog" \
  flying-wing-1 fw3l1-c5-light "$scratch/c5.jsonl" \
  --repeats 1 --cpu-limit 4 --require-flight-workload
python tools/benchmark_mvp.py audit "$scratch/c5.jsonl" \
  --compare-to "$archive/result.json" --allow-model-change
```

The benchmark times the full MCP call through result publication and saves
every returned field, the worker budget, observed concurrency and stage times.
The audit compares the input hashes, model settings, geometry evidence,
flight cases and margins, W1–W12, library checks, P1 and CG evidence. The
code-digest flag permits the source fingerprint to change and prints both
digests. Its default numerical tolerance is `2e-5` absolute and `1e-8`
relative. It compares field names, verdicts and reasons exactly.
Use `--allow-avl-build-difference` only for a deliberate comparison of two
identified executables, and use the same saved inputs for both runs.
