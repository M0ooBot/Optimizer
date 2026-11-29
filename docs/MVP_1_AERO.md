# Lifting-line regularization and mesh sensitivity

The frozen vtail_sample airframe has a plain wing and a V-tail. At 10.5 m/s,
1.8 kg and CG (0.476644, 0, 0) m, four lifting-line panels per interval
trimmed at 5.392117° alpha and −3.057811° ruddervator. The table holds both
angles fixed across meshes and radii for the center Cm and drag. The static
margin fits -dCm/dCL over trim alpha ±2° with the ruddervator held fixed and
includes the Munk fuselage gradient. The reference chord is the 0.201333 m
MAC. The run used sea-level ISA, AeroSandbox 4.2.10, and NeuralFoil 0.3.3
with its medium model.

| Panels per interval | Lifting-line parameter | Surface drag (N) | Cm | Static margin |
|---:|---:|---:|---:|---:|
| 4 | 1e-8 | 0.8272478 | +0.0000000 | 0.2238259 |
| 4 | 1e-6 | 0.8272478 | −0.0000000 | 0.2238259 |
| 4 | 1e-5 | 0.8272479 | −0.0000000 | 0.2238261 |
| 4 | 1e-4 | 0.8272506 | −0.0000040 | 0.2238406 |
| 8 | 1e-8 | 0.8312794 | +0.0007199 | 0.2161757 |
| 8 | 1e-6 | 0.8312794 | +0.0007198 | 0.2161759 |
| 8 | 1e-5 | 0.8312832 | +0.0007162 | 0.2161987 |
| 8 | 1e-4 | 0.8315276 | +0.0004851 | 0.2177379 |
| 16 | 1e-8 | 0.8335509 | +0.0014277 | 0.2101139 |
| 16 | 1e-6 | 0.8335533 | +0.0014211 | 0.2101612 |
| 16 | 1e-5 | 0.8337054 | +0.0011134 | 0.2123661 |
| 16 | 1e-4 | 0.8343962 | +0.0006134 | 0.2157968 |

Use 1e-6 for the kept lifting-line path. At 16 panels it moves the margin
by 0.000047 against the 1e-8 low-smoothing baseline, while 1e-5 and 1e-4
move it by 0.00225 and 0.00568 against a 0.002 tolerance. At 1e-6 the
4-to-16 panel change is 0.01366, so the fitted margin on this fixture
remains mesh-dependent even though radius sensitivity is small. Both
meshes retain positive local surface slopes, consistent with the
[FINDINGS §22.1 held-trim replay](FINDINGS.md#221-the-pitch-stiffness-sign-change-disappears-at-the-historical-points-held-trim).

AeroSandbox applies the parameter in terms involving different powers
of length, so it cannot be read as a physical vortex radius. The legacy
optimizer retains 1e-4 for the canted winglet case in FINDINGS §18. The VLM
continues to use its own library default. The mesh diagnostic now reports
Cm at both radii for each mesh, and also reports the static-margin change
against the same 0.002 tolerance when a reference chord is provided.

Reproduce the table with
`OPENBLAS_NUM_THREADS=1 uv run --locked python tools/mvp_core_sensitivity.py`.

## First-section stall investigation

The H1 decision uses the design record's pre-trial plain wing at 1.588 kg
in sea-level ISA. The fixture uses a 2 m projected span, 300/200 mm chords,
3° dihedral, zero washout, the database SD7037 profile and 0.500 m²
reference area. Modified airfoils and final WingBuilder geometry are
evaluated from the case geometry.

For each stall case the solver holds the candidate's control configuration
(neutral primary controls on normal exports) and runs at 0° and 4° on
the same mesh, atmosphere and model settings as trim. The reference speed for
these attached-flow runs is 1.25 times the speed required to support the case
weight at aircraft CL = 1. Each local geometric incidence must be on the
rising part of its section polar, with 1° clearance from each lift extremum
and a positive slope on either side across that interval. An out-of-range
panel is reported with its index and incidence. The two solves yield an intercept and slope for
each main-wing strip's local cl versus whole-aircraft CL. Circulation is
converted to a section coefficient with the same chord-normal freestream
normalization the solver uses internally. The whole-aircraft CL includes all
modeled lifting surfaces and uses the declared aircraft reference area. The
load fit therefore includes wing incidence and twist, aerodynamic interference
and the contribution of the held control setting to the total lift.

The stall solve varies speed until the largest ratio of local cl to local
cl_max reaches one. The denominator is the largest sampled NeuralFoil cl
on each strip's own blended foil, with that strip's effective controls,
Reynolds number and Mach number. The polar uses the chord-normal projection
from the 0° attached sample at the trial speed. The crossing names the
limiting wing mesh strip, and the comparison plot uses those same cl and
cl_max values. The approach calculation solves powered pitch trim separately
at the resulting approach speed. Pitch equilibrium at stall, propeller
slipstream and the stall behavior beyond the first section remain unassessed.

Expected cl_max uses the direct NeuralFoil polar. The spec's ±10%
maximum-lift-model band varies that limit once, by factors 0.90 and 1.10.
The historical 0.95 Schrenk factor is retained in the labelled Schrenk
cross-check and the retired optimizer.

### Independent nonlinear comparison

The independent reference solves the straight-wake lifting-line circulation
equations on 60 strips over the horizontally projected trapezoid. It omits
the fixture's small sweep and dihedral and uses the same NeuralFoil model
and atmosphere. NeuralFoil cl is evaluated at each section's geometric angle
minus the induced downwash angle on every nonlinear iteration. The solver
continues from attached flow to the first strip reaching its own cl peak,
and iterates speed to balance lift and weight at that crossing.

AeroSandbox 4.2.10 instead takes its section cl at geometric incidence and
applies a fixed 2π induced-angle correction to circulation. On this fixture,
the built-in lift polar turns over early and the strip cl values remain
below their polar limits across the turnover. This behavior was reproduced
on the clean wing and with the provisional neutral V-tail. At 12° the
8-panel wing reaches level lift at 7.08 m/s (CL 1.014) and the most loaded
strip reaches 0.843 of its local limit by the circulation definition.

| Method | Wing CL at first stall | Stall speed (m/s) | Speed difference from 60-strip reference |
|---|---:|---:|---:|
| Effective-angle lifting line, 60 strips | 1.280 | 6.303 | — |
| Effective-angle lifting line, 40 strips | 1.282 | 6.298 | −0.08% |
| Critical section, trim mesh of 4 panels per interval | 1.277 | 6.310 | +0.12% |
| Critical section, 8 panels per interval | 1.259 | 6.356 | +0.83% |
| Critical section, 16 panels per interval | 1.252 | 6.374 | +1.13% |
| Schrenk cross-check, factor 0.95 | 1.199 | 6.513 | +3.33% |

The predicted stall speed meets the 2% comparison tolerance on all three
trim meshes. The limiting location varies with mesh. The default model
reports the strip at 0.323 m from the centerline and the 60-strip reference
reports 0.477 m.

A separate polar at a common 8 m/s gives the high-lift reliability limit.

| Alpha (deg) | Effective-angle CL | AeroSandbox CL (4 panels) | AeroSandbox CL (8 panels) | AeroSandbox CL (16 panels) |
|---:|---:|---:|---:|---:|
| 7 | 0.871 | 0.863 | 0.850 | 0.844 |
| 8 | 0.948 | 0.918 | 0.905 | 0.898 |
| 12 | 1.188 | 1.025 | 1.011 | 1.003 |

At 7° the largest lift deficit across these meshes is 3.2%. By 8° it
reaches 5.3%, and by 12° it reaches 15.5%. The study uses aircraft
CL = 0.85 as the high-lift reliability limit for the built-in solver.
The check covers the center trim and the full ±2° derivative window used by
R5. For rotation, a negative starting moment at both reliable ground-attitude
control stops already fails the check. A positive starting moment that would
require excessive CL at the declared liftoff attitude remains conditional.
The limit comes from this fixture and serves as a conservative screen
for other candidates.

The [validation dataset](../tools/data/mvp_stall_validation.json) contains
the full polar and mesh results. The comparison used AeroSandbox 4.2.10
and NeuralFoil 0.3.3 with its medium model.

Run the independent cross-check and regenerate its dataset with
`OPENBLAS_NUM_THREADS=1 uv run --locked python tools/mvp_stall_validation.py --output tools/data/mvp_stall_validation.json`.
Replay the original turnover with
`OPENBLAS_NUM_THREADS=1 uv run --locked python tools/mvp_stall_sensitivity.py`.
