# M2 native VSM wing lift peak control

The AR 36 rectangle brackets a native VSM wing lift peak at **17–19°** with its highest sampled CL at **18°**. This fixed-polar numerical control exercises the production continuation and wing-event qualification on native loads. It supplies no validation of physical stall, NeuralFoil, Reynolds dependence or B19. The B19 wing peak remains unresolved.

The [frozen protocol](wing-peak-protocol.json) specifies three 64-panel rectangular wings, one 8 m/s condition and nine ascending angles from 10° through 21° with zero refinement. Each track starts at zero circulation and uses native continuation. Every panel uses piecewise-linear CL, CD and CM from the Maneia curved-wing verification polar supplied with the pinned VSM source. The source bounds are −8.5° and 20°. The fixed-table adapter uses end values for numerical trials outside those bounds and rejects any such trial or final effective angle for event qualification. Its fourth column is a source-domain indicator. The production circulation, force and moment closure, continuity, and minimum CL change criteria apply without relaxation. The control uses a 0.30 m chord, an area of 3.24 m² at AR 36, and a nominal 10 N reference weight. Angles refer to wing incidence relative to freestream. Pitch is the native moment about the reference quarter chord in the right-handed geometry frame with +x aft, +y right and +z up. [Pinned upstream polar](https://github.com/awegroup/Vortex-Step-Method/blob/a2a91cb02c05cef4c0201dfe2a666eba8e941f0f/tests/verification_cases/curved_wing/polars/curved_wing_polars_maneia.csv)

| Wing α (deg) | CL | Lift (N) | Lift / reference weight | Drag (N) | Pitch (N·m) | Effective α range (deg) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 17 | 1.04335 | 132.513 | 13.251 | 21.389 | −1.801 | 9.240–16.720 |
| 18 | 1.06090 | 134.742 | 13.474 | 23.105 | −1.757 | 9.898–17.717 |
| 19 | 1.05690 | 134.235 | 13.424 | 25.147 | −1.848 | 10.581–18.727 |

All 64 operating panels qualify at each source state. The three solves converged with relative circulation residuals at or below 2.67 × 10⁻⁷. The largest absolute force closure component was 1.43 × 10⁻¹³ N and the largest absolute moment closure component was 9.14 × 10⁻¹⁴ N·m. The native trial angles across the three states span 9.240–18.727°. The rise of 0.01755 and fall of 0.00399 both exceed the production CL threshold of 0.0001.

The [native archive](wing-peak-reference.json.gz) also retains the unresolved AR 12 and AR 24 tracks and the AR 36 source-angle gap at 21°. The initial harness supplied ribs from negative to positive y, opposite the production mesh order. Every state in that [initial attempt](wing-peak-mesh-order-attempt.json.gz) missed source-angle support. The rerun corrected the order to match `BareWing` and kept the frozen geometries, angles and acceptance criteria. Both runs used zero lifting-line calls.

Offline replay applies the production event function to the saved samples. It reproduces the supported bracket, then withdraws it when the same observed peak becomes an endpoint, the falling flank loses support, or the falling flank loses its circulation parent. These are controlled changes to the archived evidence for replay.

```sh
PYTHONPATH=src:. python tools/fw_m2_wing_peak.py
PYTHONPATH=src:. python -m pytest -q tests/test_fw_m2_wing_peak.py
```

With the pinned VSM source on `PYTHONPATH` as installed for the [VSM benchmark](vsm.md), regenerate into a separate path. The first command uses the production rib order. The second reproduces the initial attempt.

```sh
PYTHONPATH=src:.:/tmp/fw-m2-vsm-deps OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 \
  taskset -c 16-19 python tools/fw_m2_wing_peak.py --upstream /tmp/fw-m2-vsm-source --evidence /tmp/wing-peak.json.gz
PYTHONPATH=src:.:/tmp/fw-m2-vsm-deps OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 \
  taskset -c 16-19 python tools/fw_m2_wing_peak.py --upstream /tmp/fw-m2-vsm-source --reverse-mesh --evidence /tmp/wing-peak-mesh-order.json.gz
```
