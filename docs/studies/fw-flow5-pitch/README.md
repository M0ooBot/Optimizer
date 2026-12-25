# Why AVL and flow5 disagree on B19 pitch

24 December 2026 · Issue #32, plan steps 1, 2 and 4 for B19 · Neutral elevons, 12 m/s, archived CG · No production code changed

**About half of the offset comes from the `CLAF` cards in our AVL decks.** AeroSandbox writes `CLAF = 1 + 0.77 t/c` on every section. That corrects the lift slope, but with several chordwise panels it also moves the section's aerodynamic centre forward and raises a reflexed section's Cm0. With `CLAF` set to 1, AVL's neutral pitch curve on B19 lies close to the archived CFD. flow5's coarse chordwise mesh explains part of the rest. The geometry passed to flow5 is sound.

## B19 against CFD

Neutral elevons, with fins, same CG, at CL 0.306. The CFD is from the issue #28 study. [Table](cfd/comparison.csv) · [Script](cfd/compare.py)

| Case | Cm | dCm/dCL | CL per degree |
|---|---:|---:|---:|
| AVL as archived | +0.0284 | −0.053 | 0.0923 |
| AVL, `CLAF` 1 | +0.0131 | −0.075 | 0.0866 |
| CFD, 589k cells | +0.0106 | −0.078 | 0.0861 |
| CFD, 730k cells | +0.0070 | −0.078 | 0.0873 |
| flow5 thick, 48 × 32 | +0.0049 | −0.074 | 0.0914 |
| flow5 thick, 48 × 24 | +0.0034 | −0.079 | 0.0921 |
| flow5 thick, 48 × 8 | −0.0008 | −0.074 | 0.0888 |

The CFD is fully turbulent with wall functions, and its Cm is not grid-converged: the finer grid moves towards flow5. It supports `CLAF` 1 over the archived setting. It does not separate `CLAF` 1 from flow5.

## Budget

flow5 at 48 × 8 is more nose-down than archived AVL by 0.029 in Cm at CL 0.306. These are separate comparisons, not strictly additive terms.

| Contribution | Size | Evidence |
|---|---:|---|
| `CLAF` in AVL | 0.0153 | Solved in AVL |
| flow5 chordwise mesh, 8 to 24 or 48 panels per side | 0.004 to 0.009 | Solved in flow5, not converged at 48 |
| Approximations in the flow5 translation | 0.0010 | flow5's as-built surface solved in AVL |
| Not explained | 0.004 to 0.009 | By subtraction. The larger the mesh share, the smaller this is |

The remainder is about the same size as flow5's unconverged mesh effect. The audit's strip method, a different route, leaves 0.005 to 0.006. Thickness acting with the fins or tip blends is a plausible part: it gives flow5 a Cm of −0.003 at zero lift with no camber or twist.

[Geometry, sections and AVL](audit/README.md) · [flow5 runs](flow5/README.md)

## Wind tunnel check

The archived tunnel decks carry the same `CLAF` cards. **`CLAF` 1 improves the moment slope on the NACA wings and makes their absolute moment slightly worse.** On the strongly cambered FX wing it gives no overall gain.

**Corrected after a [geometry audit](../tunnel-geometry-audit/README.md).** The archived NACA models had tips 0.3 to 1.3% too far out and, on the swept wings, sections 4 to 6% too thin. The table uses the corrected wings. The direction of the result did not change, but the near-zero slope error first reported at 35° was partly luck.

NACA TN 2284 wings. Slopes use −2° to 6°. Absolute error is at matched CL over the digitised points, which leave out the lowest mark of each panel and carry a reading allowance of ±0.006. The flow5 meshes are 28 × 8.

| Sweep | Measured dCm/dCL | Slope error, `CLAF` as written | Slope error, `CLAF` 1 | Slope error, flow5 thick | Mean absolute Cm error, as written | Same, `CLAF` 1 |
|---|---:|---:|---:|---:|---:|---:|
| 0° | +0.0242 | +0.0190 | −0.0034 | −0.0143 | 0.0073 | 0.0107 |
| 35° | −0.0059 | +0.0270 | +0.0063 | −0.0092 | 0.0046 | 0.0094 |
| 45° | −0.0426 | +0.0245 | +0.0052 | mesh refused | 0.0064 | 0.0090 |

Slope errors below about 0.01 are within the uncertainty of the tunnel marks and of the moment point, which the report does not locate. Absolute Cm on the swept wings also depends on a tip thickness shape the report does not give, by more than the `CLAF` effect.

FX 63-137 wing, attached points, 0° to 8°:

| Re | Method | dCm/dCL | Mean Cm error, same incidence | Mean Cm error, same CL |
|---:|---|---:|---:|---:|
| 80,000 | Measured | +0.035 | | |
| | AVL as archived | +0.054 | −0.069 | −0.091 |
| | AVL, `CLAF` 1 | +0.028 | −0.080 | −0.088 |
| | flow5 thick + XFOIL | +0.017 | −0.034 | |
| 100,000 | Measured | +0.054 | | |
| | AVL as archived | +0.054 | −0.064 | −0.077 |
| | AVL, `CLAF` 1 | +0.028 | −0.075 | −0.079 |
| | flow5 thick + XFOIL | +0.017 | −0.028 | |

The FX flow5 rows are archived results. The FX model matches the published wing in every dimension the audit could check, so geometry does not explain its errors. The NACA flow5 rows may carry the same chordwise mesh error as B19. Part of the agreement with `CLAF` 1 may be thickness and viscous effects cancelling. [NACA, corrected](../tunnel-geometry-audit/reruns.csv) · [NACA, archived decks](tunnel/naca.csv) · [FX](tunnel/fx.csv)

## What `CLAF` 1 changes on B19

| Quantity | Archived | `CLAF` 1 |
|---|---:|---:|
| Trim elevon at cruise CL 0.414 | +4.87° | +1.12° |
| Trim incidence | 5.89° | 6.98° |
| Static margin at trim | 5.4% | 7.7% |
| Lift slope, per radian | 5.32 | 4.97 |
| Elevon lift, per degree | 0.0230 | 0.0206 |
| Elevon pitching moment, per degree | −0.00591 | −0.00599 |
| Roll control Cl, per degree | −0.00494 | −0.00454 |
| Roll damping Clp | −0.519 | −0.494 |
| Dihedral effect Clb | −0.162 | −0.152 |
| Yaw stability Cnb | 0.0238 | 0.0231 |

[All states](avl/side-effects.csv)

## What this changes in issue #32

- The elevon blend is not the main cause. The offset is there with neutral elevons. The archived 2 mm transition run at 12 m/s has the wrong sign of elevon response.
- With `CLAF` 1, AVL's static margin falls inside the 6.5 to 8.0% that flow5 gives across its chordwise meshes. The CFD gives 7.8%.
- Do not use flow5's thin-mode Cm. On B19 its pressure lift misses its far-field lift by up to 0.070 in CL, so the thin-mode moment slopes quoted in the issue are doubtful.
- flow5 should stay a diagnostic for pitch. It is not clearly closer to the CFD than AVL with `CLAF` 1. The mesh problem described here came from cosine chordwise spacing. [`TANH` spacing](../tailed-tunnel/solve/README.md) holds dCm/dCL at −0.079 to −0.080 and brings Cm at CL 0.306 to +0.0064 at 48 panels, still rising slowly.

## Open

- **`CLAF` 1 is now the evaluator's default,** after the [wing and tail tunnel check](../tailed-tunnel/README.md) supported it. "As archived" on this page means AeroSandbox's rule. [B06 and B19 verdicts under both settings](../claf-default/README.md)
- CFD with deflected elevons, and on the current FW v1 design.
- Roll and yaw derivatives against any measurement.

## Replay

From the repository root, with the project environment. Commit `7ee65fe` must be fetched, it is on the issue #28 `codex/*` branches. `AVL` is the pinned executable inside `docs/studies/fw-integration/m2/avl-evidence.tar.gz`. Raw runs are not stored in the repository.

```sh
export PYTHONPATH=src:.
S=docs/studies/fw-flow5-pitch
.venv/bin/python $S/tunnel/claf.py $AVL NEW_DIR            # about 5 minutes
.venv/bin/python $S/avl/run_avl.py variants WORK           # needs AVL352, see the script
.venv/bin/python $S/avl/side_effects.py $AVL WORK/full-a6-c12 NEW_DIR
.venv/bin/python $S/cfd/compare.py                         # reads saved results only
```

The [audit](audit/README.md#replay) and [flow5](flow5/README.md#replay) pages give the rest.
