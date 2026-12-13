# FW1 B06 full evaluation and CG scan

The original schedule completed the cold B06 evaluation in **6,841.22 s**, including **6,559.26 s** for the CG scan. The grouped AVL-session experiment took **6,976.20 s**, including **6,693.70 s** for CG. It reduced recorded AVL task time by 12.9% while adding 135 s to the end-to-end run. The original schedule is retained with CG W5 timing instrumentation. The grouped schedule remains available at `078da4b` for replay. [Issue #24](https://github.com/M0ooBot/Optimizer/issues/24) · [Machine-readable evidence](../tools/data/fw_runtime_b06_issue24.json)

## Measured work

Each schedule ran once on 2026-12-13 under Ubuntu 26.04 on WSL2, on an Intel Core Ultra 9 285H with 16 logical CPUs and about 25 GiB visible to Linux. Both used a custom ceiling of 18, an effective limit of 16, one thread per child solver, and CPU execution. The original trial started at 12:34 Toronto time and the experiment at 14:37. The two evaluations ran separately. Short focused tests overlapped parts of the original run and the full suite ran between the trials. The benchmark times the detailed MCP evaluation through result publication, from fresh per-evaluation state with normal OS caches and session reuse within the call.

The original study host recorded 7,773.19 s for CG and 8,021.29 s for internal runtime with a different AVL build. The timing comparison here uses the two same-host runs. [Original host result](https://github.com/M0ooBot/Optimizer/blob/0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae/designs/fw1-b/README.md)

| Measurement | Original schedule | Grouped sessions |
| --- | ---: | ---: |
| MCP wall time | 6,841.219 s | 6,976.202 s |
| Optimizer runtime | 6,838.442 s | 6,973.510 s |
| CG scan wall time | 6,559.264 s | 6,693.703 s |
| MCP wall time minus CG scan wall time | 281.955 s | 282.499 s |
| CG stations evaluated / verified passing | 17 / 0 | 17 / 0 |
| CG station pairs / inclusive task time | 306 / 62,416.171 s | 306 / 55,016.221 s |
| CG trim calls / inclusive task time | 612 / 62,398.805 s | 612 / 55,016.204 s |
| All CG AVL calls / task time | 4,746 / 54,124.588 s | 4,746 / 47,166.867 s |
| Launch CG AVL calls / task time | 4,080 / 46,022.147 s | 4,080 / 41,330.128 s |
| CG lifting-line calls / task time | 1,072 / 8,267.541 s | 1,072 / 7,845.482 s |
| Mean active station pairs (task time ÷ CG wall) | 9.52 | 8.22 |
| Peak pooled workers (runtime) | 16 | 16 |
| Peak live AVL processes (sampled during CG) | 10 | 10 |
| Peak process-tree RSS (sampled during CG) | 15.52 GiB | 15.42 GiB |
| Peak scheduler reservations / budget (whole run) | 20.46 / 20.59 GiB | 20.46 / 20.57 GiB |

Both runs evaluated the same 17 evenly spaced stations over the common installed pack domain of 238.850584–246.177499 mm from the centre nose, inside the 0–364.000008 mm root chord. The scan requests at most 0.5 mm between grid stations. Each flight phase contributed 204 trim calls. The 4,746 CG AVL calls include 360 cruise and 306 fast calls. The experiment explicitly tagged 204 W5 launch roll tasks. Their 3,672 signed and pitch-band AVL states accounted for 37,429.789 AVL task-seconds. The other 1,074 CG AVL calls used 9,737.077 task-seconds. The original launch subtotal combines trim and roll before per-station W5 tags were available.

The original schedule scopes an AVL session to one station pair. The experiment ran 40 groups of station pairs with a session shared across each compatible wing lattice, changing the moment reference through AVL run cases. The evaluations recorded 4,545 and 4,811 AVL session-state reuse hits respectively across 4,881 AVL calls each. With zero recorded fresh-subprocess retries, calls without a reuse hit imply 336 and 70 session starts across the evaluations. Process sampling observed 306 and 40 CG sessions. The reduced active-pair occupancy and longer elapsed time are measurements from one trial per schedule. Their causes and repeatability are unmeasured.

Parallel task seconds sum across workers and nested stages overlap. The difference between MCP wall time and CG wall time measures elapsed time outside the scan interval. Background work can overlap the scan, so the difference does not predict end-to-end savings. Mean active pairs quantify elapsed pair work, while resident workers can be idle. Process RSS sums resident pages across the tree, including any shared pages counted more than once. The 0.7 s polling for the original run began about 104 s after the first CG lattice file, so its peaks cover a partial window. The experiment peaked at 15 live AVL processes across its longer sampled window including work outside CG.

## Evidence parity

Both runs returned all 16 power-off/on trims, eight full-throttle trims and six W7 stall variations. The light export's `pitch_cross_check=auto` setting skipped 48 diagnostic meshes in each run. The full-record audit found zero differences under an absolute tolerance of `1e-12` and relative tolerance of `1e-8`, allowing the package digest to differ. It compared W1–W12, P1, library checks, flight cases and margins, model settings, input hashes, the AVL executable digest and CG evidence. The per-stage comparison also matched call counts and labels after folding away the new W5 timing labels. The file observer found equal raw output hashes for 3,576 shared W5 samples and 1,074 shared trim samples. Polling can miss writes and recover some older files, so this check covers the matched samples.

W4 used the same 4.72067° full-roll command, governed by the warm aft-pack power-off cruise case and its +20° model-band elevon stop. W10 stayed open with the reason “warm: Hand-launch screening requires designer approval.” The warm and cold launch speeds exceeded 10 m/s, while both climb-rate lower bounds exceeded 1.5 m/s. P1 remained bounded at 7.52269 / 8.78898 / 10.38336 m/s and ineligible. CG stayed open with the reason “No verified passing stations within the installed root-chord domain.” Flight release remained blocked in both runs.

## Sixty-second target

The original CG scan exceeded 60 s by 6,499 s, and the full evaluation exceeded it by 6,781 s. The observed intervals were 109.3× and 114.0× the target. Holding the measured task costs fixed and assuming perfect use of 16 CPU slots, CG AVL alone would take 3,382.79 s originally or 2,947.93 s with grouped sessions. For the 4,746 calls, a 60 s scan gives a maximum AVL allocation of 0.2023 s per call at that concurrency, even if all other CG cost is zero. The measured means were 11.4043 and 9.9382 s.

The experiment's W5 AVL work alone projects to 2,339.36 s at 16 ideal slots. It would require 624 ideal slots to fit into 60 s at the same measured task costs. CG lifting-line alone projects to 516.72 s on the original run and 490.34 s on the experiment. The observed MCP wall time exceeded the CG scan time by about 282 s per run. These projections hold measured task costs fixed and omit scheduling and dependencies.

Skipping W5 after a W2 or W3 failure would drop independent roll evidence and could change which unresolved check the scan reports. The native power-off trim solves AVL's CL/Cm constraints. Replaying its printed angles prescribes rounded controls, and a cached first guess still needs the solver's residual checks. A 60 s CG scan would require much less wall time for verified AVL and lifting-line work through lower solve cost, greater parallel capacity, or both. A 60 s full evaluation would also require substantially reducing elapsed time outside the scan interval.

## Replay

Use the same AVL binary for both runs. The measured build used stock AVL 3.52 with the bundled double-precision matrix routines, GNU Fortran 15.2.0 and X11 development libraries. The source archive SHA-256 was `0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b` and the stripped executable SHA-256 was `1508b5fd4bcdcd5facb5072af5dd7d0ad8bab159cfaced7747ee097069012bb7`. Capture the digest when rebuilding on another toolchain. The locked Python 3.12 environment used AeroSandbox 4.2.10 and NeuralFoil 0.3.3. [MIT AVL 3.52 source release](https://web.mit.edu/drela/Public/web/avl/)

From the repository root, run in Bash with `uv`, the GNU C and Fortran tools, `make` and X11 development headers available. The experiment comes from `codex/cg-scan-24`. [Original source branch](https://github.com/M0ooBot/Optimizer/tree/codex/fw1-b-b06-cg)

```sh
set -euo pipefail
scratch=$(mktemp -d)
(
  cd "$scratch"
  curl -fsSLO https://web.mit.edu/drela/Public/web/avl/avl3.52.tgz
  printf '%s  avl3.52.tgz\n' \
    0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b | sha256sum -c -
  tar -xzf avl3.52.tgz
  cd AVL3.52rel09032025
  make -C plotlib gfortranDP
  make -C eispack -f Makefile.gfortran
  make -C bin -f Makefile.gfortranDP MLIB=matrix-lapacksubs.o MLIBSYS= PDFLIB= avl
  install -D -s bin/avl "$scratch/bin/avl"
)
export PATH="$scratch/bin:$PATH"
sha256sum "$(command -v avl)"

original=c7c3b0230b6b21e902b2f5cf82d6e5cb559fa9f1
experiment=078da4b1cbc341b6cdd91a9eb9679071bcd6ab2c
git clone --no-checkout --filter=blob:none "$(git remote get-url origin)" "$scratch/replay"
git -C "$scratch/replay" fetch origin \
  refs/heads/codex/fw1-b-b06-cg refs/heads/codex/cg-scan-24
mkdir -p "$scratch/inputs"
git -C "$scratch/replay" archive "$original" designs/fw1-b data/catalog \
  | tar -xf - -C "$scratch/inputs"

replay() (
  trial=$1
  commit=$2
  cd "$scratch/replay"
  git switch --detach "$commit"
  uv run --locked --extra mcp --extra cad python tools/benchmark_mvp.py \
    "$scratch/inputs/designs/fw1-b" "$scratch/inputs/data/catalog" \
    flying-wing-1 b06 "$scratch/$trial.jsonl" \
    --repeats 1 --cpu-limit 18 --pitch-cross-check auto --timeout-minutes 480 \
    --require-flight-workload
)
replay original "$original"
replay experiment "$experiment"
python3 "$scratch/replay/tools/benchmark_mvp.py" audit "$scratch/experiment.jsonl" \
  --compare-to "$scratch/original.jsonl" --allow-model-change --numeric-atol 1e-12
```

The archived Git inputs include the light geometry, workbook, intent and catalog. Both detached checkouts use the same `inputs` directory. The benchmark saves each new result inside the selected design and appends its MCP record to the indicated JSONL file. Use a fresh scratch directory for each pair of trials. The audit command permits the two source digests and compares both recorded AVL executable digests. The recorded `cg_stations_evaluated` value should be 17 and `cg_stations_verified` should be zero. [Pinned B06 input manifest](https://github.com/M0ooBot/Optimizer/blob/c7c3b0230b6b21e902b2f5cf82d6e5cb559fa9f1/designs/fw1-b/README.md)
