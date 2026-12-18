# B19 · Selective flow5 checks for powered trim

14 December 2026 · [Decision 5A](../../FW_SOLVER_ARCHITECTURE.md#decision-5a--selective-induced-drag-checks) · [Results](results.json) · [Strip loads](loading.csv) · [Native evidence](native.tar.gz)

**Keep AVL for initial trim and run flow5 selectively as a diagnostic.** Replacing only the induced term kept all three saved powered states inside the trial force tolerances. The difference was comparable to changes from mesh and elevon geometry. These cases establish no accuracy advantage for either solver. The pitching moments warrant a separate investigation before using flow5 to govern a result.

## Matched lift

The warm-day B19 case uses the forward CG, expected mass of 0.9192 kg and uncut wing with tip blends and fins. Both airborne climbs use reduced thrust to hold 15°. These are mission-specific examples. They do not test full-throttle acceleration, release, stall, fast flight or the other CGs.

| Condition | AVL induced (N) | flow5 36 × 6 (N) | flow5 48 × 8 (N) | Fine change | Axial residual with fine mesh (N) | Fine time (s) |
|---|---:|---:|---:|---:|---:|---:|
| 8 m/s climb | 0.31505 | 0.31389 | 0.31672 | +0.53% | −0.00627 | 7.43 |
| 10 m/s climb | 0.21719 | 0.21792 | 0.21836 | +0.54% | −0.00362 | 7.33 |
| 12 m/s cruise | 0.18906 | 0.18824 | 0.18786 | −0.63% | −0.00604 | 7.35 |

At each saved AVL equilibrium, hold the control command, thrust, path, lift target and air state fixed. Use the [launch replay](../fw-launch-b/README.md) and the Study 2 direct cruise state. Apply the [NeuralFoil B](../fw-drag-b/README.md) sum once, with 190 of 190 supported starboard strips and symmetry. The sums are 0.20605, 0.24667 and 0.33421 N. Replacing the earlier cruise profile estimate changes the starting axial residual to −0.00724 N. The induced change alone at cruise is −0.00120 N.

Use five equally spaced flow5 samples over 7–15°, 4–12° and 2–10° respectively. Interpolate incidence only within the lift bracket, then run each match directly. The six primary matches were within 0.004 N of the requested lift. Retain AVL lift and pitch balance, subtract the new induced term in place of AVL Trefftz drag, and check the resulting residuals against trial limits of 0.015 N normal, 0.002 N·m pitch and 0.015 N axial. No correction was triggered. This replay did not solve for new power or endurance, assess every decision margin or validate an installation loss model. W9 stays open.

**Time on this device.** The primary comparisons used 12 worker calls and 36 operating points. A fresh headless C++ process handled each five-point bracket and another handled each direct match. Across three cases the coarse mesh took 9.88 s and the finer mesh took 22.12 s in sequence. These are single observations including request preparation, execution and parsing. They exclude baseline generation, build, audit, sensitivity checks and publication. Measure the effect on the complete routine schedule separately. The three-to-five-minute goal has no cutoff.

## Why the loading check matters

![B19 right half-wing lift per projected metre at three speeds](loading.png)

On the finer mesh the largest difference in cumulative half-wing lift share was 0.95, 0.17 and 0.81 percentage points across the three cases. Integrate each piecewise constant distribution to the same projected span locations before comparing shares. There are local differences at the root, control boundary and tip. The plot preserves each solver's native strip widths.

The flow5 operating-point CSV strip force columns alone overstate the 8 m/s fine-grid lift by about 0.098 N. In the pinned triangle implementation, `P3Analysis::inducedForce` stores the freestream contribution in the strip force. `P3Analysis::trefftzDrag` adds the wake contribution to the aircraft total via `PlaneTask::computeInducedDrag`. Recover the complete strip force as density × circulation × ((freestream + exported Vd) cross trailing vortex vector). Vd already includes the half factor. Rotate into wind axes. Use mesh coordinates for projected widths because the exported station follows the bent wing.

[Verification](verify.py) checks both the freestream component and the combined totals against native exports. All six direct cases closed within 0.00002 N for lift and induced drag. Raw request summaries retain the initial uncorrected fields `lift_sum` and `outer_share` for traceability. Use [loading.csv](loading.csv) for reconstructed loads. The three fine operating-point exports agreed with the pinned script runner including all strip values after separator normalization.

## Remaining disagreement

| Speed | Symmetric command | AVL incidence | Fine flow5 incidence | Pitch residual if flow5 moment replaced AVL |
|---|---:|---:|---:|---:|
| 8 m/s | −2.37° | 12.26° | 11.89° | −0.102 N·m |
| 10 m/s | +2.08° | 8.05° | 7.45° | −0.148 N·m |
| 12 m/s | +4.77° | 5.89° | 5.21° | −0.198 N·m |

The last column combines the flow5 pressure moment at its own matched incidence with the saved thrust moment about the shared CG. It tests compatibility. It does not enter the AVL balance. A sign, axis, reference, control representation and mesh review is needed before attributing the discrepancy to either method.

The surface translation is approximate. It uses 30 of 191 section stations per half-wing, 151-point repanelled profiles, actual local hinge fractions and deflected contours aligned to the displaced chord. AVL uses its own control model. Mesh labels count half-span strips × chordwise divisions. Both grids use the same shape nodes. The primary surface blends the control deflection to zero over the adjacent 14.8 and 20.5 mm. An extra neutral run at each matched incidence confirmed the expected lift response to the signed command.

A [sensitivity run](sensitivity.py) shortened both transitions to 2 mm and redistributed the same 48 strips. Induced drag became 0.31421, 0.21817 and 0.18690 N. The 8 m/s change relative to AVL reversed sign. Cruise pitching moment coefficient changed from −0.03056 to +0.01949. Treat the narrow-transition mesh as suspect. Neither geometry establishes convergence, exact surface parity or physical accuracy.

## Replay

Use the [Study 2 snapshot](https://github.com/M0ooBot/Optimizer/tree/a78b47fbd62a3b83396267892227eb41eb526409), its Python dependencies and pinned flow5 v7.58 build in WSL. Run from that snapshot. Set `B` to the absolute path of this directory in the planning checkout, with its sibling studies present. Use a fresh output folder. The original worker and upstream libraries stay unchanged. The temporary worker allows up to 64 contour files. Its separate audit build also exports trailing vectors.

```bash
export PYTHONPATH=src:.:tools/aero29/adapters QT_QPA_PLATFORM=offscreen
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export LD_LIBRARY_PATH=/tmp/fw2-flow-build/flow5-lib:/tmp/fw2-flow-build/flow5-io-lib:/tmp/fw2-flow-build/XFoil-lib
out=$(mktemp -d)
tar -xzf "$B/native.tar.gz" -C "$out"
python -B "$B/verify.py" "$out"
cmp "$B/results.json" "$out/results.json"
```

To repeat the numerical experiment instead of replaying the archive, use the same environment and a new directory.

```bash
out=$(mktemp -d)
sha256sum -c docs/studies/fw-study-2/flow/binaries.sha256
bash "$B/build.sh" "$out" /tmp/fw2-flow-upstream /tmp/fw2-flow-build
bash "$B/build.sh" "$out/audit" /tmp/fw2-flow-upstream /tmp/fw2-flow-build audit
python -B "$B/run.py" "$out" 8 10 12
python -B "$B/audit.py" "$out"
python -B "$B/sensitivity.py" "$out"
python -B "$B/verify.py" "$out"
```

The archive includes inputs, logs, native polar and operating-point exports, mesh vectors, request summaries and worker hashes. Its SHA-256 is `74e697225ca5f56cd14b9ff1843f386abe5c01de3d84c24885f4a1277dc06659`.
