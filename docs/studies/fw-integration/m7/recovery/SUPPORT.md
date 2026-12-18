# Public CG, low-speed and signed-load evidence

The nominal B06 and B19 replay authenticated all 16 saved indexes. Complete CG superseded every provisional observation. No low-speed observation earned a qualified receipt. All four matched pairs per wing repeated the same 17 B06 and 16 B19 pitch-residual sign crossings. D is stock direct and R is the historical combined reduction. [Replay and source bindings](REPLAY.md)

## CG retractions

The provisional source set always contained warm-expected forward and aft cruise OFF and power-off grid endpoints 0 and 16 for B06 or 0 and 8 for B19. Some B06 attempts also had warm-expected forward cruise LEVEL. The other 15 B06 grid and 21–22 cruise roles, or seven B19 grid and 22 cruise roles, were still pending. The `complete_cg` replacement accounts for all 17 grid and 24 cruise roles on B06 and all nine grid and 24 cruise roles on B19. The retraction supersedes the earlier view of the same request. It carries a replacement ID, and the provisional sources and pending role IDs remain available. [B06 source IDs](replay-b06.json) · [B19 source IDs](replay-b19.json) · [Observation contract](../contract/CONTRACT-v1.md)

Completion records coverage and support. The historical direct B06 report retains failed modeled W2 at all 17 stations and an inconclusive grid disposition with the stall guard unavailable. The historical direct B19 comparison retains marginal W2. In the saved B06 direct readback, W6 is governed by `warm-high.cruise.pack_aft.level` and W12 by `warm-high.cruise.pack_aft.off`. In the frozen B19 M5 campaigns, warm high-mass aft cruise OFF governs both failures. The historical M7 B19 comparison retains the same W6 and W12 failures and governors across its D and R arms. [B06 direct](../workflow/b06/parent.md) · [B06 warning source IDs](../workflow/b06/ui/readback.json) · [B19 direct](../direct/b19-comparison.md) · [Frozen B19 checkpoint](../../m5/cfd/CHECKPOINT.md) · [B19 M7 parity](../workflow/b19/reduced.md)

## Low-speed diagnostic availability

The declared 8 m/s bare-neutral VSM diagnostic is `low-speed.vsm`. The nominal replay verifies `operating_support_gap` and seven of nine supported states on B06 or four of nine on B19. Per-angle coverage below comes from the published direct and frozen references. The timed projections retain counts and diagnostics bindings. [B06 direct](../workflow/b06/parent.md) · [B19 frozen sweep](../../m3/vsm-results.json) · [B19 direct replay](../direct/b19-comparison.md)

| Wing α | B06 reference | B19 reference |
| --- | --- | --- |
| 0°, 2°, 4°, 6° | Supported | Supported, 64/64 operating panels at each angle |
| 8° | Supported | Section-polar support gap, 58/64 |
| 10° | Supported | Section-polar support gap, 56/64 |
| 12° | Supported | Section-polar support gap, 54/64 |
| 14°, 16° | Inadequate operating support at both angles | Section-polar support gap, 54/64 at each angle |

The B19 reference reports `section_polar_support_gap` for each unsupported angle. The first local crossing lacks supported state coverage and the highest sampled wing lift is at an unsupported sweep endpoint, leaving the wing peak unresolved. B06's public angle report identifies inadequate operating support at 14° and 16° and leaves both events unresolved. It gives neither a strip-level trigger nor an angle-specific numerical status for those two states. The VSM adapter records circulation, Reynolds convergence and strip closure failures separately from section-polar coverage, which includes lookup range, clipping and confidence. The published B19 angle flags establish a coverage gap. A nominal missing speed or rationale would produce a declaration gap under the contract. The sweeps here ran with resolved inputs. [B19 panel coverage](../../m2/vsm.md) · [B19 per-angle reasons](../../m3/vsm-results.json) · [VSM support logic](../../../../../src/planeopt/fw_successor_vsm.py) · [Declaration contract](../contract/CONTRACT-v1.md)

The service emits low-speed progress and records `timing.low_speed_s` when at least one VSM state is supported. That clock records preliminary partial diagnostic availability. A client must check support on the referenced source to credit a qualified milestone. The contract permits unresolved evidence and source-linked progress. M9 credited no qualified low-speed receipt. The available Plane UI readback checked saved cruise, installation and warnings and did not exercise the low-speed timing label. It establishes no UI mislabeling or unsupported credit. Preserve the existing clock and partial diagnostic visibility. [Progress contract](../contract/CONTRACT-v1.md) · [Service scheduling](../../../../../src/planeopt/fw_m5_schedule.py) · [Event timing](../../../../../src/planeopt/fw_successor_routine_events.py) · [Recorded UI checks](../workflow/b06/ui/README.md)

## Failure evidence and limits

- The B06 powered R roles `warm-high.launch.initial.level` and `design-high.launch.initial.level` each lack a compatible supported aerodynamic seed and stop before AVL. D records one and three AVL starts and operating points, respectively. Both D trims remain unresolved overall. The warm-high D state reaches attached-flow or combined-command bounds. At design-high, matched strip profile drag is incomplete, leaving the powered closure unresolved while D retains a conditional, evidence-resolved W3 failure of −15.10386°. A bounded direct recovery still needs execution on the corrected build. [B06 seed-gap records](replay-b06.json)
- Both signs of the warm-expected 8 m/s high-offset OFF parent hit the inverted travel interval in D and R and start no AVL. At the same +2° edge the LEVEL, FULL and STEADY parents retain six D native failures, with allowed differential collapsed to zero and no bracketed balance. R leaves those roles estimated and unresolved. The historical selector's omission after the OFF precheck is a demonstrated implementation defect. The direct reference retains all six failures. The replay establishes the omission on the saved trims. The R trims still need direct native evaluation to establish their margins. [B06 signed-role records](replay-b06.json) · [B06 direct roll interpretation](../workflow/b06/parent.md)
- VSM is a bare, neutral diagnostic. Installed stall, controllability and release evidence remain open. Keep W5, W7, P1 and W10 unresolved and preserve the two B19 flow5 pitch warnings and the B06 flow5 geometry exclusions. Keep the uncut mass and aerodynamic model and open W9 until final CAD verifies the motor and swept-disc relief and 15 mm post-cut clearance. [B19 diagnostic limitations](../workflow/b19/reduced.md) · [B06 installation and coverage](../workflow/b06/parent.md)

## Pitch-residual changes by physical role

The modeled equilibrium remainder is AVL pitch moment about actual CG plus the installed thrust moment in body axes. `pitch_residual_nm` is the Y component of `moment_body_nm` and counts once per role. Across the crossing subset, both arms' separate AVL Y moments remain positive and none of the associated W3 margins crosses zero. The largest W3 margin changes on these rows are 0.01303° for B06 `warm-expected.launch.initial.steady` and 0.00893° for B19 `warm-expected.launch.established.full`. Preserve the registered exact-sign gate. [Moment construction](../../../../../src/planeopt/fw_successor_direct.py) · [Recovery gate](../../../../FW_SOLVER_PUBLIC_RECOVERY.md)

The table gives D and R and the maximum absolute change per role across four pairs in µN·m, rounded for display. B06 peaks at 186.220 µN·m and B19 at 189.033 µN·m. The role joins were checked on frozen physical conditions within each wing. The projections retain full precision and the saved-result, scheduler, dense-case and observation digest links. Matching role names across wings describe corresponding mission roles on different geometry. Regenerate the table with `python -B docs/studies/fw-integration/m7/recovery/summarize_support.py`. [Table generator](summarize_support.py) · [B06 exact values](replay-b06.json) · [B19 exact values](replay-b19.json)

| Physical case ID | B06 D to R (abs delta) | B19 D to R (abs delta) |
| --- | ---: | ---: |
| `design-expected.cruise.pack_aft.level` | -4.215 to +9.588 (13.803) | n/a |
| `design-expected.cruise.pack_forward.level` | n/a | -17.117 to +6.276 (23.394) |
| `design-expected.launch.established.full` | n/a | +40.277 to -148.756 (189.033) |
| `design-expected.launch.established.level` | n/a | -0.430 to +1.143 (1.573) |
| `design-expected.launch.established.steady` | n/a | -19.703 to +10.633 (30.336) |
| `design-expected.launch.initial.full` | -20.020 to +2.266 (22.286) | n/a |
| `design-expected.launch.initial.steady` | -2.219 to +7.025 (9.244) | n/a |
| `design-high.cruise.pack_forward.level` | +42.089 to -36.735 (78.824) | +15.005 to -26.578 (41.582) |
| `design-high.launch.established.level` | +5.077 to -19.448 (24.525) | +5.707 to -16.965 (22.672) |
| `design-low.cruise.pack_forward.level` | n/a | +8.966 to -31.337 (40.303) |
| `design-low.launch.established.level` | -2.197 to +1.313 (3.510) | n/a |
| `design-low.launch.initial.level` | -10.759 to +7.805 (18.564) | -19.944 to +4.431 (24.374) |
| `warm-expected.cruise.pack_aft.level` | +8.673 to -25.062 (33.735) | +35.067 to -24.446 (59.513) |
| `warm-expected.cruise.pack_forward.level` | +14.919 to -9.090 (24.009) | n/a |
| `warm-expected.launch.established.full` | n/a | +17.088 to -159.048 (176.136) |
| `warm-expected.launch.established.level` | -5.226 to +1.802 (7.028) | -15.988 to +21.087 (37.075) |
| `warm-expected.launch.initial.level` | -3.775 to +4.225 (8.000) | n/a |
| `warm-expected.launch.initial.steady` | -12.094 to +8.839 (20.933) | n/a |
| `warm-high.cruise.pack_aft.level` | +186.098 to -0.122 (186.220) | -1.066 to +6.221 (7.288) |
| `warm-high.cruise.pack_forward.level` | +26.786 to -44.221 (71.008) | n/a |
| `warm-high.fast.level` | -50.807 to +28.488 (79.296) | n/a |
| `warm-high.launch.established.level` | n/a | +27.379 to -10.347 (37.726) |
| `warm-low.cruise.pack_aft.level` | n/a | +41.968 to -9.520 (51.488) |
| `warm-low.cruise.pack_forward.level` | n/a | +38.592 to -6.812 (45.404) |
| `warm-low.fast.level` | n/a | +2.416 to -33.715 (36.131) |
| `warm-low.launch.established.level` | -2.462 to +10.869 (13.331) | n/a |
| `warm-low.launch.initial.level` | +5.520 to -3.620 (9.140) | n/a |
