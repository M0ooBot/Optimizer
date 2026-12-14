# M2 direct bare-wing VSM reference

The frozen B19 export ran all nine rising-angle points at 8 m/s on the warm atmosphere at expected forward-installed mass. The uncut bare wing had neutral elevons, no fins and zero thrust. The exported wing datum sets angle of attack. The installed 9.01423 N weight and actual CG supply the load comparison and moment reference. The first sample starts at zero circulation. Subsequent samples use their immediately preceding converged circulation within the same history. Four refinements are reserved and this coarse reference used zero.

| Wing α (deg) | CL | Lift (N) | Drag (N) | Pitch about CG (N·m) | Operating panels | Supported section peaks |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | −0.061000 | −0.590546 | 0.109940 | −0.010402 | 64/64 | 54/64 |
| 2 | 0.063186 | 0.611714 | 0.113423 | 0.017192 | 64/64 | 56/64 |
| 4 | 0.170759 | 1.653134 | 0.149512 | 0.020448 | 64/64 | 56/64 |
| 6 | 0.257512 | 2.492999 | 0.220260 | 0.023205 | 64/64 | 56/64 |
| 8 | 0.336645 | 3.259097 | 0.337625 | 0.025735 | 58/64 | 58/64 |
| 10 | 0.423058 | 4.095670 | 0.474292 | 0.036127 | 56/64 | 56/64 |
| 12 | 0.491351 | 4.756821 | 0.627557 | 0.035312 | 54/64 | 54/64 |
| 14 | 0.569640 | 5.514746 | 0.779554 | 0.041444 | 54/64 | 54/64 |
| 16 | 0.647380 | 6.267353 | 0.948483 | 0.047526 | 54/64 | 54/64 |

The local limit is unresolved. Some candidate peak fits reach the end of the section lookup, so the lower control lacks whole-wing section-peak coverage. Operating support breaks after 6°. The last fully covered state carries 27.7% of installed weight. The wing lift peak is unresolved because the sampled maximum is at the upper endpoint and that state lacks section coverage. The partial-coverage loads remain visible. The method leaves W7, P1, launch speed and fixed-speed cases independent. Both event types remain model diagnostics with no physical separation or control-authority claim.

VSM uses the exported leading and trailing rib points, with exact centre and hinge boundaries and 32 panels per half. The NeuralFoil table uses 13 representative span stations, 13 logarithmic Reynolds states, and 1,081 α samples per polar. The solve uses incompressible neutral polars, with B19 freestream Mach 0.0233, Ncrit 9 and free transition. Forces use native quarter-chord directions, and local angles and Reynolds numbers use the native three-quarter-chord circulation solve and span-normal crossflow. Forces and moments retain the right-handed geometry frame, with +x aft, +y right and +z up. Positive VSM lift and drag are projections onto the wind lift and drag directions. The archive contains strip geometry, forces, moments, closure, confidence, clamping and continuation provenance. A local section peak requires a positive interior maximum and confidence along the interval to the operating point. A wing peak requires consecutive compatible samples with both operating flanks supported and a resolved rise and fall.

## Independent checks

- The 251 withheld B19 operating queries use NeuralFoil on the exact normalized contour at the queried panel and flow state. Maximum absolute interpolation differences were 0.02710 CL, 0.002914 CD, 0.001735 CM and 0.005589 confidence. The lowest direct confidence was 0.8925, and no supported interpolated query lost confidence support. The check covers observed operating points and leaves off-path and peak-fit interpolation unqualified.
- The same 0°, 2°, 4° and 6° B19 Study 1B points matched to within 1.92 × 10⁻⁹ CL, 1.86 × 10⁻⁸ N lift, 2.77 × 10⁻¹⁰ N drag and 4.30 × 10⁻¹⁰ N·m pitch. The tests use the same reference area and density and preserve the supported section-peak counts. Study 1B used Windows Python 3.13, NumPy 2.2.6, SciPy 1.18.1 and Numba 0.68.1. This run used WSL Python 3.12, NumPy 2.4.6, SciPy 1.18.0 and Numba 0.66.0. The frozen current grid skips the intervening Study 1B angles and preserves every requested point beyond the first support break. The archive comparison is limited to common operating points.
- Fresh, ascending and descending B19 paths at 4° agree within 1.17 × 10⁻⁸ N under the current configuration, and mixed histories are rejected even when they agree numerically. The archived Study 2 path-sensitive control used a different configuration and retains 2.41338 N ascending versus 2.32893 N descending with distinct history keys.
- The independent NACA4412 rectangle with a 0.27 m chord has a fully supported first local crossing at wing α 16.0–16.5°. The section peak is 14.7°. The source states carry 31.956 N and 32.222 N. The 0.54 m NACA0012 also supplies a fully supported first local crossing at 14.0–14.5°. The higher-Re NACA23012, S8036 and NACA0018 controls supply fully supported local brackets at 15.5–16.0°, 17.0–17.5° and 17.5–18.0°, respectively.
- The NACA4412 rectangle shows a numerical wing rise and fall around 16.65°, with 64/64 operating panels at the maximum and 62/64 at 16.70°. It leaves the peak unresolved. The other native maxima also lose support on the falling flank. This exercise produced no fully supported native wing lift peak. The deterministic three-point positive case covers the qualification rule. Offline replay truncates an actual curve at its numerical maximum to verify the endpoint refusal and checks the preserved native missing flank. Numerical failure injection retains the gap and clears its circulation seed. Fixed-speed lifecycle behavior belongs to the accumulated request evidence.
- The synthetic rectangular controls use B19's warm air and 9.014 N weight for consistent output formatting. Their dimensions, airfoils and flow states exercise the algorithm independently, with no corresponding aircraft installation or measured flight result.

The [frozen protocol](vsm-protocol.json) and [initial pilot](vsm-pilot.json.gz) precede the [narrow high-Re control roster](vsm-peak-controls.json), the [fine control roster](vsm-fine-peak-controls.json) and the [independent section-screen roster](vsm-soft-peak-controls.json). The [B19 timing and native reference](vsm-reference.json.gz), [fine native controls](vsm-fine-reference.json.gz), [higher-Re native controls](vsm-soft-reference.json.gz) and [archive comparison](vsm-archive-parity.json) retain the separate runs.

## Cost and replay

The four isolated B19 totals were 7.518 s in a fresh process, followed by 4.569, 4.399 and 4.339 s. The warm median was 4.399 s and includes roughly 2.70 s of preparation and 1.66 s of sweep and evidence assembly. The original pilot took 9.563 s. Times measure the isolated component after bound geometry is available. The accumulated request measures publication and contention separately. Benchmark-process peak RSS was 586 MiB across the combined reference and control workload. CPU affinity was 16–23, with one OpenBLAS, OpenMP, MKL and Numba thread. Other M2 work shared the machine. The component finishes within the provisional 15–30 s allowance in these runs.

Each B19 request contains 9 attempted α states, 17 native calls and AIC builds, 17 Picard loops and 6,982 Picard updates. The 446,848 trial section-angle queries include 20,836 out-of-range queries. Those clips occur after the four fully supported states and remain visible separately from the zero Reynolds refresh clips. The 13 NeuralFoil calls each evaluate 14,053 operating points. XFOIL and lifting-line calls were zero. The evidence bundle records all package versions, input hashes, bounds and source identity. The runtime checks the VSM source manifest before use.

Run these commands in WSL from the M2 checkout. Set PYTHON to the unchanged stock M1 environment's Python. Put the external source and target directories outside the repository. VSM is the only optional addition and installs into the target with no dependency upgrades.

```bash
git clone https://github.com/awegroup/Vortex-Step-Method.git "$VSM_SOURCE"
git -C "$VSM_SOURCE" checkout a2a91cb02c05cef4c0201dfe2a666eba8e941f0f
uv pip install --python "$PYTHON" --no-deps --target "$VSM_TARGET" "$VSM_SOURCE"
export PYTHONPATH="src:.:$VSM_TARGET"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
taskset -c 16-23 "$PYTHON" tools/fw_m2_vsm_benchmark.py --inputs "$B19_INPUTS" --avl "$AVL" \
    --output "$RESULT" --peak-controls docs/studies/fw-integration/m2/vsm-peak-controls.json
taskset -c 16-23 "$PYTHON" -m pytest -q tests/test_fw_successor_vsm.py
```

The pilot used `--passes 1 --pilot` with no supplemental roster. To regenerate the fine and foil-screen runs, use `--passes 0 --pilot` with `--peak-controls docs/studies/fw-integration/m2/vsm-fine-peak-controls.json` or `--soft-peak-controls docs/studies/fw-integration/m2/vsm-soft-peak-controls.json` respectively. Offline replay verifies saved artifact hashes and event classifications and requires no invocation of VSM, AVL or NeuralFoil.

```bash
PYTHONPATH=src:. "$PYTHON" tools/fw_m2_vsm_replay.py
```
