# Method, fixed before the comparison

25 December 2026 · Issue #32 · Written and committed before any joined-body result was held against the tunnel

**This is not a blind test.** The tunnel values and the errors of the earlier methods were known. Nothing below may change after the comparison is run. [gates.csv](gates.csv) holds the numerical checks made before this point, and none of them uses a measurement.

## What is solved

- Report 678 round body alone, and combinations 186, 321, 322 and 323, from `../tailed-tunnel/source/geometry.json`. These have no wing fillets.
- flow5 v7.58, uniform-doublet triangles, thick surfaces, inviscid, incompressible, free air. The fin is left out, as before.
- The body is a closed solid surface with no wake of its own. **The flow stays attached to its point, so it carries no lift from separation.** It only carries what the wing and tail induce on it.
- Between the printed stations the body is a smooth curve. The wing's and tail's blunt trailing edges are closed over the last panel, as flow5 does.
- On 322 the tail's trailing edge passes under the body's point. The two halves of the tail meet there, and one small triangle a side closes the corner.

## Mesh rule

| | Value |
|---|---|
| Chordwise | 16 panels a side, `TANH` |
| Strips | 24 from centre line to tip, less those inside the body. A second mesh halves every strip |
| Body | 9 mm largest edge, finer near the roots |
| Extrapolation | Coarse + 2 × (fine − coarse), the fine mesh with the body-axis wake only, as in the bodiless runs |

## Wake

- Straight, 30 chords, 5 panels. Two directions: body axis, and **settled**, with the same angles as the bodiless flow5 runs. Settled is the headline.
- The wing's wake starts at the body's side. The gap between its two halves is closed by a sheet with the root's circulation. It starts on the body section at the wing's trailing edge and passes under the bottom, or over the top if the wake climbs. Its position does not change the flow, and [gates.csv](gates.csv) confirms that.
- Refused: a sheet that leaves a control point on its wrong side, a wake inside the body, or a wake within a quarter of the tail's thickness of the tail.

## Loads

- Moment from the pressures on every triangle, body included, about the printed moment point. Lift from the shed circulation, as flow5 reports it. The lift from pressures is saved beside it.
- flow5's velocity stencil cannot cross the edge where the potential jumps. Beside that edge the same stencil is applied again with the known jump taken off.

## Comparison

- As in `../tailed-tunnel/compare.py`: measured points from −4° to 8°, free-air incidence, 0.16° of extra upwash at the tail per unit of lift. The effect of that upwash comes from the difference between 322 and 323.
- Against flow5 with no body, flow5 with the Munk term, AVL with `CLAF` 1 and the Munk term, and the tunnel. Those numbers are read from `../tailed-tunnel/comparison.csv`.
- **The question:** is the error in dCm/dCL smaller with the real body than with the Munk term, tail off and tail on?

---

## Added after review, 25 December 2026

**The mesh rule above was found wanting.** Everything above this line is as it was committed before the comparison, and the frozen predictions still follow it.

Halving only the strips does not converge without a tail. The moment depends on the ratio of strip width to panel length, so extrapolating in strips alone moved dCm/dCL by about 0.005. Halving both together moves it by less than 0.0003. The README now leads with that for 186 and 321. Tail on, only 323 was checked on finer meshes, by the reviewer, and never with both halved.
