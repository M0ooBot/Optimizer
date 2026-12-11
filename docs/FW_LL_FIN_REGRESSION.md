# Tip-fin lifting-line regression

[Optimizer issue #15](https://github.com/M0ooBot/Optimizer/issues/15) concerns the independent LL pitch diagnostic. Full-geometry AVL remains the pitch authority on finned candidates.

## Cause and correction

AeroSandbox 4.2.10 inserts cosine-spaced sections and rebuilds each section's chord frame from its neighboring leading-edge stations. The frame at an original blend station uses both original intervals. An inserted station next to it uses the direction of just one interval. The resulting jump at the original station produces a folded quadrilateral when the refined strip is narrow and its chord has finite twist. The local panel normal and bound leg then produce a backward projection of freestream onto the local chordwise direction. AeroSandbox multiplies the section Reynolds number by that signed projection and passes it to NeuralFoil before constructing the influence matrix. NeuralFoil's logarithmic Reynolds input yields NaN, which contaminates circulation and all three longitudinal coefficients.

The full-geometry flying-wing LL diagnostic supplies an exactly refined thin planform as an input to the stock AeroSandbox solver. An Optimizer geometry adapter interpolates the original leading and trailing edges at the same cosine stations. AeroSandbox's own thin-surface mesher builds and reflects the faces from those coordinates. Its stock `LiftingLine` class handles airfoil blending, control inheritance, the vortex solve and the viscous model. The continuous wing and fins use one interacting lattice. The aircraft geometry, AVL lattice, reference dimensions and installed stops retain their original inputs. The bare-wing control calculation uses AeroSandbox's stock geometry preparation and solver.

The standard `WingXSec` inputs cannot preserve both boundaries at the inserted stations. With the leading edge fixed, AeroSandbox chooses the local span axis from neighboring leading-edge coordinates. A stock chord can rotate about that axis but remains perpendicular to it. In candidate A's ruled 16-strip mesh the desired chord has up to 0.188 mm of projection along that stock span axis. The corresponding lower bound is 0.177 mm at 8 strips. The synthetic reproducer shows 3.654 mm at 16 strips. In the comparison, both sets of leading-edge coordinates agree to within 1.12 × 10⁻¹⁶ m. Substituting scalar twist or chord values would therefore alter the trailing edge. The geometry adapter supplies only the flat coordinates. A regression checks that face construction and the lifting-line solve use the stock AeroSandbox methods.

The synthetic reproducer is a mirrored, constant-chord wing with a short blend into each canted fin, a NACA 0012 section and −2° twist. Its stock 16-strip mesh gives four nonpositive Reynolds numbers, starting at strip 31 with Re = −70,054. Its 16-strip corrected minimum Re is 105,751 at the default core. Reducing the outer fin cant from about 86° to 71° and increasing the core parameter from 10⁻⁶ to 10⁻⁴ both leave the first bad stock Reynolds number unchanged. The fin-off control gives finite coefficients and identical leading and trailing edges with either mesher. The machine-readable report includes the nearest wake distance at the first invalid strip.

## Reproduction

Run in the locked project environment with AVL 3.52 on `PATH`. Supply the original Wing-Builder export directory `fw1-003-centre-long-nose-widest-tail15` for FW-1 candidate A. The script checks the section hash against its candidate manifest and records hashes for both inputs. It balances the same 0.700 kg, power-off load in all three models with the candidate's actual travel. This reference mass isolates the aerodynamic difference from equipment placement and installation loads.

```sh
uv run python -m tools.fw_ll_fin_regression /path/to/fw1-003-centre-long-nose-widest-tail15 \
  --output tools/data/fw_ll_fin_regression.json
```

The report uses one warm flight condition at 12 m/s. Each solver uses the bare main-wing reference area and MAC, with the full finned geometry for the primary comparison. The physical root leading edge is offset from the bundle datum by −35.191 mm in x. CG values 106 and 203 mm in this comparison are measured from the physical root leading edge. AVL's raw `Xnp` and the LL `neutral_point_x_m` are in bundle coordinates. The report also provides neutral points explicitly measured from the physical root leading edge.

## Panel witness and neutral-point sensitivity

At α = 3° and 16 strips per interval, the first invalid strip on A is 671 on the right half, the last strip of zero-based interval 41 in the fin blend. Across that strip, starboard y advances 0.04637 mm along the leading edge and retreats 0.06128 mm along the stock trailing edge. The corrected trailing edge advances 0.04477 mm. That sign reversal locates the fold independently of the vortex calculation. The stock freestream projection is about −0.7705 at the strip. Changing vortex regularization cannot change that input to NeuralFoil.

Use the 1–5° secant at a common physical CG of 106 mm and zero elevon to compare the stability slopes independently of trim. Positive x is aft. The lift and pitching-moment derivatives are per degree.

| Geometry | Model | ΔCL/Δα | ΔCm/Δα | Neutral point from root LE |
| --- | --- | ---: | ---: | ---: |
| Finned | AVL | 0.08288 | −0.01755 | 161.79 mm |
| Finned | LL-8 corrected | 0.07688 | −0.02219 | 182.02 mm |
| Fin off | AVL | 0.06709 | −0.01050 | 147.21 mm |
| Fin off | LL-8 stock | 0.06509 | −0.01580 | 169.94 mm |

The finned LL neutral point is 20.23 mm aft of AVL, or 7.68% of the 263.43 mm MAC. Removing the fins increases that difference to 22.73 mm, or 8.63% MAC. The steeper pitching-moment slope in LL persists with the fins removed. In a separate diagnostic run, setting only NeuralFoil's sectional `CM` output to zero kept the lift slope identical and moved LL-8's neutral point forward by just 0.48 mm on the finned wing and 0.70 mm on the bare wing. Most of the neutral-point disagreement lies in the force distribution and moment arms produced by the two solvers. LL uses sectional polars for circulation and evaluates forces on its bound vortex legs. AVL uses an inviscid chordwise lattice. The finned secants also give a zero-lift pitching moment of +0.02075 for AVL, +0.00066 for LL-8, and +0.00533 for LL-8 with the sectional `CM` suppressed. This difference in the pitch offset affects the amount of elevon needed to trim.

## Matched-lift trim

At the 185 mm root-referenced CG, all three production trim calls balanced the common weight at 12 m/s within the installed ±20° travel. LL-8 needs 4.24° less trailing-edge-down command than AVL, while LL-16 needs 5.66° less. Both exceed the 2° diagnostic comparison band. The LL-16 command differs from LL-8 by 1.42°.

| Solver | α | Elevon | Neutral point from root LE | Δ Xnp vs AVL | Normal residual | Pitch residual |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AVL | 1.938° | +8.538° | 161.986 mm | 0% MAC | −4.65 × 10⁻⁵ N | 0 N·m |
| LL-8 | 3.204° | +4.296° | 181.875 mm | +7.55% MAC | −1.36 × 10⁻⁶ N | −2.77 × 10⁻⁸ N·m |
| LL-16 | 3.601° | +2.876° | 183.477 mm | +8.16% MAC | −1.43 × 10⁻⁶ N | −9.42 × 10⁻⁸ N·m |

At 106 mm root-referenced CG, AVL reaches equilibrium at −8.778°. LL-8 and LL-16 both reach the −20° stop and remain unresolved. The best LL normal/pitch residual pairs are −0.463 N and −0.377 N·m at 8 strips, and −0.478 N and −0.380 N·m at 16 strips. At 203 mm, AVL trims at +12.453°. Both LL meshes reach the +20° stop and remain unresolved, with residual pairs of −0.0135 N and +0.0393 N·m at 8 strips, and −0.00956 N and +0.0303 N·m at 16 strips.

## Coefficient matrix

Stock LL-8 gave finite CL, CD and Cm at all 12 points. Stock LL-16 returned NaN for all three coefficients at all 12 points. Corrected LL gave finite CL, CD and Cm and positive section Reynolds numbers at all 24 independent points. At the warm 3° baseline point, the first invalid strip on A had Re = −92,285 and lay 0.00973 mm from the nearest +x wake. Increasing the core parameter kept the invalid projection and Reynolds number unchanged. The real fin-off control returned finite coefficients at both meshes.

The complete input hashes, AeroSandbox 4.2.10 and NeuralFoil 0.3.3 versions, AVL 3.52 executable hash, coefficient cases and trim residuals are recorded in the [numerical evidence](../tools/data/fw_ll_fin_regression.json).

The stock-solver follow-up ran all 24 coefficient points inside an evaluation runtime using AeroSandbox's released `LiftingLine` class. All 72 lift, drag and pitching-moment coefficient values matched the archived values exactly. The minimum local Reynolds number across the matrix was 21,990 at 8 strips and 21,982 at 16 strips. The same geometry also reproduced the normal-force and pitch-moment residuals at both archived 185 mm matched-trim states within 8 × 10⁻¹⁶ in their reported units. The 24-point check took 112.07 seconds using one native thread. [Stock-solver coefficient results](../tools/data/fw3-runtime/A-stock-ll-matrix.json)

## Check on the refined A export

The genuine 116-section main wing and its 24-section open fin were also checked after Wing-Builder refined the centre sampling. At 12 m/s, 3° angle of attack, −5° symmetric elevon and a CG 106 mm aft of the root leading edge, both full meshes returned finite coefficients. Every strip had a positive local Reynolds number.

| Strips per interval | Panels | CL | CD | Cm | Minimum local Re |
|---:|---:|---:|---:|---:|---:|
| 8 | 2,208 | 0.137452 | 0.017861 | −0.034246 | 24,124 |
| 16 | 4,416 | 0.140829 | 0.017804 | −0.035274 | 24,115 |

Each mesh ran in a fresh process with one native thread. The archived A matrix above covers the original issue geometry. This additional point checks that the repaired fin mesh also works with the denser producer output. [Frozen export identity and measured coefficients](../tools/data/fw3-runtime/A-refined-ll.json)
