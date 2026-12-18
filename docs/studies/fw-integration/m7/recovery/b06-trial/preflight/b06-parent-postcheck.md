# B06 parent timing pair and installed numeric evidence

Both runs use the same 2.5° public B06 parent, installed wheel, mission, static work policy, CPU set 0–7, five workers, one math thread per library, 12,288 MiB aggregate cap and zero swap. The source and runtime pins and the separate held v1 attempts remain in the trial record. [Trial scope](../SCOPE.md) · [v1 reference](b06-v1-postcheck.md) · [A's timing disposition](../../STATUS.md)

| Configuration | Saved run | Saved index SHA-256 |
| --- | --- | --- |
| `stock-direct-v1` | `fw_routine-b6e976220c714c869c9f0fc9f7501288` | `563e1833873287ba01b04310950b16a4d20c583465690ed547f551309a219725` |
| `stock-direct-v2` | `fw_routine-20da0add3f314b86850fdcdc79140686` | `c4bfe27a13d32cd04c2b048c609b8287e44393e77e1a6c2119bf70e2a0634ae4` |

## Clocks and closure

| Observation in seconds | v1 | v2 | v2 minus v1 |
| --- | ---: | ---: | ---: |
| Client startup before submission | 1.287239237 | 1.301866395 | +0.014627158 |
| Provisional CG from four sources | 31.802394284 | 31.945888152 | +0.143493868 |
| Retraction of provisional CG | 657.497793317 | 671.831999886 | +14.334206569 |
| Complete CG from 41 sources | 657.498395632 | 671.832388044 | +14.333992412 |
| Complete-CG excess over 90 s | 567.498395632 | 581.832388044 | +14.333992412 |
| Commit notice received | 718.556766047 | 732.926227981 | +14.369461934 |
| Ordinary reply received | 718.744930545 | 733.112247327 | +14.367316782 |
| Durable client receipt | 719.222710264 | 733.582616585 | +14.359906321 |
| Durable receipt excess over 300 s | 419.222710264 | 433.582616585 | +14.359906321 |
| Separate full capture including fsync | 3.176655132 | 3.150184013 | −0.026471119 |
| Fsync within the separate capture | 0.824778153 | 0.864642585 | +0.039864432 |
| Separate installed saved reader | 1.791054254 | 1.779313583 | −0.011740671 |

Raw client event lines 60, 758 and 759 bind the v1 provisional CG, retraction and complete CG. The corresponding v2 lines are 60, 761 and 762. The timing boundary for the durable receipt covers submission, the same-server preview, solving, delivery and receipt persistence. In this pair v2 complete CG took 2.180% longer and durable delivery took 1.997% longer. Both arms missed both targets. A authorized a reverse-order control after the edit to assess the apparent slowdown. Timing parity remains unresolved. [A's timing disposition](../../STATUS.md)

The mission, full capture and installed reader each recorded a zero original wait and an independent clear closure for each arm. Each capture hashed 2,279 regular files and verified eight directories, then synced the files, result directories, runs directory and design directory. Total saved bytes were 527,057,791 and 527,223,207. Counts for operating work matched at 159 planned and accounted, 141 dispatched and 236 uniquely matched native launches, reaps and completed operating points, with zero retries, reuse or estimates. Planned support was 136 direct, 18 excluded and five unresolved in both. Scope peak charge was 6,208,831,488 B and 6,036,668,416 B, with zero swap and zero full memory pressure avg10 on both arms. The recorded AVL process-time sums were 3,280.5173 s and 3,351.3427 s. [Receipt bindings, resource observations and numeric summaries](b06-parent-postcheck.json)

## Saved evidence for engineering review

The two installed readers report the same governors, signed-roll ranks, complete CG outcome, 13 warnings and installation. The power values shown below agree at saved precision. Some other floating-point values differ, including thrust and endurance at very small magnitudes. Each numeric row names its saved run and references the original case, record and dense object when available. [v1 numeric case rows](b06-v1-points.jsonl) · [v2 numeric case rows](b06-v2-points.jsonl)

| Quantity | Governing or selected observation for both parents |
| --- | --- |
| W2 formal static margin | `design-expected.cruise.pack_aft.level` gives −0.117951598 MAC. The worst margin to the required range, including the model band, is −0.187951598 MAC. The independent wider roster reaches −0.193998287 MAC at `design-low.cruise.pack_aft.level`. |
| W3 symmetric pitch trim | `warm-expected.launch.initial.off` gives +18.2851° and a worst margin of −13.618433333°. |
| W4 common roll | Unresolved. The model-only diagnostic is 0°. The high-pitch edge at `warm-expected.launch.initial.off` limits surface travel. |
| W5 at 8 m/s | Both signs at `warm-expected.launch.initial.off` and the low pitch setting show a −6.977900667° equivalent command shortfall. Both signs at high pitch have an empty signed interval with upper-minus-lower width −0.5702°. These margins have different failure bases. |
| W5 at 10 m/s | Both signs at `warm-expected.launch.established.off` and the low pitch setting show a −6.878820324° equivalent command shortfall. The primary matrix tested 46 of 48 settings and W5 remains unresolved across the aircraft envelope. |
| W6 lateral static stability | `warm-high.cruise.pack_aft.level` gives `Cn_beta` 0.011268 1/rad against the 0.04 floor. |
| W12 Dutch roll | `warm-high.cruise.pack_aft.off` gives a damping ratio of −0.0243359 against the 0.08 floor. |
| Level-cruise electrical demand | `warm-expected.cruise.pack_forward.level` gives 18.085520689 W and `warm-expected.cruise.pack_aft.level` gives 19.481521962 W at 12 m/s. |
| Complete CG and low speed | Modeled checks failed at all 17 CG stations. The stall guard is unavailable and no station is proposed. The bare VSM supports seven of nine angles, with section-polar gaps at 14° and 16°. Local, wing and physical stall remain unresolved. Both Flow5 contour roles remain excluded. |

The uncut model has motor coordinates `[0.3687, 0, 0.016]` m and thrust point and 254 mm disc centre at `[0.401, 0, 0.016]` m. The root-axial screen reports possible motor overlap and disc separation. W9 remains open pending the physical CAD cutouts and 15 mm swept-disc clearance after cutting. The browser verification, edit comparison and separate targeted recheck have their own evidence and clocks. [Numeric requirements, warnings, installation and support](b06-parent-postcheck.json)
