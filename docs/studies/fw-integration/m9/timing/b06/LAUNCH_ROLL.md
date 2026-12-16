# B06 launch and signed-roll evidence

The four B06 nominal pairs retained the same physical inputs and matched case roles. Final requirement assessments and diagnostic dispositions stayed the same. R omitted six native roll probes that recorded individual failures in D. Two scheduled R launch roles stopped before AVL with seed-initialization gaps. Their D counterparts ran AVL and both remained unresolved overall, with different observed gaps. D is `stock-direct-v1` and R is `stock-reduced-v1`. [Sealed B06 audit](report.json) · [Candidate release](https://github.com/M0ooBot/Optimizer/blob/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate/README.md)

## Signed roll

The six omissions are `warm-expected.launch.initial.{level,full,steady}.roll.{minus,plus}.high`. They share 8 m/s, a +2° pitch offset and the specified signed helix of ±0.07. Each D role had a supported parent, one completed native diagnostic at a collapsed `[−0.0°, 0.0°]` differential interval, and an individual `fail` because signed travel did not bracket a balanced command. The endpoint residuals in each role have the same value and sign because the two endpoints coincide. These are off-nominal (`w4_nominal:false`) diagnostics. Each R role has zero native starts and ends `estimated`, `estimate-only`, `unresolved`. R publishes a final estimate for each omitted role. The table shows the same signed values for both helix signs in every pair.

| Exact parent at high offset | D/R pitch (°) | D direct travel margin (°) | R estimated shared-travel margin (°) | R estimated local-travel margin (°) |
| --- | ---: | ---: | ---: | ---: |
| LEVEL | 19.51503 / 19.50982 | −6.967208410937321 | −6.962568129608033 | −6.472388129608034 |
| FULL | 10.93213 / 10.93135 | −6.943467685021624 | −6.943278007369731 | +2.125371992630269 |
| STEADY | 16.62904 / 16.61601 | −6.9542942135620995 | −6.951290393762846 | −3.567300393762845 |

For each sign at high offset, R ranked OFF worst at an estimated −7.248572547628383°, with the other estimates 0.2860° to 0.3053° above it. The source selects estimates within 0.25° of the minimum in each `(speed, sign, offset)` group. The OFF parent reaches 20.2851° at this offset, giving an inverted differential range of `[+0.2850999999999999°, −0.2850999999999999°]`. Both arms returned the same OFF travel-precheck failure of −0.5701999999999998° and zero native probes for that role. R replaces OFF's provisional estimate with that precheck. High-offset candidates with reported direct margins drop from four to one per sign. The selected governor moves from D LEVEL to R OFF, so the 6.397° change in the headline comparison comes from comparing a native-backed result with a precheck for a different parent. D and R retain the same OFF high-offset failure. The FULL parent's positive local estimate does not apply to its shared 0° travel, where R also forecasts a deficit. [Sealed comparisons](details.jsonl.gz)

This is exact-role evidence of false-exclusion risk in the signed governor screen. D's strongest recorded deficit for each 8 m/s high-offset sign is a role R leaves unresolved, with the same six exclusions across all four pairs. It does not establish the direct margins at the R trim commands. At low offset both arms retained all four native margins per sign. The governor changed from OFF at −6.977900666551078° to LEVEL at −6.9780204432415776° as the LEVEL control setting shifted. Both governors fail. The aggregate W4 assessment is unresolved in both arms. [Sealed B06 audit](report.json)

## Powered launch

The two roles below are the only launch roles that have D AVL starts and zero R starts. Both R jobs were dispatched logically, made one electrical lookup each, and stopped before an AVL call or local prediction iteration. The exact R gap is “Compatible mission seed with supported aerodynamic loads unavailable.” Neither R role produced a direct equilibrium or native attempt. The retained source does not establish what stock AVL would have returned had R proceeded at either role.

| Exact launch role | D completed AVL points | Retained D result | R result |
| --- | ---: | --- | --- |
| `warm-high.launch.initial.level` | 1 | 10° angle of attack, 5° symmetric elevon, +0.15385988012422358 N·m pitch residual. Outside attached-flow angle or combined command bounds. W3 unresolved. | No direct attempt. W3 unresolved. |
| `design-high.launch.initial.level` | 3 | 7.42256° angle of attack, 19.77053° symmetric elevon, −7.354596149783399e−06 N·m pitch residual. Aerodynamic equilibrium evidence supports a conditional W3 failure with a −15.103863333333335° worst margin. Overall LEVEL state unresolved due to incomplete matched strip profile drag. | No direct attempt. W3 unresolved. |

The D warm-high attempt completed as a process, and its result remains outside the declared model bounds. The D design-high result retains a resolved aerodynamic W3 comparison and still lacks the supported strip-drag closure required for the overall powered state. The R seed gaps explain missing native work rather than failures of an R native calculation. Final W3 fails in both arms and retains `warm-expected.launch.initial.off` as its governor. W5 stays unresolved. The warm-expected 8 m/s powered parents that remained supported also shift, for example LEVEL elevon 17.51503° → 17.50982° and STEADY elevon 14.62904° → 14.61601°. These are changes in solved states. The nominal inputs are identical. [Sealed comparisons](details.jsonl.gz)

## Reconciliation and scope

Each pair records 159 logical cases accounted, including 155 mission cases. AVL starts, completed points and reaps agree at 236 for D and 144 for R, with zero retries. Phase starts are launch 84/44, roll 46/40, cruise 59/30, fast 30/13, grid 17/17 and static 0/0. The six omitted native roll probes explain the entire six-start roll reduction. The two pre-AVL launch gaps account for four of the 40 fewer launch starts. The remaining launch start differences involve roles with at least one start in both arms. B06 is ineligible for Flow5 geometry and logs zero Flow5 processes. Each attempt has 15 VSM library calls. [Sealed B06 audit](report.json)

Of 94 missing metric comparisons per pair, 54 are absent on both sides (14 cruise, 40 roll), 28 launch metrics are absent on R at the two seed-gap roles, and the six omitted roll roles each lack an R direct margin and a D estimated margin. The sealed audit also retains 803 comparisons within its existing bounds, 1,165 comparisons without an applied bound, and 34 sign changes per pair across 17 pitch-residual and 17 body-Y-moment entries. Those sign changes are tracked under both fields. They carry no threshold or independent acceptance judgment here. M8 owns the qualification verdict. [Sealed comparisons](details.jsonl.gz)

## Portable projection and offline replay

The path-free [four-pair projection](launch-roll.json.gz) is 38,376 compressed bytes. The gzip SHA-256 is `0685ff2287f95b4fab7048ed39720c2ffcda47ffa0f6cc625a1abaae1dd03341` and the decoded JSON SHA-256 is `74cd4cb0989c04d65f4a277ba7568b460153d2fd342cfd9e14c45a791e60c48d`. The gzip header stores zero time and no original filename. The projection retains exact values and artifact links. It excludes the original saved bodies. Verify either digest without the private exchange.

```bash
b06=docs/studies/fw-integration/m9/timing/b06
sha256sum "$b06/launch-roll.json.gz"
gzip -dc "$b06/launch-roll.json.gz" | sha256sum
```

Use the `dd628e3f` audit and details from this directory and the sealed private B06 exchange with manifest SHA-256 `1ee2f778f60015e0041ebb9d455b8f679d6231d8d8dd24d914eea2b254fa2115`. The script verifies all eight compressed and uncompressed originals, binds normalized-comparison details to the sealed audit, and emits only selected fields. The replay records per-arm exact `result.json` hashes, role IDs and original attempt ordinals, with separate dense-object and observation hashes. The earlier audit verified the dense objects. This replay reads the saved `result.json` bodies and their retained references. [Replay script](launch_roll.py) · [Exchange verifier](../saved_result_exchange.py) · [Synthetic tests](test_launch_roll.py)

```bash
taskset -c 21 nice -n 19 python3 -I -B -m unittest discover \
  -s docs/studies/fw-integration/m9/timing/b06 -p test_launch_roll.py -v
taskset -c 21 nice -n 19 python3 -I -B \
  docs/studies/fw-integration/m9/timing/b06/launch_roll.py \
  --bundle "$B06_PRIVATE_BUNDLE" > "$STUDY_TMP/b06-launch-roll.json"
```

The eight-body replay matched the decoded JSON SHA-256 above. It used the sealed archive, with zero solver launches or live catalog reads.
