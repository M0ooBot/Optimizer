# B19 cruise drag, power and pitch

The comparison uses the exact frozen B19 export, 0.2557684742 m² reference area, 0.2911011777 m MAC, and warm forward grid point. Mass is 0.9191957732 kg and the nose-up pitching moment is about the frozen CG at (0.3064936194, 0, 0.0074930102) m in AeroSandbox axes. The air density is 1.1828451563 kg/m³. All rows assume the original uncut wing, zero sideslip, and no propeller slipstream. The powered rows include installed thrust and its pitching moment. No calibration was made against the CFD or adapter estimates, and 16 m/s was held out. [Frozen input and holdout contract](../baseline/manifest.json)

## Drag and power methods

The production path balances normal force and pitch with full-geometry AVL. It uses the drag from the bare main-wing lifting-line mesh, with eight subdivisions per section interval and the production control treatment and NeuralFoil settings. The drag decomposition in the scorecard comes from projecting the instrumented native LL8 inviscid and profile forces into the wind axis. The reported full-aircraft lift and moment remain from AVL. The LL8 native lift and moment are available for the bare-wing comparison.

The experiment substitutes AVL's Trefftz-plane induced drag and one independently integrated NeuralFoil profile term. The AVL viscous drag cards contribute zero and the near-field vortex-lattice drag is retained as a check. The same frozen exported profiles, local chords and hinge intervals feed the polar. The local lookup inverts NeuralFoil lift on the increasing branch around zero section incidence at the AVL strip coefficient, local Reynolds number and Mach. Every strip outside that branch remains unresolved in the total. The confidence and the fraction of area outside the measured clean MH45 Reynolds range are diagnostics. The measurements do not cover B19's thickness variants, deflected elevons, tip blends or fins.

- The streamwise convention uses AVL `cl`, local chord, freestream speed and `qA` for strip drag.
- The perpendicular convention uses AVL `cl_norm` with the projected chord and speed. The profile force uses perpendicular dynamic pressure and its projection into the wind axis. Together they give `qA(V_perp/V)^3`. The local lift and Reynolds number change as well as that force factor. This sensitivity tests the dependence on strip convention.
- Bare budgets use the main wing alone. Finned budgets include tip-blend and fin profile contributions and the induced effect of their coupled lattice. The profile table divides the contributions at the frozen fin-joint span. Viscous junction and installation drag remain unestimated. Propeller wash, exposed motor and propeller drag, surface irregularities, and the eventual cutout need separate evidence.

Both power tracks use the same installed propeller, motor, ESC, battery and expected 2 W avionics load. Endurance is the usable pack energy divided by chemical power, including internal pack loss. At each fixed attitude, the recorded thrust, normal force and moment remain those of the shared state. Power to overcome the calculated drag alone is shown as a separate fixed-attitude estimate. Its ±0.005 CD cases are the predeclared decision sensitivity, with no acceptance threshold implied. Matched-normal-force cases hold the symmetric command and installed thrust and adjust angle. Independently retrimmed cases iterate drag, thrust and full AVL normal and pitch balance through the production power model.

## Powered comparison

**Verdict · retain the production drag and installed power path.** The streamwise AVL hybrid remains experimental. Independently retrimmed speed points differ from production by 0.019 W at 12 m/s and 0.009 W at 16 m/s. The hybrid lowers induced drag and adds profile drag from the tips. Its total drag agrees with the production surrogate while the contributions differ. The perpendicular section convention leaves the 12 m/s powered point incomplete and changes electrical power by 3.15 W at 16 m/s. The clean MH45 measurements and available whole-wing tests leave B19's absolute drag and endurance unresolved. [Cruise scorecard](b19-cruise.json) · [Measured-wing evidence](../tunnel/README.md)

| Speed (m/s) | Independently retrimmed drag path | Angle / elevon (deg) | Drag (N) | Thrust (N) | Electrical power (W) | Endurance (min) |
|---|---|---:|---:|---:|---:|---:|
| 12 | Production LL8 | 5.8981 / +4.7451 | 0.51874 | 0.52150 | 17.414 | 49.188 |
| 12 | AVL + NeuralFoil streamwise | 5.8981 / +4.7456 | 0.51769 | 0.52044 | 17.395 | 49.241 |
| 12 | AVL + NeuralFoil perpendicular | Unsupported | | | | |
| 16 | Production LL8 | 3.4522 / +6.8081 | 0.67214 | 0.67336 | 28.379 | 30.131 |
| 16 | AVL + NeuralFoil streamwise | 3.4522 / +6.8083 | 0.67175 | 0.67297 | 28.370 | 30.140 |
| 16 | AVL + NeuralFoil perpendicular | 3.4496 / +6.8287 | 0.53111 | 0.53208 | 25.228 | 33.911 |

All reported retrims close normal force to within 0.00043 N, axial force to within 2 × 10⁻¹⁴ N, and pitch to within 0.000035 N m in the independent high-precision AVL reports. The 12 m/s production replay matches the archived powered state in every checked trim and power value. The 16 m/s held-out case uses the same frozen forward CG. The prescribed aft-CG W3 fast condition remains a separate check.

### Shared powered states

The nominal 12 m/s state has normal residual −0.000428 N and pitch residual +0.0000341 N m in the high-precision force reports. The streamwise experiment leaves +0.001059 N axial excess at the same production thrust. At 16 m/s the common normal and pitch residuals are −0.000264 N and +0.0000328 N m. The streamwise axial excess is +0.000397 N and the perpendicular excess is +0.141570 N. Matching normal force with elevon and thrust held changes angle by less than 0.0002° at either speed. [Fixed and matched-normal rows](b19-cruise.json)

| Speed (m/s) | Drag budget at shared powered state | Native aerodynamic lift (N) | Induced or inviscid drag (N) | Main-wing profile (N) | Tip blend and fin profile (N) | Total drag (N) |
|---|---|---:|---:|---:|---:|---:|
| 12 | Bare LL8 surrogate used by production | 5.038 | 0.25288 | 0.26586 | | 0.51874 |
| 12 | Bare AVL + NeuralFoil streamwise | 7.074 | 0.21146 | 0.24052 | | 0.45198 |
| 12 | Finned AVL + NeuralFoil streamwise | 8.960 | 0.18877 | 0.24175 | 0.08716 | 0.51768 |
| 16 | Bare LL8 surrogate used by production | 6.517 | 0.25254 | 0.41960 | | 0.67214 |
| 16 | Bare AVL + NeuralFoil streamwise | 8.128 | 0.16882 | 0.38093 | | 0.54975 |
| 16 | Finned AVL + NeuralFoil streamwise | 8.973 | 0.15859 | 0.38157 | 0.13158 | 0.67174 |
| 16 | Finned AVL + NeuralFoil perpendicular | 8.973 | 0.15859 | 0.29885 | 0.07312 | 0.53057 |

At 12 m/s the perpendicular convention lacks a lift-matched increasing polar branch on 42 strips at the shared powered state and 44 strips at the power-off seed of its retrim. The shared powered refusals span 60.16–97.66 mm on each half, where the projected section CL is 1.24–1.42. At the 16 m/s powered state, the lowest projected section Reynolds number is about 23,300. For the streamwise alternative, about 15.4% of strip area at 12 m/s and 23.7% at 16 m/s sit outside the clean MH45 drag-test Reynolds range. The stock MH45 benchmark gives a NeuralFoil mean matched-lift drag bias of −0.00092 and MAE of 0.00169 across 32 clean-section observations with joint solver coverage. Those sectional scores establish the scale of the stock polar comparison. The installed uncertainties include the swept and deflected section polars, transition, and viscous junction and installation drag. [Cruise scorecard](b19-cruise.json) · [MH45 measurements and B19 section sensitivities](../sections/README.md)

The predeclared ±0.005 CD corresponds to ±0.109 N at 12 m/s and ±0.194 N at 16 m/s, or ±1.31 and ±3.10 aerodynamic watts respectively. Propagated through the installed power model at the production trim attitude, the 12 m/s interval is 15.52–19.34 electrical W and 44.28–55.19 min. At 16 m/s it is 24.07–32.79 electrical W and 26.06–35.55 min. All evaluated powered rows and those sensitivity endpoints clear the eight-minute design target under the model assumptions. The propeller operating point uses the catalog's wind-tunnel table and a 14.31456 Wh usable pack budget. [Sensitivity rows](b19-cruise.json) · [W11 target](../../../PLAN-FLYING-WING.md)

### Geometry, discretization and lift matching

![B19 drag versus lift at 12 and 16 m/s](b19-drag-versus-lift.png)

The upper panels use finned AVL lift for all three drag curves, including the production LL8 drag surrogate. The lower panels use each solver's own bare-wing lift. Sweep curves hold the 12 m/s power-off symmetric command of +4.86756°. Diamonds are independently powered trim points. The purple curves end where the increasing section polars cease to cover the demanded perpendicular lift.

On the bare wing, comparing at five matched lift values over the common computed lift interval gives a mean AVL streamwise drag difference of −0.127 N at 12 m/s, across 1.51–6.25 N of lift, and −0.213 N at 16 m/s, across 2.49–11.12 N. The worst differences are 0.256 N and 0.448 N respectively. These are paired numerical differences on the same geometry. [Common bare-lift samples](b19-bare-matched-lift.json)

At the 12 m/s shared powered state, the 12-chordwise, 380-strip full baseline gives 0.517677 N of streamwise hybrid drag. Increasing to 13 chordwise panels gives 0.517362 N on the same strips. Increasing to 404 strips gives 0.518821 N at 12 chordwise panels. The largest change is 0.00114 N or about 0.000053 CD, comparable to the difference between the two drag paths at this point. The stock executable's 5,000-vortex limit restricts both refinements. Extending the perpendicular NeuralFoil sweep from its original −14° to +16° interval to −20° through +24° recovers zero of the 42 missing strips at the shared powered state. [Mesh and closure checks](b19-cruise.json) · [Polar-range audit](b19-profile-range-audit.json) · [Raw AVL and profile-strip data](b19-cruise-raw.tar.gz)

## Other solver coverage

The native adapter comparison holds the frozen 12 m/s power-off attitude, 5.89444° and +4.86756° elevon, at both speeds. The forward CG is the same and the normal residual is aerodynamic lift minus the 9.01423 N weight. With zero thrust, the aerodynamic pitching moment is also the pitch residual. The 16 m/s values have the 12 m/s commands held, so they do not represent 16 m/s equilibrium. [Native cases and failure records](../adapters/scorecard.csv)

| Geometry and native method | Speed (m/s) | Drag (N) | Normal residual (N) | Pitch residual (N m) |
|---|---:|---:|---:|---:|
| Bare VSM | 12 | 0.549 | −1.977 | +0.060 |
| Bare VSM | 16 | 0.894 | +4.003 | +0.159 |
| Bare patched MachUpX nonlinear | 12 | 0.544 | −1.384 | +0.034 |
| Bare patched MachUpX nonlinear | 16 | 0.907 | +5.260 | +0.119 |
| Bare patched MachUpX linear | 12 | 0.553 | −1.013 | +0.060 |
| Bare patched MachUpX linear | 16 | 0.922 | +5.433 | +0.137 |
| Finned VSM | 12 | 0.603 | −0.190 | −0.115 |
| Finned VSM | 16 | 0.972 | +7.329 | −0.144 |

The finned VSM cases each logged 868 clipped polar queries. The 12 m/s local Reynolds number fell to 21,644, below the adapter polar-table floor of 35,000. Minimum local polar confidence was 0.012 at 12 m/s and below 10⁻¹¹ at 16 m/s. These rows have inadequate polar coverage for a drag verdict. The VSM integrated force is the sole drag total, with Trefftz drag recorded alongside it as a diagnostic. MachUpX reported 0.244 N and 0.376 N of bare nonlinear profile drag at 12 and 16 m/s and stopped when the finned strip-bound check failed. The flow5 coverage is the bare neutral 9.65 m/s sweep, with no corresponding 12/16 m/s deflected setup or retrim. For the adapters, the evidence is limited to a native force and moment comparison. No installed power or endurance test was recorded. [Adapter methods and scope](../adapters/README.md)

## Neutral pitch

The fresh full-wing AVL centre state at 12 m/s and 5.89444° with neutral elevons gives a neutral point at 321.882 mm aft of the geometry datum. The native derivatives give a 5.286% MAC static margin about the forward CG. The two flanking cases give a nose-up moment slope of −0.0048954 per degree. The body-normal-force secant gives a neutral point at 321.990 mm and a 5.323% MAC static margin. The wind-axis lift secant gives 321.874 mm from the same moments. The archived deflected power-off trim gives 322.226 mm. The common body-normal-force convention permits comparison with the CFD force projection. The ±3% MAC band is the study’s review trigger. [Centre and endpoint states](b19-neutral-pitch.json) · [Shared endpoint analysis](../cfd/b19-finned-12ms-avl.json)

| Neutral angle | Lift (N) | CL | Nose-up moment (N m) | Cm |
|---|---:|---:|---:|---:|
| 3.39444° | 1.53425 | 0.070435 | +0.25617 | +0.040400 |
| 5.89444° | 6.57594 | 0.301891 | +0.18145 | +0.028615 |
| 8.39444° | 11.62520 | 0.533695 | +0.10096 | +0.015923 |

The full neutral CFD pair at the same angles and CG gives a body-normal secant neutral point at 329.263 mm aft and a 7.822% MAC static margin. The neutral point is 7.273 mm or 2.50% MAC aft of the equivalent AVL secant, within the provisional review band. Its moment slope is −0.006816 per degree. At 8.39444° its Cm is −0.01251 while the AVL value is +0.01592. The pair uses a fully turbulent SA model on one finned grid. It provides a neutral-surface numerical comparison. Deflected trim and absolute pitching moment still require independent evidence. Retain AVL's pitch authority. [CFD force and moment secant](../cfd/comparison.json)

The [Ananda rectangular-wing experiment](ananda-avl-nf.md) tests the same drag augmentation against corrected tunnel measurements outside B19.

## Public screen runtime

The B19 development screen completed once cold and three times warm on the same Intel Core Ultra 9 285 WSL2 host. The client, server and their descendants were pinned to logical CPU 23, with one effective worker and one thread per native pool. Cold is the first request in a fresh MCP server process. The three warm requests reused that process and submitted the same frozen input. The normal OS page cache and concurrent study activity remained in place. The wall column is the complete `screen_design` round trip. [Timing and parity scorecard](b19-benchmark.json) · [Raw MCP returns and memory logs](b19-benchmark-raw.tar.gz)

| Trial | Public wall (s) | Numerical runtime (s) | AVL session attempts | Additional fresh AVL | LL calls | Lattice cache hits | Observed peak tree RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cold | 782.69 | 779.35 | 14 | 2 | 5 | 15 | 1,634, late samples |
| Warm 1 | 979.00 | 974.11 | 14 | 5 | 5 | 18 | 4,713 |
| Warm 2 | 1,059.12 | 1,054.23 | 14 | 6 | 5 | 19 | 5,103 |
| Warm 3 | 1,100.39 | 1,095.54 | 14 | 7 | 5 | 20 | 5,104 |

The warm median wall time was 1,059.12 s. The archived issue run recorded 14 AVL session attempts and five LL calls in 203.26 s, with an effective CPU limit of 18 and 11 peak case workers. Every repeat here returned exactly the archive's nine CG samples, W2 and W3 checks, and stall-day outcomes. Each also recorded one hit for shared trim, the power-off seed, the AVL session state and stationary state. The larger number of AVL calls comes from fresh fallback attempts. Calls with recorded fresh lattice writes took 86.25–96.00 s, consistent with a 45 s session timeout followed by fresh execution. The runtime record identifies the fallback sites and elapsed time. The session trigger itself is unavailable. [Original record](../baseline/b19-frozen.tar.gz) · [Per-stage and fallback sites](b19-benchmark.json)

The cold process-tree sampling started near the end of that run and covers its last 252 s. Warm samples span the complete corresponding requests, with individual peaks estimated by sampling every two seconds. Summed tree RSS can count shared pages more than once. GNU time measured a largest process RSS of 5,206 MiB across the suite. The public screen exercised the production workflow. The experimental drag budgets were timed per AVL case in the cruise scorecard and run outside this suite. [Memory and timing evidence](b19-benchmark-raw.tar.gz)

## Replay

Use the pinned solver environment and one compute core. Cruise and pitch replay verify every frozen file digest and the prepared input bindings before evaluating loads. The benchmark and the cruise replay use separate outputs. Run the following from the repository root after unpacking the [verified archive](../baseline/README.md).

```bash
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.aero29.cruise.replay --frozen /path/to/frozen --out /path/to/new-cruise
python -m tools.aero29.cruise.plot /path/to/new-cruise/b19-cruise.json /path/to/new-cruise
python -m tools.aero29.cruise.audit_profile /path/to/frozen /path/to/new-cruise \
  /path/to/new-cruise/b19-profile-range-audit.json
python -m pytest -q tools/aero29/cruise
```

The timing records measure complete requests through the public `screen_design` route.

```bash
/usr/bin/time -v -o /path/to/time.txt taskset -c 23 \
  python -m tools.benchmark_fw_screen mcp --suite development --repeats 4 --cpu-limit 1 \
  /path/to/frozen/inputs/designs /path/to/frozen/inputs/catalog flying-wing-1 b19 /path/to/screen-times.jsonl
python -m tools.aero29.cruise.benchmark report /path/to/screen-times.jsonl \
  /path/to/frozen/result.json /path/to/time.txt /path/to/benchmark-summary.json
```

Use `tools.aero29.cruise.benchmark monitor` with the benchmark client PID and fresh RSS output path to record per-screen process-tree memory alongside timing. The reducer accepts that output via `--memory-samples`.
