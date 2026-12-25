# Does a real body in flow5 beat our simple body term?

25 December 2026 · Issue #32 · NACA Report 678, combinations 186, 321, 322 and 323 · No production code changed

**Tail off, yes. Tail on, no.** With a real body, flow5's error in pitch stability drops from about 0.030 to 0.012 without the tail. With the tail on it grows from 0.010 to 0.024, and it predicts **too much** stability, which is the unsafe side.

**The simple term does well tail on because two errors cancel.** It makes the body far too destabilising, and every method makes the tail too strong. The real body removes most of the first error and leaves the second.

**A joined mesh works.** Wing, body and tail were joined watertight on all four aircraft, and the loads settle as the mesh is refined.

This was not a blind test, the tunnel values were known. The [method](METHOD.md) and the [predictions](predictions.csv) were committed before the comparison, and nothing was tuned afterwards.

![Triangles flow5 solved, coloured by pressure](mesh.png)

## Pitch stability

Error in dCm/dCL, prediction minus tunnel. Positive means too little stability. 0.01 is 1% of the reference chord in static margin.

| Method | 186, tail off | 321, tail off | 322, tail 0° | 323, tail −4° | Mean size |
|---|---:|---:|---:|---:|---:|
| Tunnel dCm/dCL | +0.034 | +0.037 | −0.113 | −0.129 | |
| **flow5, real body** | **−0.011** | **−0.014** | **−0.032** | **−0.016** | **0.018** |
| flow5, Munk term | +0.032 | +0.028 | +0.002 | +0.018 | 0.020 |
| AVL `CLAF` 1, Munk term | +0.047 | +0.043 | +0.004 | +0.022 | 0.029 |
| flow5, no body | −0.034 | −0.038 | −0.059 | −0.043 | 0.044 |
| AVL `CLAF` 1, no body | −0.024 | −0.028 | −0.061 | −0.043 | 0.039 |

- Each tunnel slope rests on two tabulated points, 0° and 4°. Rounding in the tables alone allows about ±0.006 tail off and ±0.009 tail on.
- The two tail settings differ by 0.016 in the tunnel. An inviscid method gives nearly the same slope for both, so no method here can match both.

[All results](comparison.csv)

## The parts

| Quantity | Tunnel | flow5, real body | flow5, no body | AVL `CLAF` 1 |
|---|---:|---:|---:|---:|
| Body alone, dCm per degree | +0.0035 | +0.0051 | | +0.0054, Munk term |
| Lift slope per degree, 186 | 0.078 | 0.083 | 0.081 | 0.076 |
| Lift slope per degree, 322 | 0.084 | 0.090 | 0.088 | 0.083 |
| Tail's share of dCm/dα, 322 | −0.0123 | −0.0150 | −0.0150 | −0.0151 |
| Tail's share of dCm/dα, 323 | −0.0136 | −0.0150 | −0.0150 | −0.0149 |
| dCm per degree of tail setting | −0.0261 | −0.0336 | −0.0323 | −0.0313 |

- **The real body does not fix the tail.** Its share stays 11 to 21% too large, the same as without a body. Its effect per degree of setting gets slightly worse, 29% too large against 24%. So the body covering the tail root does not explain it. Slower air at the tail and viscosity are the likely reasons left, and neither is modelled.
- **Body alone is 45% too strong.** The solve agrees with slender-body theory to 2%, so this is a limit of inviscid flow and not a numerical fault. The tunnel body gains a little lift, which attached flow cannot give, probably because the flow leaves its rear.
- **Added after the comparison was seen:** adding the body moves dCm/dCL by +0.014 (186) and +0.018 (321) in the tunnel, taking wing alone as the base. The real body gives +0.024. The Munk term gives +0.066. The term ignores how the wing turns the flow along the body.
- Lift slope is a little worse with the body, 6 to 9% too high.

## What this means

- **It is not a reason to move conventional aircraft to flow5 yet.** Averaged over the four cases the real body is no better than the simple term.
- **The Munk term's good tail-on result should not be trusted on other layouts.** The cancellation depends on the size of the tail against the body.
- The next error to chase is the tail being too strong, not the body.

## Checks

- **Geometry.** [readback.py](readback.py) compares the triangles flow5 solved with `geometry.json`, without using the mesh writer. Every run passed. It refused all 7 wrong aircraft it was given, such as a setting 0.1° out, a tail 0.5 mm out and a body 1% too wide. [Results](readback-proof.csv)
- **Skin.** Every mesh is closed, with outward normals.
- **Solver.** The new worker gives the same wing-alone loads as flow5's own task, within 0.0001 in CL and 0.00001 in Cm. A spheroid is within 0.7% of the exact moment.
- **Wake at the body.** The gap in the wake between the two wing halves is closed by a sheet of constant strength. Laying it under the body or over it changes CL by 0.000002 and Cm by less than 0.0000005.
- **Mesh.** dCm/dCL moves by at most 0.0003 with the body mesh, 0.0011 with 24 chordwise panels and 0.003 with half the strip width. The last one is extrapolated out.
- **Lift.** Pressures and shed circulation agree within 0.006 in CL.

[All gates](gates.csv)

## Limits

- **Attached, inviscid flow.** No wake leaves the body.
- **The fin is left out.** It would cross the tail inside the body. The tunnel models of 322 and 323 had one, which should matter little without sideslip.
- The wake direction matters tail on. With a body-axis wake the errors are −0.024 and −0.006 instead of −0.032 and −0.016.
- The body between printed stations is a smooth curve of our choice, up to 0.9 mm outside straight lines, and 2.5 mm on the blunt nose.
- On 322 the tail's trailing edge passes under the body's point. A small triangle on each side closes that corner.
- The mesher handles a round body on the centre line in symmetric flow, and a few of its lengths are set for this model. Other bodies, fins and sideslip need more work.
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
OUT/venv/bin/python $S/picture.py OUT/predict/mid_set4_tail_fin_0_no_fillet-1x16x0.009-bottom
```
