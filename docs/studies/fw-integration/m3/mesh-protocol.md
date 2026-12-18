# M3 B19 chordwise mesh comparison

Use the frozen uncut M0 B19 inputs, primary −7° to +8° profile lookup, straight hinges, and stock AVL 3.52 at SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. Compare 12 chordwise panels with six. Hold spanwise stations, physical inputs, installed model, section controls, and numerical support rules fixed. Each operating point starts a fresh AVL process and captures its own CPOML. Use the 12-panel reference for M3 mission evidence.

## Complete retrim and fixed-command coverage

Run and replay both complete expanded rosters using the same frozen solver source. Keep both raw evidence sets and their provenance. The initial 12-panel and six-panel cold requests run concurrently with disjoint affinities. Use CPUs 0–7 with five workers for the 12-panel reference and CPUs 8–15 with two workers for the six-panel numerical arm. Keep those receipts and resource data as separate cold workload observations. The paired four-command request below supplies the controlled timing samples.

The mesh decision covers 21 cases in both fixed-command and retrim comparisons. Use the warm expected forward 12 m/s cruise OFF and powered level points, held-path full-thrust and steady trims at 8 and 10 m/s, and all twelve signed roll settings attached to the two warm expected level parents. The roll settings cover both signs at nominal pitch and the two declared pitch-band edges. Withhold the two warm expected aft 16 m/s fast points and the center `grid-4` power-off trim, using the frozen rules on all three. Retain the complete expanded roster because the roll common-travel basis and mission classification use observations outside those 21 cases.

Use the reported 12-panel alpha, elevator, aileron, path, and thrust for the fixed comparisons. For roll freeze explicit alpha, pitch and aileron with the original signed rate from helix, speed and span. Capture profile and derivatives there. Use the balanced probe when available. A setting without a balanced command uses the attempted probe with the smallest absolute body rolling moment as a diagnostic, and its retrim decision remains unresolved or failed. A case without usable native observations has no fixed comparison. Reuse a verified expanded 12-panel state where the exact operating values, profile, and power evidence are already available. Otherwise capture a fresh explicit command. The six-panel fixed arm captures the same commands with fresh operating points. Use direct trim and matched-lift roll probes for the separate retrim observations.

The numerical bounds are 0.10 N lift, 0.02 N m per moment component, 0.25° per angle or command, 0.10 area-weighted RMS strip lift coefficient, 10% Trefftz induced drag coefficient, 5% per nonzero CLa, Cma and signed Cld02 and electrical power, and 0.10 m/s climb margin. Report all 380 strip lift values and areas, native and installed body moments, drag and profile support, per-case mission margins and classification, and full mission classifications. A support or mission-classification change fails shortcut eligibility. A missing comparison leaves eligibility unresolved unless another comparison already fails. Keep the observed deltas in either case. W9 and W10 remain open.

## Paired fixed-command timing

Use CPUs 0–7, one math thread per library, and up to four concurrent native jobs. The four-case request measures warm expected forward 12 m/s cruise at alpha 5° and elevator −2° with power OFF, 10 m/s launch at alpha 8° and elevator 2° with full available thrust at the declared path cap, and both 8 m/s roll states at alpha 10°, elevator 3°, signed aileron ±4° and signed rate ±1.2 rad/s with power OFF. The cruise and full launch commands use zero roll and zero body rotation. The roll timing conditions use level path. Capture full strip loads, profile and derivatives for all four points.

Start separate persistent hosts for the two cold requests. Measure cold 12 then six. Replay both cold requests and compare their numerical evidence before the warm pairs 12/six, six/12 and 12/six. A chordwise sensitivity miss remains an observation. Keep each arm's worker pool warm between requests. Each request builds fresh evaluator and native state, and retains zero matrices between points. Admit one arm's request at a time. Measure client submission through durable result publication and actual receipt. Record all cold and warm receipts, warm medians and ranges, startup time, source and solver identity, process counts, affinity, system load and memory pressure. Process-tree sampling covers the active host and its descendants. Sampled memory and child CPU can miss short-lived children or activity between the last sample and receipt. The host CPU and reaped-child counter omits CPU from still-live workers. Repeat timing under comparable load if noisy. Keep the raw requests, results, native archives and comparison. Report the measured timing scope as four fixed commands. The complete expanded retrim arm timings remain separate. Timing can precede completion of the two expanded arms when competing load permits.

The fixed requests keep per-case progress and native blobs as they complete. A failed capture retains that partial evidence and records the client failure. The host waits up to 120 seconds for startup or shutdown and 600 seconds of silence during a request. Each completed case resets the request allowance. The stock native evaluator retains its own per-point timeout.

## Running

Run from the frozen expanded source in WSL. Overlay the two mesh tools and this protocol if the freeze predates them. Set `BENCH_PYTHON` to the benchmark virtual environment's Python, `GIT_ROOT` to the original frozen Git checkout, `INPUTS` to the frozen M0 fixture and `VSM_DEPS` to the benchmark VSM dependencies. Set `REFERENCE` and `SENSITIVITY` to fresh expanded capture directories. Publish both expanded requests before the fixed comparison and set `PORTABLE_REFERENCE` and `PORTABLE_SENSITIVITY` to the resulting request directories. Set `COMPARE_OUTPUT` and `TIMING_OUTPUT` to fresh directories.

```sh
export PYTHONPATH="src:.:$VSM_DEPS"

"$BENCH_PYTHON" -m tools.fw_m3_mesh roster
"$BENCH_PYTHON" -m tools.fw_m3_benchmark run --git-root "$GIT_ROOT" --inputs "$INPUTS" --avl "$(command -v avl)" \
  --chords 12 --cpus 0,1,2,3,4,5,6,7 --workers 5 --label expanded-cold --output "$REFERENCE"
"$BENCH_PYTHON" -m tools.fw_m3_benchmark run --git-root "$GIT_ROOT" --inputs "$INPUTS" --avl "$(command -v avl)" \
  --chords 6 --cpus 8,9,10,11,12,13,14,15 --workers 2 --label mesh-six --output "$SENSITIVITY"
"$BENCH_PYTHON" -m tools.fw_m3_mesh compare --git-root "$GIT_ROOT" --inputs "$INPUTS" --avl "$(command -v avl)" \
  --reference "$PORTABLE_REFERENCE" --sensitivity "$PORTABLE_SENSITIVITY" --output "$COMPARE_OUTPUT"
"$BENCH_PYTHON" -m tools.fw_m3_mesh timing --git-root "$GIT_ROOT" --inputs "$INPUTS" --avl "$(command -v avl)" \
  --output "$TIMING_OUTPUT"
"$BENCH_PYTHON" -m tools.fw_m3_mesh replay "$COMPARE_OUTPUT" \
  --reference "$PORTABLE_REFERENCE" --sensitivity "$PORTABLE_SENSITIVITY"
"$BENCH_PYTHON" -m tools.fw_m3_mesh replay "$TIMING_OUTPUT"
```

Replay uses archived outputs and performs zero native solves. It verifies both expanded arms with the expanded benchmark replay and validates fixed commands, physical conditions, native attempt identities, artifact hashes and frozen solver source hashes. The comparison reports changes to governing cases separately from changes to mission classifications. Keep the expanded and fixed evidence directories, their provenance, and the comparison together. Artifact hashes and solver bindings identify the evidence after relocation.
