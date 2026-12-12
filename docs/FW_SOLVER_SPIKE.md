# FW-0 tailless solver investigation

This is the solver record for [FW-0 item 2](PLAN-FLYING-WING.md#4-fw-0-spike-gate-before-anything-else). The fixture isolates solver behaviour. For FW-2 the designer provisionally authorized full-wing AVL for static margin and pitch trim, with trim and recommended CG open when the independent comparison was unresolved or outside the model bands. The FW-3 rule below supersedes that gate for wings with tip fins. FW-4 CFD validation remains external.

## Reproduce

From an Optimizer checkout with the locked environment and MIT AVL 3.52 installed:

```sh
uv sync --locked
OPENBLAS_NUM_THREADS=1 uv run python tools/fw_solver_spike.py --avl /path/to/avl > fw-solver.json
uv run pytest -q tests/test_fw_solver_spike.py
```

The tests use `avl` from PATH or `~/.local/bin/avl` and skip the real AVL test if neither is available. The probe prints density, mesh and core results, and solver residuals as JSON. The [measured record](../tools/data/fw_solver_spike.json) combines the main run and the two follow-up sweeps for the direct W5 threshold and stall sensitivity. This run used Ubuntu WSL2, Python 3.12, AeroSandbox 4.2.10 and the [MIT AVL 3.52 double-precision build](https://web.mit.edu/drela/Public/web/avl/) compiled with GNU Fortran 16 and its bundled LAPACK subset. All loads and moments are about the same CG unless otherwise noted. Positive elevon deflection moves the trailing edge down.

## Fixture and methods

- 1.10 m projected span at 75° fin cant with a 1.04 m main wing, 25° leading-edge sweep, 0.32 m root chord and 0.16 m tip chord. Both main-wing panels use MH 45, with linear washout reaching 3° at the tip and an elevon over 40–100% of the main-wing semispan. The elevon hinge is at 78% chord. The 90 mm symmetric NACA 0008 fins join the main wing through the next section of the same surface. All runs use main-wing reference area, span and MAC.
- A 0.70 kg flight mass and CG nominally 8% MAC ahead of AVL's neutral point. Both days use ISA pressure at 150 m with the plan's 20 °C and 0 °C temperatures. Launch uses 1.2 times that day's neutral-elevon stall speed. Cruise is 12 m/s and the fast diagnostic point is 18 m/s. Neither speed depends on a propeller model. This isolated fixture evaluates aerodynamic power-off trim and supplies no installed thrust, CG station range, or full-roll command.
- The lifting line uses the Optimizer's NeuralFoil model and core settings. Residuals come from a nonlinear solve of required CL and zero Cm with ±20° physical travel. A remaining force or moment residual is reported as an unsuccessful trim, including when a solution runs into a travel bound. The local static margin is minus the Cm slope against CL over ±0.5° around the reported point, with the control held fixed. Valid margins at trim require a matched root.
- AVL uses a continuous lattice with spanwise panels on every section interval. The AeroSandbox export puts one pitch and one roll CONTROL card at each endpoint of the controlled interval and no cards on root, blend or fin. The symmetric pitch card has SgnDup +1, and roll uses −1. AVL balances lift at zero Mach, while pitch is solved for zero Cm. At launch the probe solves Cl = 0 at both signs of pb/2V = 0.07 using the main-wing reference span. It also estimates the roll rate at both differential travel limits for comparison. The available differential command is 20° minus the absolute symmetric pitch command.
- The main-wing-only stall calculation directly uses the MVP first-section implementation. It fits each strip's loads at two attached-flow angles, using that strip's NeuralFoil cl_max and Reynolds number to locate stall, with the MVP section multiplier of 1.0. The elevon mid-span ratio is interpolated between strip centres. The neutral first-section calculation sets the three-speed test's launch point. Holding AVL launch trim during a second stall calculation measures the sensitivity to the neutral assumption.

## Pitch authority alternatives

1. **Full-geometry AVL for W2–W6 and the CG screen.** Use the full continuous geometry for pitch stiffness, zero-lift moment, matched-lift control effectiveness and roll. Apply installed thrust and its moment for power-on trim. Keep the W2 ±3 percentage-point MAC and W3 ±2° pitch bands. W4 must include the pitch band in travel accounting in the adverse direction for each elevon.
2. **Lifting line with a section-level viscous correction.** This experiment preserves LL circulation, adds the difference in section quarter-chord Cm between the standard polar and the physically rotated flap polar at the same local cl, and sums the moment contributions by projected dynamic pressure, strip area and chord. It tests the local flap-moment omission. Zero deflection leaves the original wing moment in place. The rotated coordinates approximate a sealed hinge and NeuralFoil provides a prediction, with no as-built hinge gap or measured section data.
3. **Calibrated lifting line.** Fit a Cm offset and a Cm-per-degree increment to neutral Cm and the matched-lift pitch slope of the full AVL shape at warm cruise. Apply that fixed pair to the bare-wing LL at both temperatures and all three speeds. This leaves the LL lift and stability derivative in place and uses a single point of calibration.

The chosen route sets a testable prediction for FW-4. The CFD ±2.5° angles at neutral elevon can compare Cm and the neutral-point slope. A small matched angle and deflection perturbation in CFD would help distinguish the control slopes, subject to the designer-approved scope. Until an independent check exists, the fixture establishes sensitivity and disagreement between models.

## Approved FW-3 authority for wings with tip fins

Full-geometry AVL governs W2 static margin, the pitch trim used by W3 and W4, and W5 launch roll and the recommended CG. Apply W2's ±3 percentage-point MAC band and the ±2° pitch band. W4 derives one differential command across the required trim cases. W5 directly solves both signed launch helix targets within that command and the installed stops. The same command bounds W5 throughout the CG scan. Missing required AVL trim, installation, power or case data leaves the affected checks open.

Reported flights carry same-geometry lifting-line meshes at 8 and 16 strips, their validity, residuals and differences from AVL where available, and reasons when unresolved. These are diagnostic under the FW-3 authority. The bare-main-wing lifting-line result is separately labelled and W7 still uses its first-section stall method. W6 retains its AVL rule. Wings without tip fins keep the existing comparison gate. [Designer ruling](https://github.com/M0ooBot/Optimizer/issues/14)

## Archived provisional FW-2 authority

Use full continuous-wing AVL provisionally for W2 static margin and the symmetric trim that feeds W3 and W4 and constrains the recommended CG. Use the same AVL geometry for W5 and W6 as planned. Retain the stripped main-wing LL for aerodynamic and load evidence and the W7 calculation, explicitly labelling the omitted blend and fins. Even when the main-wing LL converges, its different geometry means it cannot stand in for a like-for-like W2 cross-check.

Keep the W2 and W3 bands and the FW-2 acceptance checks as written. Show AVL's calculated static margin and the band alongside the same-CG LL result and solver validity. For this fixture, an unusable or out-of-band like-for-like LL cross-check leaves W2 and a recommended CG **open**. W3/4 and any W5 result based on their pitch-trim command can be shown as provisional numerical screens. They stay **open** when a credible alternate pitch model exceeds the ±2° allowance, has unresolved validity, or the required cases are missing. In particular, this fixture lacks installed thrust and a pack CG envelope. Agreement with a calibration trained on AVL does not close any of those checks. W6 remains an AVL-only judgment as specified. The W7 result is a model prediction and FW-4 checks whether separation starts near its indicated station.

FW-4 should assess AVL's predicted neutral-elevon Cm level and slope about the selected CG alongside the planned LL comparison. A control slope from CFD requires a comparable deflected case. If the existing FW-2 3% MAC acceptance test cannot be met with a suitable, independently checked fixture, its handling requires a designer decision before accepting FW-2. The fixture's provisional AVL numbers do not justify relaxing the acceptance test.

## Solver measurements

The neutral point used to set the fixture CG was 172.50 mm from root LE and the CG was 152.59 mm from root LE. Main-wing MAC was 248.89 mm and reference area 0.2496 m².

### Fin and mesh behaviour

The neutral-elevon comparison at warm cruise uses α = 1° and 5° for the LL slope, and α = 3° for the local AVL derivative. Values are static margin in percent MAC. Each LL column is ordered 4 / 8 / 16 strips per section. A dash marks nonfinite coefficients.

| Fin cant | Full geometry AVL | LL core 10⁻⁶ m | LL core 10⁻⁴ m |
|---|---:|---:|---:|
| Removed | 3.90 | 9.65 / 10.71 / 12.05 | 9.64 / 10.05 / 10.28 |
| 60° | 9.17 | — / 14.61 / 15.72 | — / 14.02 / 14.32 |
| 75° | 8.04 | — / 15.51 / 14.44 | — / 12.71 / 12.99 |
| 84° | 7.37 | — / — / 13.55 | — / — / 12.11 |
| 89° | 7.02 | — / reversed slope / — | — / 11.35 / — |

At the 75° fin junction and α = 5°, the first blend strip of the 4-strip mesh spans y = 520.0–521.0 mm. Its chord-normal freestream projection is −0.00334, giving negative section Reynolds number and NaNs in NeuralFoil. At 1° that projection is +0.01827 and the solve is finite. Changing the core alters the vortex influence and can recover individual cases. It leaves the negative projection and the across-mesh failure in place. At 89° the 8-strip default-core lift fell from CL +0.068 at α = 1° to −0.492 at 5°. The 75° fin shifts AVL's neutral point aft by 10.31 mm or 4.14% MAC relative to the bare wing. The respective geometry needs to be stated alongside any static margin.

AVL completed the entire cant sweep. Cnβ rose from 0.0191 per rad at 60° to 0.0271 at 89° (fins off 0.00044). Clβ ranged from −0.0974 at 60° to −0.0770 at 89° (fins off −0.0056). At trimmed cruise Cnβ was 0.02235 warm and 0.02245 cold, below W6's 0.04 floor even on the upper edge of its ±25% band. Clβ was −0.1122 and −0.1098. An independent AVL warm cruise check increased the spanwise strip counts by 25% (rounded) and chordwise panels from 12 to 15. Trim moved from −1.93° to −1.91°, margin from 8.356% to 8.348% MAC and Cnβ from 0.02235 to 0.02195 per rad at that point.

### Matched-lift trim and pitch authority

The three bare lifting-line meshes cannot be treated as a trim convergence sequence at launch or warm cruise. The stock 8-strip bare LL finds no matched root at either launch or cruise on either day in the bounded solves. Its warm cruise least-squares solution hits −20° with Cm residual −0.00713. The 4-strip bare LL does find a cold cruise root at −18.13°. At the fast point all three bare meshes trim, but differ materially even at the same CG. The warm margins are 13.60/13.86/14.47% MAC, while the cold margins are 15.52/15.85/16.30% MAC. Full-wing default LL at 4 strips produces nonfinite results on all six runs. The 8-strip legacy-core full wing has finite coefficients and leaves unmatched residuals at all four launch and cruise points. At the fast point it trims at −8.07° warm and −6.15° cold, with 15.66% and 17.72% MAC margin.

| Day | Case | Speed (m/s) | CL | AVL α | AVL elevon | AVL margin (% MAC) | Bare LL elevon, 8 strips | Calibrated LL elevon |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Warm | Launch | 9.211 | 0.5483 | 9.83° | −4.59° | 8.79 | Unmatched | −5.02° |
| Warm | Cruise | 12.000 | 0.3230 | 6.12° | −1.93° | 8.36 | Unmatched | −1.94° |
| Warm | Fast | 18.000 | 0.1436 | 3.21° | +0.07° | 8.06 | −9.18° | +1.27° |
| Cold | Launch | 8.759 | 0.5649 | 10.10° | −4.79° | 8.82 | Unmatched | −5.27° |
| Cold | Cruise | 12.000 | 0.3010 | 5.76° | −1.68° | 8.32 | Unmatched | −1.59° |
| Cold | Fast | 18.000 | 0.1338 | 3.05° | +0.18° | 8.05 | −7.25° | +1.78° |

With a limit of 20°/3 and ±2° model band, the largest magnitude that clears W3's full band in a single numerical screen is 4.667°. The nominal warm launch AVL value clears it narrowly and the cold case falls in the band overlap. No pack CG extremes or powered cases have been substantiated.

At warm cruise's matched CL = 0.3230, the full AVL geometry gives neutral Cm = −0.01415 and dCm/dδ = −0.00732 per degree. Bare LL at 8 strips gives −0.04137 and −0.00180 per degree. At CL = 0 with neutral elevons the values are +0.01198 and −0.00344 respectively. The section-level correction increases the warm cruise slope to −0.00541 per degree and leaves its neutral moment unchanged. The correction gives matched warm/cold cruise deflections of −9.60°/−8.65°, and fast deflections of −3.74°/−2.90°. Its warm cruise trim is 7.67° away from AVL and exceeds W3's nominal allowance. At launch on both days, the solve reaches a strip outside the attached part of the deflected polar, leaving those cases unresolved. The calibration adds +0.02722 to Cm and −0.00552 per degree to the pitch slope. Its six trim commands land within 1.60° of AVL, but its same-control static margin is as high as 16.45% MAC at the warm fast point where AVL gives 8.06%.

### Roll and first-section stall

The direct W5 calculation at |pb/2V| = 0.07 requires 5.773° warm and 5.780° cold of differential command in either direction. Increasing the pitch magnitude by 2° uses the adverse end of the W3 band. At that setting differential commands of 5.781° warm and 5.789° cold balance Cl, against 13.412° and 13.207° of travel available respectively. The largest physical command to one elevon is 12.369° warm and 12.582° cold. Both days clear the numerical W5 screen at the fixture CG using the provisional pitch model. A configured full-roll mix still needs W4 evidence.

At maximum differential the calculated helix magnitude is 0.18689 warm and 0.18418 cold, with sides swapping for opposite roll. These values exceed AVL's recommended quasi-steady range |pb/2V| < 0.10. The W5 screen uses the direct calculation at 0.07. Near neutral differential command, Cl per degree of differential is −0.00599 warm and −0.00598 cold. Cn per degree is −0.00052 and −0.00054, provisionally proverse at these operating points. [MIT AVL documentation](https://web.mit.edu/drela/Public/web/avl/)

| Day | Holding elevon | LL strips/section | Stall (m/s) | First station from centre | Semispan fraction | Elevon-mid cl/cl_max |
|---|---|---:|---:|---:|---:|---:|
| Warm | Neutral | 4 | 7.330 | 419 mm | 0.806 | 0.967 |
| Warm | Neutral | 8 | 7.491 | 449 mm | 0.863 | 0.964 |
| Warm | Neutral | 16 | 7.676 | 437 mm | 0.841 | 0.956 |
| Warm | AVL launch pitch | 16 | 7.666 | 409 mm | 0.787 | 0.975 |
| Cold | Neutral | 4 | 6.972 | 419 mm | 0.806 | 0.980 |
| Cold | Neutral | 8 | 7.113 | 449 mm | 0.863 | 0.982 |
| Cold | Neutral | 16 | 7.299 | 437 mm | 0.841 | 0.972 |
| Cold | AVL launch pitch | 16 | 7.309 | 409 mm | 0.787 | 0.978 |

The first-stall prediction fails the W7 location and elevon-load thresholds on both days even though the nominal prediction is below 8.0 m/s on the warm day. The MVP ±10% section maximum-lift sensitivity gives 7.348–8.051 m/s at warm neutral and 6.985–7.662 m/s at cold neutral, both at the same 437 mm strip. The warm speed range overlaps the threshold. At 0.3 taper the 3° washout moves the warm critical station from 93.1% to 88.9% of semispan. Both are still outboard. In cold air the governing strip stays at 88.9% with and without washout.
