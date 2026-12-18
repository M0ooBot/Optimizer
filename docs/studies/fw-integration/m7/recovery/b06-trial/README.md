# Try FW1 B in Plane UI

**18 December 2026 · FW1B-TRY-1218-K7 · Experimental walkthrough**

Keep the 2.5° B06 wing as the reference. I withdrew the 3.5° washout edit. It reduced outer wing loading in every comparable case, but the aircraft needed more pitch command and electrical power, and available roll travel worsened at the limiting edge. Neither wing clears the design checks. I also withhold a performance recommendation for stock-direct-v2. Legacy remains the default.

## Start with the saved results

On the prepared WSL installation, run `~/reopen-fw1-b06-plane-ui.sh` from Bash. Keep the terminal open while using the local server. Open the printed loopback address with `#results?aircraft=flying-wing-1&study=b06-washout` appended. Stop the server with Ctrl+C. Each launch copies about 1.04 GB into a fresh private study and leaves the originals intact.

1. Under **Revision / saved run**, select **b06** and confirm `fw_routine-20da0add3f314b86850fdcdc79140686`. Under **Operating case**, open `warm-expected.launch.initial.off` at 8 m/s. Check the symmetric trim, then select the cases ending in `.roll.minus.high` and `.roll.plus.high` under **Operating case**. Open each point in **Balance & controls**. The upper command limit is below the lower limit. Left and right tie for W4.
2. Select **b06m7** and confirm `fw_routine-59b8a7d333dd4d1a96ae6467e84097c9`. Inspect the same case. A more negative width means the limits conflict by more. Compare the two level-cruise strip distributions at the same pack position and export the point values.
3. Check `warm-high.cruise.pack_aft.level` for directional stability and `warm-high.cruise.pack_aft.off` for Dutch roll. Review the CG table and low-speed gaps. Open **Geometry** to inspect the uncut installation.

On this WSL installation, the Bash setup file is `~/fw-k7-handoff/b06-env.sh`. Run `source ~/fw-k7-handoff/b06-env.sh` and then `b06_help`. `b06_compare` prints the saved comparison as JSON to standard output. To create a fresh work directory, preview the example and save the comparison JSON, set `B06_SETUP` to that file and follow the [tested steps](preflight/handoff-smoke.md). The preview launched no solver. The installed comparison reproduced the original JSON byte for byte.

## Repeat the workflow

- Download the [editable example](example/b06-example.zip) and [verifier](example/verify_example.py). The archive includes both parameter files and exports, workbook, intent, catalog and missions. The [walkthrough](example/README.md) gives the Wing Builder and Airfoil Converter export commands, solver-free preview, evaluation, UI import and installed `planeopt fw-compare` command. Preserve the parent. Only `wing.washout_deg` changes. Regenerate the dependent geometry, mass, inertia and CG. The [fresh export replay](operator/README.md#guarded-light-export-replay) matched all 71 files per wing in 32.791 s for the parent and 33.715 s for the edit.
- Use the [corrected wheel](dist/corrected/planeopt-0.1.0-py3-none-any.whl) from source `5802e9571bf9dc53b42ba4374b77bada65f98843`. Verify SHA-256 `8ae9a1c604eec85d66c785d17608fdf5cdd695f94792f97bc71662d56c509652`. An earlier wheel has the same filename. [Build and frame verification](preflight/frame-rebind.md) · [Approved bindings](preflight/approval-observed-exit.json) · [Installation and dependencies](../stock/DEPLOYMENT.md)
- The installed trial uses CPython 3.12.14, Wing Builder `06946dcab3d137175d2a87506b2701c41cf45dd1`, Airfoil Converter `d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105` and Plane UI `ab64350cd9e9277579e2417f2d2068f5659f8c9e`. Follow the [service installation instructions](../../../../../FW_ROUTINE_SERVICE.md#install-and-configure) using the corrected wheel above. A new machine needs the reviewed external runtimes including AVL, Flow5, VSM and Plane UI. Keep the [VSM distribution limitations](../build/README.md) in view.
- Use `fw-successor-routine-v1` explicitly with `stock-direct-v2` for the walkthrough or `stock-direct-v1` for the reference. The installed client enables the requested experiment. When launching the MCP server directly, [enable the v2 experiment](../../../../../FW_ROUTINE_SERVICE.md#public-recovery-experiments) with `--routine-experiment stock-direct-v2`. For a new evaluation, use the [admission and cleanup controls](SCOPE.md) and [installed client](CLIENT.md). Check the preview binding first. Watch `events.jsonl` for progress and retractions. Ctrl+C requests cooperative cancellation. Wait for closure and inspect the receipt for any late commit. Keep the original results. To return to legacy, omit both engine and configuration in `screen_design`. The full evaluator retains verification authority.

## What changed

The [installed comparison](preflight/b06-washout-comparison.md) matched 138 roles. Each side also had 17 displaced CG stations and four non-operating entries. The [raw output](preflight/b06-washout-comparison.raw.json) and [independent check](preflight/b06-washout-comparison.verified.json) preserve the unmatched cases.

| Matched condition | 2.5° parent → 3.5° edit |
|---|---|
| Outer 40% of the common projected span, each wing at its own trim | Lift share fell 0.427–0.705 percentage points in all 24 pairs. This establishes no stall benefit. |
| Supported pitch trim | All 64 absolute commands increased. Governing warm initial OFF rose from +18.28510° to +18.84085°. W3 worst margin fell from −13.61843° to −14.17418°. |
| Initial OFF, high pitch, both roll signs | Empty interval width fell from −0.5702° to −1.6817°. The 44 comparable non-bracketing shortfalls improved by at most 0.012866° equivalent command. |
| Warm expected level cruise | Electrical input rose 0.330 W with the pack forward and 0.370 W aft. Of 42 comparable power rows, 32 rose and ten tied. |

**Two apparent gains are invalid.** At warm initial LEVEL, both high-pitch signs changed from a −6.967208° equivalent command shortfall to a −0.13958° empty interval. These measure different things. Native roll coverage dropped from 46 to 44 of 48. At `design-high.launch.initial.level`, incomplete strip drag left a conditional W3 failure on the parent (+19.77053°, worst margin −15.10386°). The edit lost that support. Its 5° value records an attempt outside the valid bounds. Both states are unresolved.

The [signed records](preflight/b06-signed-forces.md) show no parent v1→v2 sign changes. Across the original three screens, [every stored Y-axis moment](preflight/b06-pitch-moment-duplicate.md) matched its pitch residual exactly. Body Y force is a different quantity, measured in newtons. The edit produced 19 final pitch-residual sign changes. Eighteen were supported on both sides with magnitudes below 0.00005 N·m. The unresolved design-high initial LEVEL attempt reached +0.16938 N·m. All 19 count under the exact-sign rule. The 52 normal residual sign changes by logical ID include 17 shifted CG stations. Do not treat those stations as matched operating points.

**Recheck.** The [installed investigation](preflight/b06-parent-v2-targeted-recheck.md) listed only powered cases. I selected the largest supported powered trim, `warm-expected.launch.initial.level`. The child reproduced +17.51503° and 13.26865 W in 59.093 s. It inherited 148 observations including the OFF governor and invalidated six dependent roll settings. The OFF case was never rerun in the child. [Exact signed values, thrust and child provenance](preflight/b06-signed-forces.md)

**Remaining limits.** W2, W3, W6 and W12 fail. At aft cruise the parent’s warm-high directional stability derivative was 0.011268 per radian against a 0.04 floor. Its warm-high power-off Dutch-roll damping ratio was −0.02434 against a 0.08 floor. W4 and aircraft-level W5 remain unresolved. All 17 modeled CG stations fail on each wing. Bare VSM covered seven of nine angles with gaps at 14° and 16°. Both Flow5 contours were excluded. Physical stall remains open. [Parent detail](preflight/b06-parent-postcheck.md) · [Edit detail](preflight/b06m7-v2-postcheck.md)

**W9 stays open.** In uncut geometry, the motor is at (368.7, 0, 16) mm and the thrust point and 254 mm disc centre are at (401, 0, 16) mm. The root projection shows possible motor overlap and nominal disc separation. Retain the candidate for CAD. Check the motor envelope and swept disc against the complete assembly, cut away wing material as needed for both and verify 15 mm disc clearance after cutting. The aerodynamic and mass models include no cutout.

## Runtime decision

| Order and revision | Complete CG | Submission through durable client receipt |
|---|---:|---:|
| Parent v1 then v2 | 657.498 → 671.832 s | 719.223 → 733.583 s |
| Parent v2 then v1 | 677.383 → 674.759 s | 740.287 → 736.223 s |
| Edit v2 only | 666.148 s | 728.716 s |

Ignore the provisional CG shown at 31.946 s on the v2 parent and 33.925 s on the edit. The service retracted each four-source estimate before replacing it with the complete 41-source result. Both saved screens carry 13 warnings.

Parent v2 took **14.360 s and 4.064 s longer** than v1. Most of the gap was present by complete CG (+14.334 s and +2.624 s). The two pairs do not isolate publication or explain the slowdown. Between-run drift and uncertain cache conditioning leave the cause and stable size of the difference unresolved. The no-regression requirement remains unmet. The [paired spread and work counts](preflight/b06-washout-comparison.md) show 236 starts and matching finishes on each parent. The edit used 229 across the same 159 logical roles and 141 dispatches. The [five changed roles](preflight/b06m7-v2-postcheck.md#work-counts-and-limiting-evidence) account for all seven fewer starts. Its timing comparison is open because it has no matched v1 control. The historical 755.342 s lacks matched setup evidence and used a different clock. Every complete screen missed both the 90 s CG and 300 s delivery goals.

The [lost oversized reply](preflight/frame-rebind.md) and [guard cancellation](preflight/corrected-v1-held.md) remain separate failed attempts with no timing credit. The second stopped at 115/159 with 136 starts and 131 observed finish events. [Exit controls and correction](operator/guard-exit-review.md) · [Decision history](../STATUS.md)

## Saved-result verification

The [browser checks, screenshots and sample downloads](browser/README.md) cover 19 operating cases, 284 native loading samples and nine VSM angles for each wing. The browser opened each design separately. The installed launcher also imported the two saved runs into one fresh study. The reader and import phases below precede browser selection. All figures are separate from evaluation delivery.

| Measured operation | Parent v2 | Edit v2 |
|---|---:|---:|
| Fresh reader adapter | 9.735 s | 9.010 s |
| Import and bridge | 5.652 s | 5.746 s |
| Browser start to confirmed selection | 1.364 s | 1.222 s |
| Total of 21 individual export clicks through file reads | 0.645 s | 0.602 s |
| Wing load export, included above | 0.025 s | 0.027 s |

The export totals exclude time spent navigating and checking the data. [Final inventories](preflight/b06-final-inventories.md) cover 13,577 files in the original three evaluations, the two reverse-order controls and the separate powered child. All six matched the initial captures. The browser inventories also matched before and after viewing. The original result trees remain local. [Exact browser clocks and hashes](browser/evidence.json) · [Independent guard records](preflight/b06-final-inventories.json)

This public example leaves A08, broader discovery and qualification, FREEZE and blind work open. It supports no release, ranking or flight claim.
