# M3 B19 chordwise mesh comparison

Use the frozen uncut M0 B19 inputs, primary −7° to +8° profile lookup, straight hinges, and stock AVL 3.52 at SHA-256 `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. Compare 12 chordwise panels with six. Hold spanwise stations, physical inputs, installed model, section controls, and numerical support rules fixed. Each operating point starts a fresh AVL process and captures its own CPOML. Use the 12-panel reference for M3 mission evidence.

## Complete retrim and fixed-command coverage

Run and replay both complete expanded rosters using the same frozen solver source. Keep both raw evidence sets and their provenance. The initial 12-panel and six-panel cold requests may run concurrently with disjoint affinities. Use CPUs 0–7 for the 12-panel reference and CPUs 8–15 with two or three workers for the six-panel numerical arm when sharing the machine. Keep those receipts and resource data as separate cold workload observations. The paired four-command request below supplies the controlled timing samples.

The mesh decision covers 21 cases in both fixed-command and retrim comparisons. Use the warm expected forward 12 m/s cruise OFF and powered level points, held-path full-thrust and steady trims at 8 and 10 m/s, and all twelve signed roll settings attached to the two warm expected level parents. The roll settings cover both signs at nominal pitch and the two declared pitch-band edges. Withhold the two warm expected aft 16 m/s fast points and the center `grid-4` power-off trim, using the frozen rules on all three. Retain the complete expanded roster because the roll common-travel basis and mission classification use observations outside those 21 cases.

Use the reported 12-panel alpha, elevator, aileron, path, and thrust for the fixed comparisons. For roll freeze explicit alpha, pitch and aileron with the original signed rate from helix, speed and span. Capture profile and derivatives there. Use the balanced probe when available. A setting without a balanced command uses the attempted probe with the smallest absolute body rolling moment as a diagnostic, and its retrim decision remains unresolved or failed. A case without usable native observations has no fixed comparison. Reuse a verified expanded 12-panel state where the exact operating values, profile, and power evidence are already available. Otherwise capture a fresh explicit command. The six-panel fixed arm captures the same commands with fresh operating points. Use direct trim and matched-lift roll probes for the separate retrim observations.

The numerical bounds are 0.10 N lift, 0.02 N m per moment component, 0.25° per angle or command, 0.10 area-weighted RMS strip lift coefficient, 10% Trefftz induced drag coefficient, 5% per nonzero CLa, Cma and signed Cld02 and electrical power, and 0.10 m/s climb margin. Report all 380 strip lift values and areas, native and installed body moments, drag and profile support, per-case mission margins and classification, and full mission classifications. A support or mission-classification change fails shortcut eligibility. A missing comparison leaves eligibility unresolved unless another comparison already fails. Keep the observed deltas in either case. W9 and W10 remain open.

## Paired fixed-command timing

Use CPUs 0–7, one math thread per library, and up to four concurrent native jobs. The four-case request measures warm expected forward 12 m/s cruise at alpha 5° and elevator −2° with power OFF, 10 m/s launch at alpha 8° and elevator 2° with full available thrust at the declared path cap, and both 8 m/s roll states at alpha 10°, elevator 3°, signed aileron ±4° and signed rate ±1.2 rad/s with power OFF. The cruise and full launch commands use zero roll and zero body rotation. The roll timing conditions use level path. Capture full strip loads, profile and derivatives for all four points.

Start separate persistent hosts for the two cold requests. Measure cold 12 then six, followed by warm pairs 12/six, six/12 and 12/six. Keep each arm's worker pool warm between requests. Each request builds fresh evaluator and native state, and retains zero matrices between points. Admit one arm's request at a time. Measure client submission through durable result publication and actual receipt. Record all cold and warm receipts, warm medians and ranges, startup time, source and solver identity, process counts, affinity, system load, memory pressure and sampled process-tree memory. Repeat under comparable load if noisy. Keep the raw requests, results, native archives and comparison. Report the measured timing scope as four fixed commands. The complete expanded retrim arm timings remain separate.

## Running

Use the frozen expanded source and overlay the two mesh tools and this protocol if the freeze predates them. Use the matching WSL Python and `PYTHONPATH=src:.:/tmp/fw-m2-vsm-deps`. Replace the output arguments with new directories. A copied source tree can use `--git-root` to bind the original checkout.

```sh
python -m tools.fw_m3_mesh roster
python -m tools.fw_m3_benchmark run --inputs /tmp/fw-m0-b19/inputs --avl "$(command -v avl)" \
  --chords 6 --cpus 8,9,10,11,12,13,14,15 --workers 3 --label mesh6-complete --output "$HOME/fw-m3-mesh6"
python -m tools.fw_m3_mesh compare --inputs /tmp/fw-m0-b19/inputs --avl "$(command -v avl)" \
  --reference "$HOME/fw-m3-expanded12" --sensitivity "$HOME/fw-m3-mesh6" --output "$HOME/fw-m3-mesh-compare"
python -m tools.fw_m3_mesh timing --inputs /tmp/fw-m0-b19/inputs --avl "$(command -v avl)" \
  --output "$HOME/fw-m3-mesh-timing"
```

The comparison checks both expanded evidence archives through the expanded benchmark replay. It verifies the fixed-command artifact hashes and native attempt counts and writes `comparison.json.gz` with command-level and mission-level findings. Keep the expanded and fixed evidence directories, their exact provenance, and the comparison together. Paths identify the source directories as invoked. Artifact hashes and solver bindings identify the evidence after relocation.
