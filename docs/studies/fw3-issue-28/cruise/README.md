# B19 cruise drag, power and pitch

The comparison uses the exact frozen B19 export, 0.2557684742 m² reference area, 0.2911011777 m MAC, and warm forward grid point. Mass is 0.9191957732 kg and the nose-up pitching moment is about the frozen CG at (0.3064936194, 0, 0.0074930102) m in AeroSandbox axes. The air density is 1.1828451563 kg/m³. All rows assume the original uncut wing, zero sideslip, and no propeller slipstream. The powered rows include installed thrust and its pitching moment. No calibration was made against the CFD or adapter estimates, and 16 m/s was held out. [Frozen input and holdout contract](../baseline/manifest.json)

## Drag and power methods

The production path balances normal force and pitch with full-geometry AVL. It uses the drag from the bare main-wing lifting-line mesh, with eight subdivisions per section interval and the production control treatment and NeuralFoil settings. The drag decomposition in the scorecard comes from projecting the instrumented native LL8 inviscid and profile forces into the wind axis. The reported full-aircraft lift and moment remain from AVL. The LL8 native lift and moment are available for the bare-wing comparison.

The experiment substitutes AVL's Trefftz-plane induced drag and one independently integrated NeuralFoil profile term. The AVL viscous drag cards contribute zero and the near-field vortex-lattice drag is retained as a check. The same frozen exported profiles, local chords and hinge intervals feed the polar. The local lookup inverts NeuralFoil lift on the increasing branch around zero section incidence at the AVL strip coefficient, local Reynolds number and Mach. Every strip outside that branch remains unresolved in the total. The confidence and the fraction of area outside the measured clean MH45 Reynolds range are diagnostics. The measurements do not cover B19's thickness variants, deflected elevons, tip blends or fins.

- The streamwise convention uses AVL `cl`, local chord, freestream speed and `qA` for strip drag.
- The perpendicular convention uses AVL `cl_norm` with the projected chord and speed. The profile force uses perpendicular dynamic pressure and its projection into the wind axis. Together they give `qA(V_perp/V)^3`. The local lift and Reynolds number change as well as that force factor. This sensitivity tests the dependence on strip convention.
- Bare budgets use the main wing alone. Finned budgets include tip-blend and fin profile contributions and the induced effect of their coupled lattice. The profile table divides the contributions at the frozen fin-joint span. Viscous junction and installation drag remain unestimated. Propeller wash, exposed motor and propeller drag, surface irregularities, and the eventual cutout need separate evidence.

Both power tracks use the same installed propeller, motor, ESC, battery and expected 2 W avionics load. Endurance is the usable pack energy divided by chemical power, including internal pack loss. At each fixed attitude, the recorded thrust, normal force and moment remain those of the shared state. Power to overcome the calculated drag alone is shown as a separate fixed-attitude estimate. Its ±0.005 CD cases are the predeclared decision sensitivity, with no acceptance threshold implied. Matched-normal-force cases hold the symmetric command and installed thrust and adjust angle. Independently retrimmed cases iterate drag, thrust and full AVL normal and pitch balance through the production power model.

## Neutral pitch

The frozen full-wing AVL endpoint comparison at 12 m/s gives a nose-up moment slope of −0.0048954 per degree across 3.39444° and 8.39444° with neutral elevons. The body-normal-force secant gives a neutral point 321.990 mm aft of the geometry datum and a 5.32% MAC static margin at the forward CG. A wind-axis lift secant gives 321.874 mm using the same moments. The archived deflected power-off trim gives 322.226 mm. The common body-normal-force convention permits comparison with the CFD force projection. The ±3% MAC band is the study's review trigger. [Raw AVL endpoint forces and secants](../cfd/b19-finned-12ms-avl.json)

## Replay

Use the pinned solver environment and one compute core. The benchmark and the cruise replay use separate outputs. Run the following from the repository root after unpacking the [verified archive](../baseline/README.md).

```bash
export PYTHONPATH=src:.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m tools.aero29.cruise.replay --frozen /path/to/frozen --out /path/to/new-cruise
python -m tools.aero29.cruise.plot /path/to/new-cruise/b19-cruise.json /path/to/new-cruise
python -m pytest -q tools/aero29/cruise/test_profiles.py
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
