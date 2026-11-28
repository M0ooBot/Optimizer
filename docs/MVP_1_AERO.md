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

The review's H1 case uses the design record's pre-trial plain wing at
1.588 kg in sea-level ISA. The diagnostic model has a 2 m projected span,
300/200 mm chords, 3° dihedral, zero washout and the AeroSandbox SD7037
profile. It uses the database profile directly. The printed trailing-edge
modification and final WingBuilder geometry are still to be evaluated.
A second configuration adds the design record's provisional 0.130 m²,
40° NACA 0009 V-tail with approximately 0.75 m arm and neutral control.
Both sweeps balance vertical lift against weight at each angle of attack
without solving pitch balance or adding thrust.

The Schrenk station estimate reports 6.513 m/s and a projected-wing
lift coefficient of 1.199. The lifting-line results at the sampled
whole-aircraft lift peak (12°) are:

| Geometry | Panels per interval | Level-lift speed (m/s) | CL | Highest strip load / local CL max | Highest circulation CL / local CL max |
|---|---:|---:|---:|---:|---:|
| Wing | 4 | 7.032 | 1.028 | 0.802 | 0.844 |
| Wing | 8 | 7.083 | 1.014 | 0.805 | 0.843 |
| Wing | 16 | 7.110 | 1.006 | 0.899 | 0.842 |
| Wing and neutral V-tail | 4 | 6.850 | 1.084 | 0.804 | 0.847 |
| Wing and neutral V-tail | 8 | 6.906 | 1.066 | 0.807 | 0.846 |
| Wing and neutral V-tail | 16 | 6.937 | 1.057 | 0.902 | 0.844 |

The strip load uses the lift component of Kutta–Joukowski force with
freestream dynamic pressure and panel chord. The circulation coefficient
uses the solver's freestream and chord-normal normalization. Both use the
panel's AeroSandbox Reynolds and Mach inputs to evaluate the NeuralFoil
limit. Beyond the peak, aircraft lift coefficient and strip ratios both
fall. Across the 8–24° sweep the highest strip ratio is 0.902, and the
highest circulation ratio is 0.848. Both stay below even the 0.95 fraction
used by the Schrenk estimate.

The current AeroSandbox lifting-line solver solves circulation with a
linear induced-angle correction at a fixed 2π section lift slope. It
evaluates NeuralFoil at the resulting local incidence for profile drag and
pitching moment. For this test the resulting load reaches a turnover
before any strip reaches its local NeuralFoil maximum. A validated
first-section method requires a plan decision on the section load
definition, the attached-flow branch and treatment of pitch trim, plus a
solver that can establish the crossing with mesh and polar checks. The
Schrenk estimate is labeled as an unvalidated diagnostic. The speed at
whole-aircraft lift turnover is a separate observation.

Reproduce with
`OPENBLAS_NUM_THREADS=1 uv run --locked python tools/mvp_stall_sensitivity.py`.
