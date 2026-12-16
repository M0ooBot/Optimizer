# B06 stock direct parent

The installed `fw-successor-routine-v1` screen completed B06 under `stock-direct-v1`. It confirms that the 2.5° parent has high symmetric elevon demand and poor modeled roll margin, so the predeclared 3.5° washout trial addresses a measured problem. Evidence from this parent alone leaves the direction and size of the change open. [Sealed proposal](../B06-PROPOSAL.md), [authenticated geometry rebind](../rebind-b06.md)

## Installed result and wire check

| Identity | Value |
| --- | --- |
| Source and installed wheel SHA-256 | `8d70dcd1dae579ee0488bf99043e5a02e33ca01b`, `e93ba564c65a25afef4b1ae459d1ecdf57ec39ae9a13a7e541031150d2512a50` |
| Saved run | `fw_routine-d6b177fec7bf4d29ae81308391a91271` |
| Plan fingerprint | `31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4` |
| Preview response SHA-256 | `5debbbdf6b412f6004a9895e55344dcc4dc82a7ade07629ea8d7e8d3c49d7a60` |
| Screen response SHA-256 | `2d1cd9ee5cc0353749d5d8d5c61e61aeed03fc2383f4d27041f0153508d1fe7b` |
| Screen events SHA-256 | `6f30cd16565fd1dd66775b405d492009ff161adf7e27e412b36b79427af4cc12` |
| Saved result SHA-256 | `021584e964a94fb4894b0918b7d352825eb60159c6070d71dff73ff7567ac552` |

The request and response bytes match both receipts. The preview and screen have the same canonical plan preimage and all 159 ordered case IDs, conditions and dependencies. This includes the 8 and 10 m/s launch points, 12 m/s cruise, 16 m/s fast and the independent 8 m/s VSM diagnostic. The preview emitted two events and started no solver. All 782 screen events, including the terminal commit, validate against the v1 schema. Sequence numbers are contiguous, times and counters are monotonic, and each native start has one matching reap. [Preview request](../requests/b06-preview.json), [screen request](../requests/b06-screen.json), [v1 schema](../../contract/schema-v1.json)

The final ledger accounts for 159 cases with 141 dispatched. It records 136 direct, 18 excluded and five unresolved cases. The 18 exclusions are 16 launch combinations outside the declared variation scope and two flow5 contour exclusions. Four unresolved 8 m/s high-mass launch cases reached attached-flow, command or profile-support limits. The fifth unresolved case is the partial VSM diagnostic. The ledger records 236 AVL starts, reaps and returned points, no retries or reuses, and 15 separate in-process VSM calls. All AVL starts matched their saved case, command and lattice entries. The 234 distinct command and lattice objects verified against their recorded SHA-256 digests. The client observed complete CG at 688.690 s, the commit event at 751.670 s and the response at 754.957 s. The run missed both the 90 s complete-CG and 300 s response targets.

## Trim, loading and authority

Warm aft cruise power-off reproduces the proposal's +13.28° symmetric command and 4.72° of travel remaining at the edge of the ±2° model band, using physical stops of ±20°. The largest absolute supported longitudinal command is +18.2851° at warm 8 m/s launch power-off. Its model-band edge reaches +20.2851°, with −0.2851° remaining at zero differential. Its symmetric trim requirement W3 has a limit of ±6.6667° and a worst margin of −13.6184°. W4 reports zero common travel as an aerodynamic diagnostic. The stall-guarded W4 result remains unresolved.

The primary signed launch matrix reports local failure for all 48 settings. Of these, 46 have native probe evidence and two have an empty travel interval at the warm 8 m/s upper pitch-band edge. Both limiting signs belong to the warm 8 m/s power-off launch at the lower pitch-band edge. They return −6.97790° equivalent margins at signed targets of ±0.07 because the allowed differential interval at the diagnostic common cap of zero cannot bracket balance. The equivalent margin comes from the endpoint residual and local control slope. Corresponding native probes were within the allowed interval. W5 aircraft-level authority remains unresolved.

At the parent fin joint, the projected main-wing half-span is 0.466092 m. The table integrates matched AVL wing-strip lift within that span, using an outer region beginning at 0.279655 m from the centreline on both sides. Fractional edge strips are weighted by interval overlap, assuming uniform lift within a strip. The denominator is lift within the clipped main-wing domain. All four direct cases had complete matched strip-profile coverage. The corresponding native commands verified against their saved hashes.

| Warm 12 m/s cruise case | Symmetric command (°) | Installed thrust (N) | Electrical power (W) | Outer lift (N) | Share of clipped lift |
| --- | ---: | ---: | ---: | ---: | ---: |
| Forward power-off | 10.84749 | 0 | — | 3.1130 | 43.28% |
| Forward level | 10.57213 | 0.55991 | 18.0855 | 3.0860 | 43.05% |
| Aft power-off | 13.27933 | 0 | — | 3.2892 | 45.47% |
| Aft level | 12.96496 | 0.63896 | 19.4815 | 3.2605 | 45.21% |

The aft station loads the outer region more than the forward station at either power mode, making both fixed stations relevant to the trial. For a shape comparison, integrate both revisions over the same shared projected region and use the same units and force basis. An inviscid strip-load fraction measures loading distribution. The historical first-section crossing and installed physical stall require their own evidence. [Comparison method](../../../../../../tools/fw_m7_compare.py)

## Findings outside the proposed change

- W2 governs at design-day expected aft level cruise, with static margin −11.80% MAC against 4–15% MAC and a ±3 percentage-point model band. The 17 direct grid stations all fail the modeled check. The unavailable stall guard leaves the grid disposition inconclusive and no station is proposed.
- The saved reader surfaces high W6 and W12 warnings. Warm high-mass aft level cruise gives `Cn_beta` = 0.011268 rad⁻¹ against 0.040 rad⁻¹, with a modeled interval of [0.008451, 0.014085] rad⁻¹. Warm high-mass aft power-off gives Dutch-roll damping ratio −0.024336 against 0.08, with a modeled interval of [−0.072085, 0.005722]. These warnings are in the saved reader on the pinned wheel. The initial screen response warning list contains W2, W3, W4, W5, W7, P1, W9 and W10 plus the cutout and both flow5 coverage warnings.
- Bare neutral VSM supports seven of nine angles, from 0° through 12°. The 14° and 16° samples remain visible with inadequate operating support. The local event and wing peak both remain unresolved. The saved reader exposes the VSM curve and strip evidence. The two excluded flow5 slots have an explicit geometry reason and no series.
- The uncut installation keeps the motor at x = 368.7 mm and the thrust point and nominal 254 mm disc at x = 401.0 mm. The root-chord axial screen flags possible motor overlap and nominal disc separation. The actual motor and swept-disc cutouts remain unresolved. Keep W9 open until final CAD verifies both cutouts and 15 mm post-cut disc clearance.

The parent gives a defensible basis to run the one-degree trial. A preference requires lower supported outer loading, lower governing absolute pitch and improvement for both signed roll limits beyond the applicable uncertainty, with power, stability, support and installation checked on matching conditions. The parent supplies no evidence that the twist change will recover the static-margin or lateral-stability shortfalls. W7, P1, W9 and W10 remain open. [Proposal comparison and withdrawal rules](../B06-PROPOSAL.md)
