# Does a real body in flow5 beat our simple body term?

25 December 2026 · Issue #32 · NACA Report 678, combinations 186, 321, 322 and 323 · No production code changed

**Tail off, a little. Tail on, no.** It is no reason to switch.

- **Tail off,** the real body's error in pitch stability is about 0.017, against 0.026 for flow5 with the Munk term. The first version of this page said 0.012 and 0.030. Those numbers came from a mesh rule that does not hold up, see [Mesh](#mesh-corrected-after-review).
- **Tail on,** the error is 0.024 against 0.010, and the real body predicts **too much** stability, the unsafe side.
- **Over all four cases** the frozen averages are 0.018 and 0.020. That difference is too small to measure.
- **The Munk term does well tail on because errors cancel.** It makes the body far too destabilising, which hides a tail that is too strong and a wing moment that is off.

A closed mesh of wing, body and tail can be built and solved. This was not a blind test. The [method](METHOD.md) and [predictions](predictions.csv) were committed before the comparison and have not changed. An independent review followed. What it added is marked **after review**.

![Triangles flow5 solved, coloured by pressure](mesh.png)

## Pitch stability, frozen results

Error in dCm/dCL, prediction minus tunnel. Positive means too little stability. 0.01 is 1% of the reference chord in static margin.

| Method | 186, tail off | 321, tail off | 322, tail 0° | 323, tail −4° |
|---|---:|---:|---:|---:|
| Tunnel dCm/dCL | +0.034 | +0.037 | −0.113 | −0.129 |
| **flow5, real body** | −0.011 | −0.014 | **−0.032** | **−0.016** |
| flow5, Munk term | +0.032 | +0.028 | +0.002 | +0.018 |
| AVL `CLAF` 1, Munk term | +0.047 | +0.043 | +0.004 | +0.022 |
| flow5, no body | −0.034 | −0.038 | −0.059 | −0.043 |
| AVL `CLAF` 1, no body | −0.024 | −0.028 | −0.061 | −0.043 |

Each tunnel slope rests on two tabulated points, 0° and 4°. Rounding in the tables alone allows about ±0.006 tail off and ±0.009 tail on. [All frozen results](comparison.csv)

## After review: how firm is the answer?

[All numbers](review.csv) · [Script](review.py)

**Tail off, strips and chordwise panels refined together**

| | 186 | 321 | Mean size |
|---|---:|---:|---:|
| flow5, real body | −0.016 | −0.019 | 0.017 |
| flow5, Munk term | +0.027 | +0.024 | 0.026 |

**Tail on, other choices.** Mean size of the error on 322 and 323:

| | Real body | Munk term |
|---|---:|---:|
| 0° and 4°, settled wake (frozen headline) | 0.024 | 0.010 |
| 0° and 4°, body-axis wake | 0.015 | 0.015 |
| 0°, 4° and 12°, settled wake | 0.022 | 0.011 |
| 0°, 4° and 12°, body-axis wake | 0.025 | 0.005 |

- **From 0° to 4°, "tail on, no" rests on 322.** On 323 the two are level, 0.016 and 0.018, well within the rounding.
- **The 0.016 between the two tail settings is an effect of using two points.** With the tabulated 12° point the tunnel gives −0.113 and −0.114. The real body is then too stable by 0.022 on both.
- The 12° rows have a weakness of their own. The predictions stop at 8° and are continued to 12.4° with a parabola, and the tunnel's 12° point may include early separation.
- **The settled wake is the better choice.** At zero lift the wake must follow the stream, which is 4° off the body axis on these models. With lift, the downwash close behind the wing is stronger than the far value used here, so the real wake lies further from the body axis, not nearer.

## Where the errors come from

| Quantity | Tunnel | flow5, real body | flow5, no body | AVL `CLAF` 1 |
|---|---:|---:|---:|---:|
| Wing alone, dCm/dCL | +0.020 | | 0.000 | +0.010 |
| Lift slope per degree, 186 | 0.078 | 0.083 | 0.081 | 0.076 |
| Lift slope per degree, 322 | 0.084 | 0.090 | 0.088 | 0.083 |
| Tail's share of dCm/dα, 322 | −0.0123 | −0.0150 | −0.0150 | −0.0151 |
| Tail's share of dCm/dα, 323 | −0.0136 | −0.0150 | −0.0150 | −0.0149 |
| dCm per degree of tail setting | −0.0261 | −0.0336 | −0.0323 | −0.0313 |

- **Wing.** flow5 is already 0.020 too stable on the wing alone, and 0.024 with the mesh refined both ways. Tail off, that is partly offset by a real body that destabilises too much, by 0.005 to 0.009 (after review). So the small tail-off error is itself partly cancellation.
- **Tail.** It is 11 to 21% too strong with or without the body, and 29% against 24% too strong per degree of setting. A body in **attached** flow therefore does not explain it. Thick or separated flow at the body's rear is not modelled and is not ruled out. Neither are slower air at the tail and viscosity.
- **Body alone.** The solve is within 2% of slender-body theory. It is 27% above the tunnel up to 4° and 45% above it up to 8°, because the measured moment levels off. The tunnel body also gains a little lift, which attached flow cannot give.

**What the body adds to dCm/dCL, tail off**

| | 186 | 321 |
|---|---:|---:|
| Tunnel | +0.014 | +0.018 |
| flow5, real body | +0.024 | +0.024 |
| Munk term | +0.066 | +0.066 |
| Strip estimate, after review | +0.020 to +0.025 | +0.020 to +0.025 |

**The strip estimate is a cheap alternative worth testing.** It is Multhopp's method: the same slender-body idea as the Munk term, but each slice of the body sees the wing's upwash or downwash, and slices beside the wing add nothing. It gives about what the real body gives, with no mesh. The range covers two ways of treating the body behind the wing. It was made after the results were known and tried on this one model, so it is **not validated**. [Script](strip_body.py)

## What this means

- **No reason to move conventional aircraft to flow5 for its body.** The gain without a tail is small, and with one it is worse.
- **Do not count on the Munk term's good tail-on result elsewhere, least of all with a slimmer body.** Its error shrinks with the body and stops hiding the others. flow5 and AVL would then be about 0.03 to 0.045 **too stable** on a layout like 322 or 323, the unsafe side.
- Wing, body and tail each carry an error, not all of the same sign. Fixing one alone can make the total worse.

## Mesh, corrected after review

**The frozen rule halved only the strips and extrapolated. Tail off, that does not converge to its own answer.** The moment depends on the shape of the panels as well as their size. For 321 with the body-axis wake:

| Strips × chordwise panels | dCm/dCL |
|---|---:|
| 1 × 16, the coarse mesh | +0.018 |
| 4 × 16, strips only | +0.023 |
| 2 × 32, both | +0.018 |
| Frozen, extrapolated | +0.023 |

- 186 does the same. The wing alone gives −0.004, 0.000 and −0.004. [Our runs](refinement.csv) · [The reviewer's](refinement-reviewer.csv)
- Refining both together changes the result by less than 0.0003, so we use it. It is not proof of the true value: across all the meshes tried, 321 runs from +0.017 to +0.023.
- **Tail on, both together was not run, it needs too much memory.** On 323 the frozen value lies within 0.003 of the finest meshes tried, 3 × 16 and 2 × 24. 322 was not refined further. The unextrapolated coarse mesh gives a larger mean error, 0.030, so the tail-on answer does not depend on this.
- The body mesh matters little, at most 0.0003.

## Other checks

- **Geometry.** [readback.py](readback.py) compares the triangles flow5 solved with `geometry.json`, without using the mesh writer. Every run passed. It refused all 7 wrong aircraft it was given, such as a setting 0.1° out or a body 1% too wide. [Results](readback-proof.csv)
- **Skin.** Every mesh is closed, with outward normals.
- **Solver.** The new worker gives the same wing-alone loads as flow5's own task, within 0.0001 in CL and 0.00001 in Cm. A spheroid is within 0.7% of the exact moment.
- **Wake at the body.** A sheet of constant strength closes the gap between the two halves of the wing's wake. Laying it under the body or over it changes nothing above 0.000002.
- **Lift, unexplained.** Pressures give up to 0.008 less CL than the shed circulation at 8°. With strips and chord refined together the gap grows, to 0.009 on 186. If the missing lift acts half a chord from the moment point, it is worth about 0.005 in dCm/dCL.

[All gates](gates.csv), run before the comparison. They did not catch the mesh problem because they never refined strips and chord together.

## Limits

- **Attached, inviscid flow.** No wake leaves the body.
- **The fin is left out.** It would cross the tail inside the body. The tunnel models of 322 and 323 had one, which should matter little without sideslip.
- The body between printed stations is a smooth curve of our choice, up to 0.9 mm outside straight lines, and 2.5 mm on the blunt nose.
- On 322 the tail's trailing edge passes under the body's point. A small triangle on each side closes that corner.
- The mesher handles a round body on the centre line in symmetric flow, and a few of its lengths are set for this model.
- flow5's own aircraft files cannot do this. A small worker hands its solver the finished mesh and wake.
- One correction was made after the method was committed and before any comparison: the script took the settled wake angle from the wrong run, and the wake guard refused it.

## Replay

`TOOL` is the output of `docs/studies/fw-flow5-pitch/flow5/build.sh`, `OUT` a folder outside the repository. gmsh needs `libGLU`, `libOpenGL` and `libXft`. They are in `TOOL/sysroot` if the system lacks them.

```sh
S=docs/studies/flow5-body-678
uv venv --python 3.12 OUT/venv && uv pip install --python OUT/venv/bin/python gmsh==5.0.0 numpy scipy matplotlib
bash $S/worker/build.sh TOOL OUT/worker
export FLOW5_TOOL=TOOL BODY_WORKER=OUT/worker/body_worker
OUT/venv/bin/python $S/readback.py OUT/proof
OUT/venv/bin/python $S/gates.py OUT/gates
OUT/venv/bin/python $S/predict.py OUT/predict      # up to about 4 GB
OUT/venv/bin/python $S/compare.py                  # reads saved results only
OUT/venv/bin/python $S/refine.py OUT/refine        # after review, 9 solves, up to about 4 GB
OUT/venv/bin/python $S/review.py                   # after review, reads saved results only
OUT/venv/bin/python $S/picture.py OUT/predict/mid_set4_tail_fin_0_no_fillet-1x16x0.009-bottom
```
