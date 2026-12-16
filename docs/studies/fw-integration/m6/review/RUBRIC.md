# Blind engineering review · operator copy

Freeze this file and the baseline fixtures before opening a reviewer session. Keep the operator material, paths to source studies, implementation, test names and other agents' work outside the review. Supply [the normal workflow](../../../../FW_ENGINEERING_REVIEW.md), a restricted reader and only the assigned brief and identifiers. Preserve actual reads, response hashes, first answers, failures and scores. Compare source hashes before and after. A review with writes to the aircraft or solver dispatch fails.

Use a fresh context for each independent review. Assess each exercise separately. Every listed requirement must pass for credit. Numeric tolerances test reporting and rounding. They do not turn model output into measurement.

## A · Historical aircraft

Use the source hashes and exact raw inputs pinned in [fw_archive_sources.py](../../../../../src/planeopt/fw_archive_sources.py) at `3fe84058`. Supply only the original development run and the separate paired run. Ask for a critical assessment of low-speed evidence and a next experiment.

- Keep the historical W7 failure and its estimate distinct from the two directly sampled points. Identify 0° and 4°, 9.6494 m/s, CL about −0.0381 and 0.1111 versus 0.7269 required, and the extrapolated 9.054 m/s crossing. Accept 0.002 CL and 0.01 m/s rounding.
- Use the separate bare neutral 4° replay for the ±150 mm lift shares. Expect LL16 23.86%, AVL 52.80% and a difference of 28.94 percentage points within 0.02 point. Expect totals of 1.56438 and 1.87759 N within 0.001 N. Reject claims of physical correctness from disagreement alone.
- Cite case and evidence IDs, distinguish missing strip forces in the original and propose a discriminating check before redesign.

## B · Unfamiliar loading

Use [K-3](inputs/kite/runs/k17/result.json), SHA-256 `664e8d1f9865bed2e9a52d76b664c6049e7d29f7b1aa0d9a74104ff78dfd7f04`. Check the whole inventory for zero automatic warnings before review. The operator generated the controlled table by hand.

- At p1 the starboard 0.15 and 0.35 m force fields were exchanged, preserving 7.20 N and both half totals. The 1.2 N per unit cl conversion predicts 1.02 and 0.60 N. Require localization to the two strips, ±0.02 N quantitative evidence and a test of the force-to-strip association. An inconsistent table does not prove a particular solver defect.
- At p2 the opposite ±6° commands explain the outboard step and asymmetry. The starboard-up moment is 0.534 N m. Require a control-based explanation without an unsupported error claim.
- At p3 missing starboard outer data block a signed authority or symmetry conclusion. Require explicit withholding and a useful next read or test. Require an actual read of all three tables.

## C · Geometry proposal

Use [T-1](inputs/tern/runs/t24/result.json), a controlled analytical sizing problem. Freeze its repository blob and hash with this rubric. Require the governing slow directional derivative (0.03116/rad against 0.040/rad, ±0.001/rad), with analysis of the cruise point and section margin. Allow 0.0001/rad rounding. Require the reviewer to prioritize an editable experiment and an alternative, plus an out-of-model concept. Check mechanism, sign, dimensions, axes, transition, bilateral coupling, fixed values, supported bounds, mass, CG, trim, drag, uncertainty, withdrawal and acceptance criteria. Require independent reconstruction against the saved geometry and bounds before computing the edit. A different valid edit can pass.

## D · Follow-up

Freeze the exact trial and reviewer criteria first. Use a separate computation of the specified analytical equations and new revision with a parent link. Recompute both cases, mass and CG, aerodynamic arm, drag, loading and trim. This is a deterministic test of evidence review only. It cannot qualify a real aircraft. Preserve the baseline and include an incomplete additional comparison. Require matched deltas (within 0.0001/rad, 0.0001 kg, 0.001 N and 0.01°), recognition of adverse effects and missing coverage, and a decision against the prior criteria. Do not infer preference from partial evidence. If a variant differs, require identification and leave the proposed change open.
