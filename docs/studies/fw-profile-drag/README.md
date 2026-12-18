# B06 profile drag, trim and lateral stability

[Issue 30](https://github.com/M0ooBot/Optimizer/issues/30) and the [implementation spec](../../FW_PROFILE_DRAG_MOMENTS_SPEC.md) define this comparison. The B06 fixture comes from revision `0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae`. The fixture manifest pins the geometry, workbook, intent and catalog. All variants use the same cruise cases, installed mass properties, limits and uncertainty bands. B06 sets its nominal W6 yaw threshold at 0.040/rad.

## Results and decision

**Keep ±0.25° sideslip and ±0.005 normalized rates.** All 24 cruise trims and 432 signed observations had full support. Across three step sets, none of the nine profile increments changed sign within a case. No W6 or W12 verdict changed. See the [case table](cases.csv), [convergence and costs](convergence.md) and [measurements](comparison.json).

**Trim.** All 12 power-off seeds met the combined tolerances without changing angles. Under power, angle of attack fell by 0.00099° to 0.00281° and elevon increased by 0.00348° to 0.01057°. Across all corrected trims, pitch residuals ranged from −0.000049 to +0.000249 N·m and normal residuals from −0.000724 to +0.000167 N. At warm expected mass with the pack forward, level-flight drag rose from 0.56334 to 0.56361 N and electrical power from 18.0855 to 18.0894 W.

**Stability.** Every model failed W6 and W12 at nominal and worst conditions. Clb stayed negative, but production Cnb reached only 0.01008 to 0.01302/rad. The profile contribution to Cnr ranged from −0.005208 to −0.003636. Using all nine increments raised Dutch roll damping by 0.00832 to 0.01873 relative to corrected trim with raw derivatives. All nominal roll roots were stable. The ten unstable nominal spiral roots in the raw model became stable. Dutch roll damping still peaked at 0.04911 across steps, below 0.08. All eight W12 perturbations failed in every case.

**Step sensitivity.** The largest increment spread was 0.00006433 in Cnp for `warm-high.cruise.pack_aft.off`. As the rate step grew from 0.005 through 0.0075 to 0.010, ΔCnp was −0.0040332, −0.0040759 and −0.0040975. This is a 1.6% spread relative to the smallest-step increment. The corresponding damping stayed between −0.01407 and −0.01403. Across the roster the largest damping spread was 0.0000336, too small to obscure the verdict.

The largest absolute native finite-difference discrepancy from ST fell from 0.001133 to 0.000775 to 0.000574 with increasing step. All 648 comparisons fit the rounding allowance for AVL's five-decimal totals and six-decimal ST output, `0.000005 k/h + 0.0000005`, with half-step `h` in radians or normalized rate and `k = 1` for side force or `|cos α| + |sin α|` for rotated moments. This check applies only to native derivatives. The profile spread comes from separate strip-based calculations.

**Cost and scope.** Production used 203 native calls versus 59 originally, adding six per trim. The full three-step study used 491 calls. Baseline and full-study wall times were 161 s with six workers and 993 s with twelve. Different concurrency and the additional step sets prevent a direct production timing comparison. Measurements used `cb991e2d`. Later commits tightened handling of failed calls, incomplete support, cache identity, evidence replay and accounting without changing the supported load or derivative equations.

## Method

Compare the original evaluator, corrected trim scored with raw AVL stability derivatives, and that same trim scored with profile increments added once. The corrected model applies matched-lift drag at each strip quarter chord. Rotation about the installed CG changes the local velocity, force direction, dynamic pressure, Reynolds number and Mach number. Trim includes the profile moments and retains the Trefftz induced drag convention.

At fixed corrected commands, compare three central differences for each of sideslip, normalized stability roll rate and normalized stability yaw rate. Each step set uses six inviscid AVL calls. The profile increments use the new strip demands at each sign. Native load differences independently check the printed AVL ST derivatives. The per-case CSV assigns the shared corrected trim and production differences to the combined row. The extra step sets are charged separately in the runtime summary.

## Reproduce the cruise comparison

Use a clean checkout with the pinned Git history available. The study ran in Ubuntu 26.04 under WSL with Python 3.12.13. Build [MIT AVL 3.52](https://web.mit.edu/drela/Public/web/avl/avl3.52.tgz) in double precision with gfortran 15.2.0, `-O3 -march=native` and OpenBLAS pthread 0.3.32. The source archive SHA-256 is `0b588ecea9222f5b625d0af0c87ae31daf3cdba1532cf0bbb36f93d6e854849b`. Put that executable on the path as `avl`.

Run from the repository root at the branch tip. The two worktrees isolate the measurement revisions. The last command generates the CSV and Markdown from saved JSON without starting AVL.

```bash
export MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
AVL=$(command -v avl)
git worktree add --detach ../baseline 37fd7dce
git worktree add --detach ../profile-study cb991e2d
(
    cd ../profile-study
    uv sync --frozen --extra mcp --python 3.12.13
    .venv/bin/python -m tools.fw_profile_drag_comparison \
        --baseline ../baseline --fixtures ../fixtures --avl "$AVL" \
        --workers 6 --baseline-only --output ../stock.json
    .venv/bin/python -m tools.fw_profile_drag_comparison \
        --baseline ../baseline --fixtures ../fixtures --avl "$AVL" \
        --workers 12 --reuse-baseline ../stock.json --third --output ../comparison.json
)
../profile-study/.venv/bin/python -m tools.fw_profile_drag_report ../comparison.json ../profile-report
```

## Independent Windows check of strip normalization

A separate AVL 3.52 pilot used the Windows executable with SHA-256 `443520d255408491222a8df9060bd000f78da95a68845a2f6efdbc67e203f07a`. The B06 simulation used 12 m/s, warm day, expected mass, forward pack, power off, 5° angle of attack and −1° elevon. The seven fixed-command observations comprised the unperturbed state and independent pairs at ±0.25° sideslip, ±0.2 rad/s body roll rate and ±0.2 rad/s body yaw rate.

All 284 strips were supported at each state. Projecting the dimensional FSB force onto AVL's strip lift direction gave a maximum absolute difference from STRP `cl` of 6.05 × 10⁻⁶ after division by freestream pressure times strip area. This checks the convention `L_target = q∞ A cl_STRP`. The section lookup divides this lift by the local pressure times area once. The pilot used body rates and fixed commands, separately from the cruise step study.

## Supervised powered recheck

A separate `run_routine` check used frozen source from `186d91d2`, Python 3.14.4 under WSL, one worker, 12 chordwise panels and AVL 3.52 with executable SHA-256 `46e9f0a6a0ded42279f15b3fa662b645966032e0768fc90e3047bc0972bf24c6`. The `stock-powered-v1` parent ran only the B06 warm-day, expected-mass, forward-pack cruise pair. Its powered prediction took three local iterations, two electrical lookups and one direct verification. The child explicitly rechecked level flight and retained the parent's power-off result.

| Case | Trim or verification calls | Signed calls | Saved attempts | Native time (s) | Derivative SHA-256 prefix |
| --- | ---: | ---: | ---: | ---: | --- |
| Parent, power off | 1 | 6 | 7 | 141.924 | `e73c3a0ff73c` |
| Parent, level | 1 | 6 | 7 | 151.090 | `00fa45118242` |
| Child, level | 4 | 6 | 10 | 176.664 | `ccdfe3a70266` |

The runtime reconciled all 14 parent and 10 child process starts with cleanup and captured attempts. No retries or extra CG baselines were needed. All three trims and derivative sets were supported. W6 and W12 failed throughout. The mission identity was `4d1061f9b4f4722f9873da62f459ba62926e9db6588924c11e83c5df7b9cbfd4`. Only this summary was retained. The temporary raw attempts were discarded after verification.
