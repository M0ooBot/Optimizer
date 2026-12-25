# Wing and tail in flow5 and AVL, before any comparison

24 December 2026 · Issue #32 · Free air, inviscid, incompressible · Built without the tunnel measurements

**The predictions are frozen in [predictions.csv](predictions.csv).** All 2,814 runs behind them passed the geometry check, 138,250 checks in all. Hashes of the source files, contours, scripts and results are in [predictions.json](predictions.json).

**Three numerical faults had to be fixed first.** Each one is as large as the `CLAF` effect being tested, or a good part of it.

| Fault | Effect | Setting used here |
|---|---|---|
| flow5 with cosine chordwise spacing and 32 or more panels | Tail moment falls by 17% at 32 panels and 65% at 48. This is why the B19 pitching moment did not converge | `TANH` spacing, 16 panels a side |
| AVL as AeroSandbox writes it, tail level with the wing | Strips do not line up and the vortex cores smear the wing wake. With `CLAF` 1, dCm/dCL reads −0.146 at 30 strips and −0.153 at 60. Its converged value is −0.166 | Strips aligned, all surfaces in one `COMPONENT` |
| flow5 with the wing wake running into the tail | CL wrong by 3 and more | Refused, or joined from the nearest clear directions |

The usual AeroSandbox setup is also in the table, marked `12x30 AeroSandbox`, because the evaluator works that way.

## What the writer supports

[flow5_deck.py](flow5_deck.py) takes an `aerosandbox.Airplane` with any number of surfaces.

| Works | Does not |
|---|---|
| Wing, tail, V-tail, single and twin fins | Bodies |
| Any sections, sweep, dihedral, twist and setting | Surfaces that cross each other, such as a fin through the tail |
| Plain flaps, cut into the contour with a short blend at each end | Hinge gaps, viscous sections, sideslip |
| Any straight wake direction | Rolled-up or curved wakes, Mach number |

flow5 can hold a body. Its XML wings are only clipped where they meet it, and the body skin is not opened there, so wing, body and tail would need a trimmed watertight mesh from another tool. That was not tried. **Tail-on less tail-off with a body therefore comes from AVL only**, whose body is a line of sources and doublets with round sections of equal area. The fin is left out of flow5.

## Geometry check

[readback.py](readback.py) measures the triangles flow5 solved and the strips AVL printed, and compares them with the source JSON. It works out the expected shape itself and does not use the loader or the writers. It raises an error on any miss.

[prove_readback.py](prove_readback.py) gives it 12 wrong aircraft in both codes. It caught all of them, including a tail 0.5 mm out and a setting 0.1° out. It also stopped the first full prediction run, where two sets of runs had shared a folder. [Results](readback-proof.csv)

- The largest remaining flow5 error is 0.04° of tail setting on the tapered V-tails, from its mitred centre section.
- AVL does not print `CLAF` or thickness, so those two are read from its deck, at five stations.
- AVL keeps every chord line at the height of its leading edge. flow5 has the real trailing edge height.

## Validation

[Limits](validation.csv) · [B19](validation-b19.csv) · [Exact section](section.csv)

- **B19:** with the old placement the new worker gives the archived numbers within 0.000005 in CL and 0.0000004 in Cm. The general writer differs by up to 0.0010 in CL and 0.0007 in Cm, because it places the bent tips more accurately.
- **Limits:** far tail, sums, moment transfer, mirror symmetry, a fin turned on its side and V-tails near 0° and 90° all pass in both codes.
- **One failure:** two separate halves have a false roll of 0.004 in Cl. One-sided flow5 surfaces have triangles that all lean one way, which moves the load sideways by about 3% of the half-span. Do not use flow5 fin or twin-fin roll moments without a finer mesh.
- **Loosened after the first run:** the V-tail at 45° was first held to within 0.04 of the cos² rule and both codes missed. flow5 gives 0.54 and AVL 0.58 against 0.50. The rule leaves out the panels' effect on each other, so the band is now 0.1. The two codes still differ by 7%.
- **Exact 16% section:** flow5's centre of pressure is 0.6% of chord too far aft at 16 `TANH` panels and 0.2% at 64. The error falls as one over the panel count.

## Mesh spread

Report 678 wing and tail, no body, wake along the body axis. [All meshes](mesh.csv) · [B19](mesh-b19.csv)

| | dCm/dCL, tail on | dCm/dCL, tail off | Tail Cm at 4° |
|---|---:|---:|---:|
| AVL, `CLAF` 1, 12 × 60 aligned | −0.179 ± 0.001 | +0.010 | −0.0633 ± 0.0002 |
| AVL, `CLAF` as written, 12 × 60 aligned | −0.131 ± 0.001 | +0.041 | −0.0603 ± 0.0002 |
| flow5, 24 strips | −0.174 | −0.004 | −0.0630 |
| flow5, 48 strips | −0.172 | −0.002 | −0.0623 |
| flow5, no strip error | −0.171 ± 0.002 | 0.000 ± 0.003 | −0.0616 ± 0.0005 |

- flow5 is governed by the span, not the chord. Its error falls as one over the strip count, so `predictions.csv` holds 24 strips and a value extrapolated from 24 and 48. Pressure lift and wake lift agree within 0.0025 in CL for the `TANH` meshes.
- **B19 now converges.** With `TANH` spacing, dCm/dCL is −0.079 to −0.080 from 16 to 48 panels. With cosine it was −0.080, then −0.072 at 48. Cm at CL 0.306 is still rising slowly, +0.0065 at 48 panels.

## The wake direction matters too

Both codes lay a straight wake. The real one leaves along the stream and is pushed down by the lift. On the high wing at 4°, turning the flow5 wake from the body axis to the stream changes the tail moment by 6%. On the 47° V-tail, dCm/dCL goes from −0.294 to −0.263. [Study](wake.csv)

Three flow5 wakes are given: body axis, which is AVL's assumption, stream, and **settled**, the incidence less 2 CL / (π A). Settled is the physical estimate and was chosen before any comparison. Compare AVL with the body-axis rows to see `CLAF` alone. Where a straight wake would hit the tail, the `note` column says which directions were joined.

## Predictions

Slopes over −4° to 8°. Combinations 321 to 323 have no fillets and their wing is set at 4°. [All slopes](slopes.csv)

| dCm/dCL | Wing alone | 321, tail off | 322, tail 0° | 323, tail −4° |
|---|---:|---:|---:|---:|
| AVL, `CLAF` as written | +0.041 | +0.041 | −0.118 | −0.117 |
| AVL, `CLAF` 1 | +0.010 | +0.010 | −0.168 | −0.167 |
| flow5, body-axis wake | 0.000 | 0.000 | −0.162 | −0.161 |
| flow5, settled wake | | | −0.168 | −0.168 |
| AVL with body, `CLAF` as written | | +0.103 | +0.013 | +0.012 |
| AVL with body, `CLAF` 1 | | +0.076 | −0.036 | −0.037 |

**The body moves dCm/dCL by about 0.13, far more than `CLAF` does.** The tests on 321 to 323 have a body and flow5 has none, so compare flow5 with them on the tail increment, not the total. Wing alone is the only clean test of all three.

- `report_alpha_deg` is the report's incidence. `body_alpha_deg` is what was solved.
- **Tunnel walls** are not included. [upwash.csv](upwash.csv) gives the change of CL and Cm per degree of extra upwash at the tail. The source gives 0.16° per unit CL, range 0.13 to 0.17.
- **TN 1478 is at Mach 0.35 and both codes ran at zero,** since flow5 has no Mach correction. AVL's own correction adds 0.0045 per degree to the lift slope and +0.010 to dCm/dCL.
- **Uncertain dimensions:** 0.1° of tail setting is worth 0.003 in Cm on Report 678 and 0.004 on TN 1478. Half a degree of wing dihedral moves dCm/dCL by up to 0.003. The TN 1478 body size moves it by 0.022. [All changes](sensitivities.csv)

## Not checked

- Whether AVL's body model is right. No body case was solved in flow5.
- The read-back covers AVL's body input file, not what AVL made of it.
- Viscous effects, wake roll-up, fillets, struts, the canopy and the dorsal trunk are not modelled.
- Deflected controls had one check, an elevator on the simple aircraft. flow5 gives 13% more moment than AVL.
- The source JSON holds two remarks taken from the tests, on zero-lift offsets of 0.25° in Report 678 and about 0.07 in lift in TN 1478. They were seen while loading the files. No setting depends on them.

## Replay

From the worktree root. `TOOL` is the output of `docs/studies/fw-flow5-pitch/flow5/build.sh`, `OUT` a folder outside the repository. Finished runs are kept if their decks are unchanged. The predictions take about 40 minutes from empty and up to about 4 GB.

```sh
export PYTHONPATH=src:. FLOW5_TOOL=TOOL FLOW5_WORKER=OUT/worker/tailed_worker AVL352=PINNED_AVL
S=docs/studies/tailed-tunnel/solve
bash $S/worker/build.sh $FLOW5_TOOL OUT/worker
.venv/bin/python $S/validate.py OUT/validate
.venv/bin/python $S/validate_b19.py OUT/b19
.venv/bin/python $S/section_check.py OUT/section
.venv/bin/python $S/prove_readback.py OUT/proof
.venv/bin/python $S/mesh_study.py OUT/mesh
.venv/bin/python $S/wake.py OUT/wake
.venv/bin/python $S/predict.py OUT/predict
.venv/bin/python $S/sensitivities.py OUT/sensitivities
```
