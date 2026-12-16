# B06 washout replay from native AVL strips

All eight saved cruise points reproduced the reported signed lift on the fixed main-wing region, the lift on its outer band, and the resulting share. The comparison pairs the stock B06 run with B06m7 at 12 m/s, warm atmosphere and expected mass. For each battery endpoint, propulsion-off and powered level cruise are compared separately.

| Battery placement | Cruise mode | B06 outer lift share | B06m7 outer lift share | Change (percentage points) |
| --- | --- | ---: | ---: | ---: |
| Forward | Off | 43.354260% | 42.834626% | −0.519635 |
| Forward | Level | 43.123295% | 42.599321% | −0.523975 |
| Aft | Off | 45.554898% | 45.018770% | −0.536129 |
| Aft | Level | 45.292669% | 44.752242% | −0.540427 |

The main-wing/fin joint comes from the archived geometry for each arm. The comparison uses the smaller joint semispan, 0.46518920680640435 m, on both sides of the centreline. The outer band starts at 60% of that distance, 0.2791135240838426 m. The replay checks the strip intervals separately for complete coverage and counts partial strips in proportion to their projected span overlap. A strip that spans the main-wing/fin joint is rejected because its integrated force cannot distinguish the two surfaces.

The replay uses the original AVL totals, body-force coefficients, strip table, leading-edge panel grid, command and lattice. It computes upward wind-axis lift as `q × strip area × (CX × sin(alpha) − CZ × cos(alpha))` at zero sideslip and checks the reconstructed full-span lift against the native capture closure before integrating the requested region. Lift retains its sign. Both sides use the same fixed band and the same within-strip assumption of constant load per unit projected span. The comparison checks absolute differences within 1e−8 N for lift, 1e−8 for a fraction and 1e−7 m for the geometric region.

The archive manifest, each touched ZIP part, selected chunk and reassembled file are byte-verified. The exact parent and edited result digests select the shape arms from the manifest, which also contains the separate B06 power investigation child. Each selected case binds the compact result to its dense evidence and final native observation. The same command and lattice hashes must identify one successful return for that case in both the saved scheduler and the pinned direct client trace, between the recorded start and case accounting. The retained client case must agree with the archive, and client accounting must identify the selected attempt as a source. The replay also verifies the geometry, workbook and catalog snapshot hashes and independently reconstructs installed mass and CG for the selected placements.

- The portable archive manifest has SHA-256 `b8b399c575033b84f3e6b5588ddf0146a5a8b61570114fc14380e67350fac011`. [Pinned manifest at `522e1851`](https://github.com/M0ooBot/Optimizer/blob/522e185110df5a48c15f5c48259f584b3d119eb6/docs/studies/fw-integration/m7/workflow/b06/archive/manifest.json)
- The published comparison has SHA-256 `9e0db8f257091ae6a4555abb52f54553bc9606f24011d33cd9fb3ba87bc7996c`. [Pinned comparison at `22420cd2`](https://github.com/M0ooBot/Optimizer/blob/22420cd2311bcda69c463e0ed33a4ccd640bd5e7/docs/studies/fw-integration/m7/workflow/b06/shape-comparison.json)

Run from the Optimizer root using Python 3.11 or newer, the M8 evaluator dependencies and the pinned Git objects.

```powershell
$env:PYTHONPATH = '.'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python -B docs/studies/fw-integration/m8/edit/strips.py
python -B -m pytest --noconftest -p no:cacheprovider -q docs/studies/fw-integration/m8/edit/test_strips.py
```

The replay verifies all seven compressed part digests and inflates only selected chunks in memory. The tests exercise signed-load clipping, reversed grid order, invalid strip partitions, altered compact loads, substituted cases and attempts, ambiguous returns, changed lattice identity, invalid event ordering and a duplicated parent manifest entry.

This offline check covers the selected saved cruise observations and the reported regional redistribution. Its numerical scope is the archived AVL strip resolution and overlap interpolation. The edit disposition also depends on the separate trim, control travel and mission evidence.
