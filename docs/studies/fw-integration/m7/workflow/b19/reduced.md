# B19 stock reduced and historical workload replay

The installed `stock-reduced-v1` screen completed as `fw_routine-d619fc6cb38749a78fe510cf90aa75ae` on service `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a`. The plan fingerprint was `f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925`. All 151 logical entries were accounted for, with 130 direct, 16 excluded and 5 unresolved. The run kept the default static scheduler, five workers, eight logical CPUs and one math thread per worker. [Request](../requests/b19-reduced-screen.json) · [Direct and reduced comparison](direct-reduced-comparison.json)

| Measure | M7 direct, measured | M7 reduced, measured | Sealed M5 reduced | Historical selector projected onto measured M7 |
| --- | ---: | ---: | ---: | ---: |
| AVL starts outside signed roll | 179 | 82 | 82 | 82 |
| Signed roll AVL starts | 96 | 96 | 24 | 24 |
| Total AVL starts | 275 | 178 | 106 | 106 |
| Direct signed settings | 48 | 48 | 12 | 12 |
| Estimate-only signed settings | 0 | 0 | 36 | 36 |

M7 bounded powered prediction used 44 direct checks across 38 cases. All 99 non-roll mission roles have the same per-case AVL start counts, support and checks as the sealed M5 reduced arm. The 97-start reduction from the measured M7 direct screen occurred outside signed roll. The measured reduced screen started and reaped 182 native subprocesses, attempted and completed 190 points, and ran 17 in-process VSM calls. This includes four flow5 starts and 12 flow5 points. There were zero native retries and one exact reuse. [Historical comparisons](reduced-history.json)

M7 checks all near-tied parents within 0.25° for each speed, sign and pitch setting. All four parents fell within the band in each of B19’s 12 groups. The common diagnostic travel was 10.2747°, and the groups’ margin spreads were about 0.030–0.082°. The client saw 168 provisional estimates. The service retracted 120 when the authorizing evidence or selection changed and the remaining 48 when direct probes superseded them. The checked ledger contains zero terminal estimate-only settings and zero unfinished estimates. [Estimate lineage and work](direct-reduced-comparison.json)

## Measured decisions and delivery

The current direct and reduced M7 records join all 147 mission roles on their physical conditions. Support and check dispositions agree. All 821 comparisons with an existing tolerance are within it, and 1,095 finite comparisons have no specified tolerance. The maximum absolute changes include 0.00230° in angle of attack, 0.00281 N in lift and 0.1743 W in electrical power. W6 and W12 retain the same failure and governor. Both flow5 phases retain the same selected roles and high pitch warnings without an axial tolerance crossing. The bare neutral 8 m/s VSM remains partially supported at four of nine angles. W5, physical stall, hand launch release and final CAD clearance remain open. [Per-case evidence](direct-reduced-comparison.json)

The client received geometry at 0.755 s, low-speed evidence at 10.240 s, aerodynamic evidence at 39.248 s, launch at 39.338 s and provisional CG at 45.338 s. Complete CG arrived at 1,157.817 s and the final response at 1,219.806 s. Both the 90 s and 300 s targets were missed. The compared M7 records used different package fingerprints. These individual receipts establish the observed delivery times only. [Performance trial rules](../../../../../FW_SOLVER_SPEED_TRIALS.md)

## Solver-free historical selection replay

The replay verified all 24 launch and common-travel source observations, then reran the sealed M5 criterion on the final measured M7 parents. It chose the exact 12 sealed roles, the six signed settings at each warm expected power-off launch parent at 8 and 10 m/s. The original M7 run measured all 48 settings. Keeping only the selected 12 in the projection retains 24 measured roll starts and 82 measured non-roll starts, which reproduces the historical 106-start count. The projected W5 assessment remains unresolved and retains `warm-expected.launch.initial.off.roll.minus.low` as its governing direct setting at 2.63962° margin. [Historical workload replay](m5-workload-replay.json)

The 36 replayed estimates exactly match their historical forecasts for pitch, required signed roll and travel margin. Against the corresponding measured M7 probes, all 36 of each comparable metric are within the frozen 0.25° limits. The largest command or margin error is 0.006695°. Twelve probes lack a supported parent for authority and all 36 forecasts lack a direct parent lift value. The replay assigns estimate-only evidence to these roles. Its workload projection carries no elapsed time or resource result. A native run with the historical selector would be a separate trial.

## Provenance and replay commands

| Artifact | SHA-256 |
| --- | --- |
| Installed reduced wheel | `07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5` |
| Reduced model package | `1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce` |
| Reduced saved result | `635c8399f41576f355348f1f63983b1fcf28d9f75ca65c5136c7b7081307be2d` |
| Reduced saved scheduler | `07bd3fa3b7978d87ea5c087772b7476022d01d8315e31e8c4b306acd7e6cc253` |
| Reduced request | `a4e74e2aab413ebc7c9f84161fdb29fead3c50ce4e28f1f3a3e863670b85dfd6` |
| Reduced response | `e745f64d60ed7dfe5ec5ccfccaf5b3f08328ea8d92f8bd76805c6b38fa482feb` |
| Reduced client events | `17e40bf21957f5b43aa77c033520c6a2e9f7cdb3c3456ca384b25d144b20f02c` |
| Reduced client receipt | `d4493596cf29d8cf532512c3db4da7e1e13f9c8f5071180cebe452eec1df1e9c` |

Set `DIRECT` and `REDUCED` to the respective receipt directories or restored result indexes. Use fresh destinations. Replaying with the result index preserves the saved observations but omits the separate client clock.

```sh
PYTHONPATH=src:. python -B tools/fw_m7_compare.py b19 "$REDUCED" reduced-history.json
PYTHONPATH=src:. python -B tools/fw_m7_compare.py b19-current "$DIRECT" "$REDUCED" direct-reduced-comparison.json
PYTHONPATH=src:. python -B tools/fw_m7_m5_replay.py "$REDUCED" m5-workload-replay.json
```

## Portable comparison subset

Extract the [reduced comparison ZIP](reduced/b19-reduced-comparison.zip) into a fresh directory. Its SHA-256 is `5e8d53f760757e8fba08b0832a5abcd0fcca8e96fb1fad2f7f7dda2cc14370ee`. The [manifest](reduced/manifest.json) records the 11 exact files. They include both client captures, 996 ordered screen events, the saved result and scheduler, and the VSM object required by the comparison. This subset omits most raw native output. The complete run remains on the original host.

Use `designs/flying-wing-1/runs/fw_routine-d619fc6cb38749a78fe510cf90aa75ae/result.json` within the extracted directory for numerical replay away from the original host. Use the separately [restored direct result](README.md) for the other arm. The original absolute paths remain in the receipts. Use the client receipts for timing because a relocated result alone retains service clocks only.
