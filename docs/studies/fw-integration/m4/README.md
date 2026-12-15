# M4 flying-wing solver handoff

Keep **local powered prediction and selective roll** as the only switches for the next opt-in experiment, paired against current direct. All reduction switches remain disabled by default. The combined trial cut median warm receipt time by **55.30%** on the frozen B19 mission. Production adoption remains open because CG/stability and routine timing targets still miss, roll loses direct coverage, and the Flow5 pitch discrepancies remain unresolved. Grid saved zero AVL states and serialized work. Variations saved zero states and showed no repeatable timing benefit. [Selection](selection.md) · [Results and paired audits](results/results.md) · [M4 and advancement rules](../../../FW_SOLVER_IMPLEMENTATION.md#m4--reduce-work-one-change-at-a-time) · [Measurement](../../../FW_SOLVER_IMPLEMENTATION.md#2-measurement-and-advancement-rules) · [Handoff and recurring checks](../../../FW_SOLVER_IMPLEMENTATION.md#4-m4-implementation-handoff)

## Measured receipt times

The campaign completed 36 requests using five workers on logical CPUs 0–7. The 28 isolated and combined requests included eligible VSM and Flow5. The other eight were the paired Flow5 timing control. Warm changes use the median of each arm relative to its campaign's disabled median. The frozen M3 request provides a cross-revision correctness baseline. Its workload and package identity differ.

| Campaign and arm | Cold, s | Warm median [range], s | Warm change |
| --- | ---: | ---: | ---: |
| Isolated disabled | 2056.47 | 1952.47 [1935.02, 1957.41] | — |
| Variations | 1962.23 | 1966.97 [1939.53, 1967.95] | +0.74% |
| Roll | 1472.95 | 1495.00 [1478.99, 1503.12] | −23.43% |
| Grid | 2181.68 | 2213.97 [2207.53, 2217.63] | +13.39% |
| Powered | 1310.90 | 1338.67 [1335.34, 1340.90] | −31.44% |
| Combined disabled | 2022.96 | 1920.86 [1916.26, 1932.94] | — |
| Powered + roll | 865.77 | 858.70 [851.18, 862.30] | −55.30% |
| Flow5 control disabled | 1944.58 | 1933.32 [1883.12, 1956.53] | — |
| Flow5 control enabled | 1928.96 | 1955.79 [1921.57, 1984.50] | +1.16% |

Potential Windows load overlapped isolated grid and powered warm pair 1 and variations warm pair 2. Removing each affected pair in turn left median paired changes of +13.34%, −31.61% and +0.39%, respectively. Roll had no identified overlap. Host competition can escape WSL pressure sampling. Across all 36 requests, geometry, aero and low-speed observations met their 10, 60 and 150 s targets. Every request missed 90 s for CG/stability. Every eligible routine request missed 300 s. Combined enabled warm CG/stability took 640.48–647.17 s. Variations remained the longest measured stage at 387.24–390.22 s, with 320.79–321.81 s of queue and preparation in the largest wave wait. [Load sensitivity](selection.md#sensitivity-to-concurrent-windows-load) · [Per-request telemetry](results/results.md)

Both Flow5 timing arms retained all 147 case rows, with zero disagreements in the paired optimizer gates. Diagnostic scope differs because the disabled arm omits the two eligible Flow5 checks. Its routine milestone is unmeasured and the pair has no advancement disposition. The measured warm receipt medians differ by +22.47 s (+1.16%) and the cold receipts by −15.62 s. The enabled Flow5 stage itself took 15.57–15.98 s warm and 15.92 s cold. The standalone component trial measured incremental costs of 14.942 s warm and 15.167 s cold against an archival control. [End-to-end timing and audits](results/results.md#flow-control) · [Component timing](flow5/README.md#isolated-timing) · [Recurring control comparison](cfd/flow-control/recurring.md)

## Decision gates and coverage

The 147-row roster includes 16 declared dispatch gaps and seven held-outs. The frozen M3 reference retains four unresolved dispatched cases. At 8 m/s the primary full-thrust and level gaps remain separate from supported steady climb and the +9° section-table sensitivity. Every isolated and combined paired audit against current direct and frozen M3 reported zero gate findings, gated applicability, decision or coverage differences, rows outside numerical tolerances and held-out differences. The added M4 bands are 0.10 N lift, 0.02 N·m moment, 0.25° angle or command, 5% electrical power, 0.10 m/s steady climb or margin, 0.005/rad W6 slopes and 0.005 W12 damping ratio. Launch remains at 11,666/12,160 supported strips, with full cruise, fast and grid strip coverage. VSM supports four of nine states. Powered prediction reduced cruise, fast and launch AVL states from 169 to 74 including power-off, and 139 to 44 across powered-only cases. Level power had 27 first-pass cases and three support gaps. Full thrust had two first-pass cases, one correction and one support gap. Steady climb had four corrections.

Roll estimated all 48 settings and checked six per launch speed, covering both signs at three pitch commands. The 36 other settings retain estimate-only rows in place of direct values, so roll AVL states fell from 96 to 24. Direct recovery of both signed governors held in all four combined samples. Maximum combined estimate errors were 0.00670° in required roll and travel margin, 0.00833° in incidence at the balanced command and 0.00294° in pitch. All 48 estimates and all 12 selected checks were within the 0.25° numerical bands. Raw CFD comparison flags include 36 missing or added direct fields and changes in coverage-dependent decisions and W5. Regression tests tighten common travel from 14° to 6° and check that affected roll decisions receive direct rechecks within the original roster. The native timing used the nominal schedule. A missed direct governor disqualifies the reduction. [Common-travel regression](../../../../tests/test_fw_m4_reduction.py#L60) · [Reduction protocol](reduction-protocol.md) · [Combined recurring comparison](cfd/combined/recurring.md)

| Launch speed | Direct governor recovered, one of each signed pair | Estimate governor |
| --- | --- | --- |
| 8 m/s | `warm-expected.launch.initial.off.roll.minus.low`, 2.63962° | Same case, 2.63981° |
| 10 m/s | `warm-expected.launch.established.off.roll.minus.nominal`, 2.78787° | `warm-expected.launch.established.off.roll.minus.low`, 2.78466° |

Flow5 retained all four eligible cases in each pairing. It chose the higher-power warm expected aft level cruise over forward level (17.86726 W direct, 17.98981 W combined enabled), and the lower-margin warm expected initial steady climb over established steady climb (+0.57055 m/s both). Each powered and combined pair has one diagnostic review against current direct because residuals shifted. Both selected checks stayed within the 0.015 N axial limit and retained their pitch flags against the 0.002 N·m absolute threshold. Hypothetical pitch residual adds the saved thrust moment to the Flow5 pressure moment about the actual CG. These comparisons leave trim, scoring and requirement decisions intact. Carry both pitch discrepancies forward. [Flow5 methods and evidence](flow5/README.md) · [Paired results](results/results.md)

| Selected Flow5 check | Axial residual with Flow5, direct → combined, N | Hypothetical pitch residual, direct → combined, N·m |
| --- | ---: | ---: |
| `warm-expected.launch.initial.steady` | −0.005327 → −0.004974 | −0.102029 → −0.102029 |
| `warm-expected.cruise.pack_aft.level` | −0.001109 → +0.005892 | −0.196697 → −0.196716 |

W2 remains marginal at `cold-expected.cruise.pack_aft.level`. W3 and W4 remain unresolved at `cold-expected.fast.off`. W6 and W12 each failed all 24 cruise assessments, governed by `warm-high.cruise.pack_aft.off`. W6 yaw must reach 0.040/rad with a negative rolling slope. The nominal and worst yaw margins were −0.01767 and −0.02325/rad. W12 Dutch-roll damping must reach 0.080. The nominal and worst damping margins were −0.06188 and −0.10046. The independent reconstruction used the saved derivatives and matched inertia, agreeing to within 10⁻¹²/s for the two chosen states. One-at-a-time coefficient changes of 25% and substitutions across the saved inertia range showed sensitivity to roll damping, roll stiffness and roll inertia. Rate derivatives and actual inertia remain unvalidated. The six-panel trial remains ineligible. W5, W7, P1, W9 and W10 stay open. The original section table and uncut airframe remain the basis for the aerodynamic and mass models. The canonical centerline motor sits at x = 394.7 mm and the thrust point and nominal 254 mm disc center are at x = 427.0 mm, all at z = 16 mm. The uncut root-chord screen flags possible overlap for both the motor and the disc. Required relief remains unknown. W9 requires final installed CAD and 15 mm disc clearance after cutting. [Canonical installation](../m3/expanded/expanded-results.md) · [Plane UI installation](installation.png) · [Stability replay](stability/README.md) · [M3 mesh evidence](../m3/mesh.md)

## CFD archive and next review

M4 completed the archived OpenFOAM comparison and one matched stock AVL repeat at bare neutral B19, 4° power-off. There were zero new OpenFOAM and lifting-line calls in that review. Current AVL lift was 0.257552 N below coarse CFD and 0.457861 N below fine CFD. Its ±150 mm lift shares were 3.2599 and 3.1001 percentage points higher, respectively. The two CFD grids differ by +9.38% in total lift and +0.16 points in central share. Both use fully turbulent SA, omit prism layers, thrust and cutouts, and still need independent final wall-section checks. The archived neutral finned sweep cannot stand in for actual deflected states. All three campaigns leave 125 finned CFD matches missing per arm, including sideslip, pitch and signed control response and 8/10 m/s launch. Independent dynamic matches remain zero. No new OpenFOAM runs have been approved. The prepared inputs prioritize signed sideslip at the W6 governor and actual finned deflected cruise trim. CFD stays outside routine dispatch, timing and scoring. [Entry evidence](cfd/README.md) · [Review ledger](cfd/LEDGER.md) · [Input-only proposals](cfd/PREPARATION.md) · [Recurring procedure](../../../FW_SOLVER_IMPLEMENTATION.md#5-recurring-cross-checks-after-m3)

## Reproduce and inspect

The campaign source is frozen at `608769b07e63153b27e574436b63942ca8b8d9f2`. The later offline archive/reporting tools and Plane UI evidence views are handoff changes. The portable Windows archive import and timeout cleanup fix in `a80c3963` and the offline verifier fix for variation seed digest mapping in `7fae6053` also postdate the timing. Frozen-source replay uses the archived source and saved native evidence. Materialize the combined cold powered + roll sample into a new scratch directory by setting `REQUEST` in the command below. In Plane UI choose **Run → Open mission result** and select `result.json.gz` from that directory. The installation view shows the saved axial projection and selectable values. The numeric results stay available in narrow views. [Campaign protocol](campaign-protocol.md) · [Archive schema and replay](publication.md) · [Result views](stability/README.md)

The inherited M3 inventory verified 262 artifacts. The expanded cold replay recovered 147 rows and 2,507 native blobs with zero lifting-line calls. The M3 balance audit reproduced byte-for-byte. Run the offline checks from the repository root in the project Python environment. Set `BALANCE_OUT` and `REGEN` to scratch outputs. Report regeneration uses the original comparison directories under `RAW`. [M3 inventory](../m3/manifest.md) · [M3 replay](../m3/expanded/expanded-results.md#offline-replay-and-raw-retrieval) · [M3 balance audit](../m3/balance.md)

```sh
export PYTHONPATH=src:.
M3=docs/studies/fw-integration/m3
M4=docs/studies/fw-integration/m4
REQ="$M3/expanded/requests"
RELEASE="$M4/release"

python -S tools/fw_m3_manifest.py
python -m tools.fw_m3_benchmark replay "$REQ/expanded-cold"
python -S tools/fw_m3_balance_audit.py "$REQ/expanded-cold" \
  "$REQ/mesh-six" "$REQ/sensitivity-plus9" --json "$BALANCE_OUT"
cmp "$BALANCE_OUT" "$M3/balance-results.json"
python -S -m tools.fw_m4_manifest
python -m tools.fw_m4_public verify "$RELEASE" --complete --all-replays
python -m tools.fw_m4_public replay "$RELEASE" combined cold-powered+roll
python -m tools.fw_m4_public materialize "$RELEASE" combined cold-powered+roll "$REQUEST"
python -m tools.fw_m4_public replay "$RELEASE" flow-control cold-flow5
python -m tools.fw_m4_public show "$RELEASE" flow-control comparison-timing.json
python -m tools.fw_m4_stability_replay --check
python -m tools.fw_m4_crosscheck "$RELEASE" "$REGEN/recurring-combined" \
  --public-campaign combined --checkpoint combined --round cold --date 2026-12-15
python -m tools.fw_m4_crosscheck "$RELEASE" "$REGEN/recurring-flow-control" \
  --public-campaign flow-control --checkpoint flow-control --round cold --date 2026-12-15
python -m tools.fw_m4_results "single=$RAW/single" "combined=$RAW/combined" \
  "flow-control=$RAW/flow-control" \
  --control "flow-component=$M4/flow5/timing" --output "$REGEN"
```

The measured setup exported the frozen detached Windows worktree into a WSL execution tree using Git archive with LF source bytes. Set `FROZEN` to that execution tree and `FROZEN_GIT` to an equivalent clean detached checkout, both at `608769b0`. The benchmark imports and hashes the source from the executing tree. The `--git-root` argument supplies the recorded revision. Use absolute WSL paths for both trees, the B19 fixture in `INPUTS`, the pinned executables in `AVL` and `FLOW5_WORKER`, and the scratch parent in `RAW`. Each comparison uses a fresh output directory. The archived comparison manifest binds the exact mission, dependencies, executables, CPU set and schedule.

```sh
(
  set -e
  cd "$FROZEN"
  export PYTHONPATH=src:.
  compare() {
    python -B -m tools.fw_m4_benchmark compare --git-root "$FROZEN_GIT" \
      --inputs "$INPUTS" --avl "$AVL" --flow5-worker "$FLOW5_WORKER" \
      --flow5-sha256 81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75 \
      --cpus 0,1,2,3,4,5,6,7 --workers 5 "$@"
  }
  compare --output "$RAW/single" --arm variations --arm roll --arm grid --arm powered
  compare --output "$RAW/combined" --arm powered,roll
  compare --output "$RAW/flow-control" --flow5-control
)
```

The focused baseline passed 217 tests with two Windows-specific skips in WSL, and passed 70 tests on Windows. Both runs intentionally deselected the two `test_native_b19` cases that start stock AVL. Run these selectors from the repository root in the project environment.

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=src:. python -m pytest -q \
  tests/test_fw_m4*.py tests/test_fw_m3*.py \
  tests/test_fw_successor_mission.py tests/test_fw_successor_native.py -k "not test_native_b19"
```

```powershell
$env:PYTHONPATH = 'src;.'
python -m pytest -q tests/test_fw_m4_manifest.py tests/test_fw_m4_results.py `
  tests/test_fw_m4_public.py tests/test_fw_successor_native.py `
  -k "not test_native_b19" --disable-warnings --tb=short
```

To verify an existing raw capture against the archive, run `python -m tools.fw_m4_public verify-original "$RELEASE" flow-control "$RAW/flow-control"`, substituting the campaign name and directory as needed. Use `python -m tools.fw_m4_public show "$RELEASE" single comparison.json` for the public comparison binding and schedule. [Release manifest](release/release.json) · [Raw retrieval and publication](publication.md)
