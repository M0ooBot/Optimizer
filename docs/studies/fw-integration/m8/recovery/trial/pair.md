# Independent B06 saved-pair comparison

Trial FW1B-TRY-1218-K7. The checker uses the pinned public B06 and B06m7 stock-direct-v1 client records and the M7 comparison at `22420cd2311bcda69c463e0ed33a4ccd640bd5e7`. The existing M8 replay verifies the compact archive and receipt digests, reconstructs the mission roster and physical inputs for each arm and checks the single washout edit. [M8 compact replay](../../edit/README.md)

The comparison independently identifies 155 logical pairs, with 138 matched operating conditions and 17 grid placements whose battery locations moved. Geometry, low-speed VSM and the two Flow5 slots are reported separately. Both arms contain 136 direct, 18 excluded and five unresolved entries. The shared totals conceal changes in case-level support already visible in these records.

| Historical case | Saved evidence | Comparison finding |
| --- | --- | --- |
| `warm-expected.launch.initial.level.roll.minus.high` and `warm-expected.launch.initial.level.roll.plus.high` | Each parent has a native no-bracket deficit of −6.96721°. Each edit has an empty signed interval of width −0.13958°. Both assessments fail. | The historical +6.82763° difference subtracts two different measures. Keep both endpoints and their failure basis with no numeric delta. |
| `design-high.launch.initial.level` | The parent saves 19.77053° with incomplete strip drag and a conditional W3 failure. The edit saves 5° outside the attached-flow angle or combined command bounds and loses the conditional W3 evidence. | The historical −14.77053° difference is between unresolved operating states. Preserve both endpoints and the lost conditional failure. |
| `warm-high.launch.initial.level` | Both saved trim states are unresolved. | The historical zero trim difference does not establish stable trim across the edit. |
| `warm-expected.launch.initial.off` | Supported pitch command moves from +18.28510° to +18.84085°. | It remains the supported trim limiter in both arms. |
| `warm-expected.cruise.pack_forward.level` | Electrical demand rises from 18.08552 to 18.41510 W. Reported outer load share falls by 0.52397 percentage points. | The operating conditions match and both trims are supported. Compact load evidence checks the reported fractions on the common outer region. |

The checker verifies 196 historical trim, electrical-power and signed-roll metric entries against the saved endpoint values and arithmetic. It verifies the signed governors across both launch speeds, both signs and all three pitch settings. The independent view retains ties at 1e−9° and reports minima by failure basis, with unsupported authority visible. Missing power remains missing, including power-off records without an electrical measurement. The fixed-region cruise results show falls of 0.520–0.540 percentage points across the four paired conditions. The separate M8 strip replay verified the raw lift integrations. [Raw strip verification](../../edit/strips.md)

## Run the checker

From the M8 Optimizer worktree with Python, PyYAML and pytest available, use the local pinned Git objects. Run the checks during idle compute time.

```powershell
$fwPairCommon = git rev-parse --path-format=absolute --git-common-dir
if (Test-Path (Join-Path $fwPairCommon 'fw-solver-native.lock')) { throw 'Native workload reservation is present' }
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:NUMEXPR_NUM_THREADS = '1'
python -B docs/studies/fw-integration/m8/recovery/trial/pair.py
python -B -m pytest --noconftest -p no:cacheprovider -q docs/studies/fw-integration/m8/recovery/trial/test_pair.py
```

Twenty-nine tests passed. Disposable faults cover omitted pairs, swapped signed endpoints and run identities, an admitted moving grid point, erased conditional W3 evidence, hidden missing balanced-roll commands, swapped power endpoints, a false signed governor, a changed helix target, an inconsistent inventory, a role omitted from both revisions, invalid shared configurations, stale derived mass, changed speed provenance, unsupported roll authority, stale parent evidence, wrong sections digests, reversed comparison order and substitution of a recheck for the edit. A direct observation with a marginal requirement still contributes supported trim evidence.

The same program accepts two independently saved routine results with the observed `fw-routine-result-v1` format. Use exact file paths in parent/edit order after verifying the installed package, the one prescribed edit and each result's saved-reader provenance.

```powershell
python -B docs/studies/fw-integration/m8/recovery/trial/pair.py $parentResult $editResult
```

The two-file form checks distinct revision, run, plan and sections. It expects the pinned B06 and B06m7 sections digests in parent/edit order. When separate verification of an authorized re-export establishes different expected digests, pass them with `--sections-sha256 PARENT_SHA256 EDIT_SHA256`. It requires the FW1 design label and bound direct configuration without reductions or estimates, along with a shared solver, workbook, catalog, intent and mission declaration. It checks each row's battery placement, mass, CG and inertia against its saved mission, and the two rosters' union against the independently reconstructed public B06 roster. It retains one-sided omissions for review. Changed condition endpoints, case support, warnings, same-condition deltas and signed limiters are visible in the output. The v2 method check follows the stock-direct-v2 binding in M7 source. It has no installed v2 capture in this replay. If the actual v2 envelope changes, inspect its saved-reader contract before adapting the input. Each arm's roster completeness, exact edit lineage, raw force closure, regional load integration and installed output agreement require their own evidence in the two-file form. A recovered v2 solve may change support, admissible deltas, signed governors and overall trade-offs. The pinned v1 findings are historical observations. The installed command, two v2 saved results and Plane UI readback remain to be verified for K7. W9 remains open for actual installation, motor and disc cutouts and 15 mm physical disc clearance.
