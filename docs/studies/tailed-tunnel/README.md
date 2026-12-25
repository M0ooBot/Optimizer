# Does `CLAF` 1 hold up on aircraft with a tail?

24 December 2026 · Issue #32 · NACA Report 678 (wing and tail) and TN 1478 (wing and V-tail) · No production code changed

**Yes, once the body is included.** With the body moment added the way our evaluator adds it, AVL with `CLAF` 1 is closer to the measured pitch stability than AVL as written in all 20 tail-on cases. **Without a body, the current setting looks better, but only because two errors cancel.**

flow5 lands close to AVL with `CLAF` 1. It is not better on these models, and it cannot model a body yet.

The geometry was [recorded](source/README.md) and [independently reviewed](geometry-review/README.md) first. The predictions were [frozen](solve/README.md) before anyone compared them, and the geometry was read back from what each solver solved. [compare.py](compare.py) checks both sets of hashes. [All results](comparison.csv)

## Pitch stability, tail on

Mean error in dCm/dCL, prediction minus tunnel. Positive means the method predicts too little stability. 0.01 is 1% of the reference chord in static margin.

| Method | Report 678, 12 cases | TN 1478 V-tail, 8 cases |
|---|---:|---:|
| AVL as written, evaluator's body term | +0.056 | +0.052 |
| **AVL, `CLAF` 1, evaluator's body term** | **+0.011** | **+0.034** |
| flow5, evaluator's body term | +0.012 | +0.056 |
| AVL as written, no body | −0.005 | −0.119 |
| AVL, `CLAF` 1, no body | −0.054 | −0.146 |
| flow5, no body | −0.049 | −0.118 |
| AVL as written, AVL's own body | +0.086 | +0.135 |
| AVL, `CLAF` 1, AVL's own body | +0.038 | +0.116 |

- **The rows with the evaluator's body term were added after the comparison was first seen.** They use the Munk formula and factor already in `aero.fuselage_cm_alpha`. Nothing was fitted.
- **Their agreement is partly cancellation too.** The body term is 53% larger than the measured moment of the body alone. Against that, the predicted tail is too strong.
- Tail off with the body term, `CLAF` 1 still predicts too little stability, by 0.046, against 0.072 as written.
- Do not use AVL's own body model for pitch. It is the worst option on both models.

## Parts of the aircraft

| Quantity | AVL as written | AVL, `CLAF` 1 | flow5 |
|---|---:|---:|---:|
| 678 wing alone, dCm/dCL, measured +0.020 | +0.041 | +0.010 | 0.000 |
| 678 wing alone, lift slope error | +10% | +3% | +9% |
| 678 tail on, lift slope error | +5% | −1% | +5% |
| 678 moment per degree of tail setting, error | +23% | +20% | +23% |
| 1478 moment per degree of tail setting, error | +24% | +20% | +22% |
| 678 tail's share of dCm/dα, error | +14% | +20% | +18% |
| 1478 tail's share of dCm/dα, error | +11% | +9% | +1% |

No body in any of these predictions. flow5 uses the settled wake. The wing-alone slope rests on 0° and 4°; from 0° to 12° the measured value is +0.014.

- **Every method makes the tail about 20% too powerful per degree of setting.** The likely reasons are the body covering the tail root, slower air at the tail and viscosity. Changing `CLAF` does not fix this.
- `CLAF` 1 is worse than the current setting on one row, the tail's share on Report 678.
- The 35° V-tail is an outlier: every method overpredicts its setting effect by about 40%. The report does not give the pivot, and we have not explained it.

## What this means for the evaluator

The evaluator has since moved to `CLAF` 1. "As written" on this page means AeroSandbox's rule, which it used before. [Verdicts under both settings](../claf-default/README.md)

- **Flying wings:** AVL decides static margin and trim, so `CLAF` matters most here. This study supports `CLAF` 1 through the wing-alone case. The direct evidence is the [B19 CFD](../fw-flow5-pitch/README.md).
- **Aircraft with a tail:** static margin and trim come from the lifting-line model and the Munk body term, not AVL. `CLAF` only changes their AVL roll and yaw checks. **This study did not test the lifting-line model**, which is what actually judges their pitch stability.
- **AVL strips:** the tail is in a separate `COMPONENT` and its strips do not line up with the wing's. On Report 678 that setup moves dCm/dCL by about 0.02 when the tail is level with the wing. Its effect on our yaw check has not been measured.

## flow5

- **Its pitching moment now settles with mesh.** The earlier trouble was cosine chordwise spacing. With `TANH` spacing, B19's dCm/dCL stays at −0.079 to −0.080 from 16 to 48 panels. Its Cm at CL 0.306 reaches +0.0064 and still rises slowly. The CFD gives +0.007 to +0.011.
- **The writer handles any set of wings, tails, V-tails and fins that do not cross.** Bodies need a watertight mesh from another tool.
- The wake must not run into the tail. Those runs are refused.
- **The flow5 numbers here may be off by about 0.004 (added 25 December).** They refine only the strips and extrapolate. The [body study](../flow5-body-678/README.md) found that this does not converge without a tail. Refining strips and panels together moves the 678 wing alone from 0.000 to −0.004. The other cases were not rerun.

## Limits

- Report 678 has thick wings, Reynolds number 3.1 million. TN 1478 is at Mach 0.35; every method gets the same 5% correction. Our aircraft fly at far lower Reynolds numbers.
- Slopes only. The models show small zero-lift offsets that the reports do not explain.
- Fillets, struts and the V-tail model's dorsal trunk are not modelled. It is not proven that TN 1478's tail-off moments had the wall correction.
- Wall upwash at the tail is included for Report 678. Its uncertainty is worth about 1% of the tail's share.

## Replay

```sh
.venv/bin/python docs/studies/tailed-tunnel/compare.py   # reads saved results only
```
