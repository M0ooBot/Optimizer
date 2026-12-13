# C5 evaluation runtime and replay

The fastest verified FW-3 cycle components total **19 min 42.88 s**
with a fresh selected C5 export. That adds the cold 30-trial screen
(478.194 s), the full stock C5 replay (695.635 s), and the separately
timed handoff (9.048 s). The fresh export preserves the original C5
revision and builder provenance. Reusing a trial export that already
binds all chosen inputs gives **19 min 34.37 s**, including 0.538 s
for the remaining handoff commands. These sums of separate timed jobs
remain above the ten-minute candidate-cycle target.
[Historical runtime and AVL build profiles](FW_RUNTIME_PROFILE.md)

## Run the candidate cycle

1. Build and screen the trial set with `tools/screen_fw_trials.py`. It
   can generate WingBuilder light exports and evaluate W7 at the declared
   trial mass and atmosphere. [Trial manifest, command and screening measurements](FW_TRIAL_SCREEN.md)
2. Choose a trial and evaluate its light bundle with `evaluate_candidate`,
   stock AVL and `pitch_cross_check: auto`. That evaluation produces
   W1–W12, P1 and the CG decision at the full design-day and mass roster.
   The trial screen already timed the generated light export. Reuse it
   if its inputs still match the chosen shape, workbook and catalog.
   Any edit to those inputs calls for a fresh light export. The C5
   handoff measured about nine seconds for startup, source creation and
   the selected export when it needed to rebuild them.
3. Generate the verdict table from the saved result and import the
   matching record into Plane UI. [C5 handoff timings and commands](FW_C5_HANDOFF.md)

The replay timings exclude choosing the design, changing the workbook,
writing the prediction, reviewing the result and publishing its design
record. The handoff reports the separate timed verdict and import commands.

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

## Full stock replays

`evaluation-07d4da22132e45919d45b032a819d619` returned in **1,211.19
seconds** over MCP, including input snapshot and result publication. The
Optimizer recorded 1,208.85 seconds, 2.01× faster than its archived
2,433.16 seconds. It ran on an Intel Core Ultra 9 285 with 24 logical CPUs
and 23.47 GiB visible in WSL2. The custom ceiling was four CPUs. Four workers
and four AVL children ran concurrently. The sampled peak process-tree RSS
was 8.65 GiB and the lowest sampled WSL available memory was 10.26 GiB.

`evaluation-87b27acd9ea44ee7a9b7f29d7355d779` used published source
`33ab1f04` and returned in **695.64 seconds** over MCP. The Optimizer
itself took 693.38 seconds, or 28.5% of the archived internal time.
It allowed 12 CPUs and peaked at eight workers and eight AVL children.
Active reservations reached 16.751 GB of the 16.758 GB budget. The
sampled process-tree RSS peaked at 12.99 GiB and sampled WSL available
memory stayed at or above 6.87 GiB.
[Machine-readable measurements](../tools/data/fw_runtime_c5_issue21.json)

| Measurement | Archived | Four-CPU ceiling | Twelve-CPU ceiling |
| --- | ---: | ---: | ---: |
| AVL calls / task time | 213 / 4,568 s | 124 / 3,010 s | 124 / 2,697 s |
| W7 stall batch elapsed | 379.56 s | 307.23 s | 160.24 s |
| Nominal trim batch elapsed | 178.23 s | 281.24 s | 180.34 s |
| W5 roll-authority batch elapsed | 496.57 s | 501.69 s | 333.82 s |
| W10 hand-launch batch elapsed | 1,874.33 s | 132.38 s | 280.53 s |
| Full-throttle batch elapsed | 922.34 s | 900.66 s | 532.02 s |
| Cruise evidence batch elapsed | 632.85 s | 581.01 s | 315.70 s |
| CG scan elapsed | 0.044 s | 0.048 s | 0.047 s |

Both replays used the same archived inputs and stock AVL executable.
Each returned all 16 off/on trims, eight full-throttle trims, all six W7
variations and the same open CG outcome. The full-record audits reported
zero differences with absolute tolerance `1e-12` and relative tolerance
`1e-8`. Direct field comparison found 22 unequal floating-point values
in each replay, with maximum absolute change `4.44e-16`. All report
verdicts, reasons and settings were equal.

The four-CPU replay certified both W10 angle limits in 12 AVL calls. W5 accounted for
64 AVL calls and 1,756.35 AVL task-seconds, 58% of the replay's AVL time.
Full-throttle trims and cruise evidence spent 680.72 and 448.38 seconds
outside their own worker intervals, respectively. These batch intervals
overlap. They show why dispatch and evidence dependencies matter at
four slots even after the W10 improvement.

The twelve-CPU replay still solved all 64 W5 states, in 1,460.34 AVL
task-seconds. W10 still used 12 AVL calls. Its batch spent 92.07 seconds
outside its worker intervals because nominal trims had priority. W7,
nominal trims and W5 span 674.40 of the 693.38 internal seconds in that
order. W5 needs the common W4 differential command set by the nominal
trims. The W10, full-throttle and cruise evidence batches ran alongside
that dependency chain.

Short QA checks overlapped parts of the four-CPU replay. The twelve-CPU
replay had its own heavy-job slot. Final QA overlapped about 445 s of the
487.37 s cold screen at nice 16, visible CPUs 1–4 and one BLAS thread.
The 478.19 s repeat used the same published code and screen settings
after QA finished. All 30 trial outcomes agreed exactly between those
two runs. The replay memory figures are sampled process-tree RSS and
host available memory. The reservation figures come from the scheduler,
and the screening report uses proportional set size for its process-tree
sample.

## Conditional runtime bounds

The four disjoint solver timing subtotals are 3,009.60 seconds for AVL,
346.71 for lifting line outside W7, 268.13 for W7 section loading, and
336.10 for W7 stall polars. Holding these measured costs fixed, their
sum divided by four slots gives **990.13 seconds for evaluation alone**
with perfect occupancy. This idealized floor omits other work. A
different CPU ceiling or solver build can change the per-task costs.
This replay preceded the changes that split dense W7 and polar
reservations, pair opposite W5 settings in one AVL process and move
the nominal trims ahead of W10.

The corresponding five solver timing subtotals from the faster replay
are 2,697.36 seconds for AVL, 325.81 for lifting line outside W7, 294.08
for W7 section loading, 36.86 for attached-flow polars and 331.24 for
stall polars. Holding those measured costs fixed, 3,685.335 task-seconds
divided by eight observed slots gives **460.67 s**. Dividing by the
twelve-slot ceiling gives **307.11 s** with ideal occupancy and no
dependencies. The replay filled its memory reservation budget before
reaching twelve concurrent workers. Even a perfect eight-way schedule
of the measured W5 AVL work gives 182.54 s for that work alone. Keeping
the measured W7 and nominal phases, that puts the evaluation at about
523.12 s before the other work.

Adding each observed cold screen time to the ideal evaluation figures
gives the following estimates before handoff. They hold the measured
solver costs fixed and assume ideal use of the stated evaluation slots.
[Screening workload and results](FW_TRIAL_SCREEN.md)

| Measured cold screen | Plus ideal evaluation at eight observed slots | Plus ideal evaluation at twelve configured slots |
| --- | ---: | ---: |
| First screen | 1,037.68 s | 884.12 s |
| Updated screen overlapping QA | 948.03 s | 794.48 s |
| Clean repeat | 938.86 s | 785.30 s |

The remaining large costs are dense W7 input preparation and warm AVL
state execution. Reusing geometry-only lifting-line influence assembly
could reduce repeated allocation and work while preserving each
state's solve. Improving the locality of AVL's warm-state computation
could also reduce task time. Those changes would need independent
speed and parity tests before using them in a full replay.

## Tests

The default QA suite for `33ab1f04` code and tests with the FW design
data from `origin/main` at `60be5ada` recorded 1,273 passes, 18 skips,
18 deselections and 12 warnings. Skips cover missing vendor STEP and
checkpoint fixtures and macOS-specific tests. The default filter
deselects slow and solve tests. Two existing workbook assertions fail
against the unmodified C5 workbook at `f08c72a1` because it differs in
material rates and motor station from the main-branch fixture. Both
assertions also fail at the C5 baseline.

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
  --repeats 1 --cpu-limit 12 --require-flight-workload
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
