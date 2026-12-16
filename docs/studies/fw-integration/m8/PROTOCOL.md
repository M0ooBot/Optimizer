# Independent evaluation of the flying-wing routine

**Registration in progress.** This records decisions made before M7 publishes its support table. The signed-off population, numerical policy and evaluator revision will be identified by the SPLIT entry in [STATUS](STATUS.md). There is no blind result or tuning clearance here.

## Authority and development set

The [parallel plan](../../../FW_SOLVER_PARALLEL_PLAN.md) and [M8 specification](../../../FW_SOLVER_GENERALIZATION.md) govern this study. Planning revision `af00dada76fa7b86069274c3127081b4c7b7c4c1` has parent `6608412a2b4af704bde5066227737d0f7b31fdac`. Git blob IDs at the planning revision follow.

| Document under docs | Git object |
| --- | --- |
| FW_SOLVER_PARALLEL_PLAN.md | `75ca822e47be9821d679c759b2a04d3f285f1ad4` |
| FW_SOLVER_GENERALIZATION.md | `6a737c1d60d39378e0068378e807d53be93c476f` |
| FW_SOLVER_INTEGRATION.md | `c1f3212c918fbe3930d3d57cb792c0e7c1434c53` |
| FW_SOLVER_SPEED_TRIALS.md | `c8af783b6e24775e28ae225936f5487e2403560d` |
| FW_RESULTS_AND_DIAGNOSTICS.md | `9adc6707e7098978cf4f0e85773d9924503c9a1f` |
| FW_ROUTINE_EXECUTION.md | `ba88d527772b7eba245e7a702a5448d01f2c5e8e` |

B19, B06, all other previously examined aircraft, their descendants and synthetic controls are public development material. The [M0 fixture manifest](../m0/fixture-manifest.json) supplies both development exports. For B06 use the complete `b06` source at `0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae`, including its intent, workbook and catalog. Verify the geometry with `git rev-parse 0cc24c4a:designs/fw1-b/flying-wing-1/geometry/b06` against `3b928e8d57d06a04003e93242e72e6a19a5d3f82`. Retain the old screen separately. Confirm current import eligibility under CONTRACT before using this as a second full mission. If incompatible, record the reason and obtain a compatible public revision. Development results never count toward the independent sample.

## Selection and custody

1. Bind the exact CONTRACT and normal importer. Inventory eligible, genuinely independent sources first. Record each import, exclusion and reason. Fill short strata only with independently constructed designs that pass the same input checks. Keep generated and sourced results separate. Do not run the candidate or use any predicted outcome to choose a design.
2. Hold out whole families. Group ancestors, shared design templates and equivalent normalized geometry, including reflection, station resampling, section identity, controls and hinges. Compare normalized leading and trailing edges, twist, fin and hinge locations on common span stations. Manually adjudicate nearest neighbours within and across strata, including the public population. Unresolved kinship counts as one lineage. Keep a separate unused reserve family.
3. Select two independent parents per primary stratum from the three planform strata in §8.1. Within a stratum order eligible independent lineages by SHA-256 of the private fixed-length random seed followed by the canonical lineage digest. Take the first two distinct lineages, breaking ties by canonical source digest. Retain every exclusion. A shortfall restricts the claim. Never substitute a case after observing a solver result.
4. Prescribe one exact edit per parent and bind the objective, constraints, acceptable losses, physical uncertainty, coupled stress condition and challenge matrix before scoring. Recompute geometry, component mass properties, CG, inertia, installation and dependent inputs. Check for stale reuse even when array lengths match. Keep motor, thrust point, disc and interference visible, preserve uncut mass and aerodynamics, and leave W9 open for the cutout and 15 mm post-cut clearance.
5. Keep inputs, seed, random salt, answer key, logs, telemetry, temporary runs and reviewer traces in evaluator-only storage outside Git and synchronized folders. Publish only a salted commitment and public methodology. Verify the commitment immediately before scoring and before disclosure. A material support change reopens the split and halts tuning. Retire any exposed set to regression after a fix.

## Scoring decisions

Compare independently enumerated conditions with preview, dispatch, evidence, report and plots. Keep aliases, attempts, estimates, diagnostic gaps and raw support distinct. For each physical quantity check dimensions, basis, reference, definition and supported area before applying [M4 ceilings](../m4/reduction-protocol.md#paired-acceptance) and stricter applicable tests. Require exact native equivalence on matched work under [M9](../../../FW_SOLVER_SPEED_TRIALS.md). An unbounded quantity remains unassessed. A tolerance never excuses a threshold crossing. Rank the full eligible set independently and inspect the union of reported and recomputed limiters, ties and boundaries per speed, pitch, parent and sign. Rebuild independent decks for at least one parent per family. Model agreement alone cannot validate the physics.

For each preference, first require compatible coverage and independent support. A newly violated hard constraint blocks preference for that revision. Opposing new failures or unresolved decision-critical evidence require abstention. Among eligible revisions enforce every declared loss limit before comparing the primary objective. Require improvement beyond the sum of both uncertainty bounds and the predeclared materiality threshold. Equality is inconclusive. Record the signed change and both margins even on ties. Score unjustified confidence, missed regressions, false exclusions and reversals individually. For a cross-family claim require at least one decisive supported pair per claimed family and both an improvement and a regression overall. Weight families equally. Abstentions never count as wins. A single failed gate remains visible regardless of averages.

Give a fresh reviewer only parent evidence and objectives in isolation. Record access and seal their exact edit, direction, caveats and withdrawal conditions before revealing the compatible variant. Run at least one such proposal as an additional newly bound revision. Report it separately from prescribed edits. Preserve original and repeated outcomes, family denominators, coverage by state, confusion tables, worst signed and absolute errors, case IDs, discrepancies and method-specific restrictions.

## Capacity and stopping rules

Use the [D/R/F matrix](../../../FW_SOLVER_PARALLEL_PLAN.md#shared-compute-and-qualification-rules). Rotate D/R/F, R/F/D and F/D/R in privately seeded sample order. Keep all three when workload and binary both change. Document identity before collapsing any arm. Allow no numerical retries beyond the frozen engine policy. Permit one identical repeat per affected run only for a documented external infrastructure interruption, keeping the first attempt. Do not rerun unfavorable outcomes. Stop on lost isolation, changed hashes, unsafe resource pressure or missing reservation. Record remaining work as incomplete.

The minimum 12 designs need 36 requests with three distinct arms. Historical planning inputs are [1,996 s for expanded direct](../m3/expanded/expanded-results.md) and [743.55 s and 328.14 s for the two reduced paths](../m6/RELEASE.md). At those rates the core would take about 10.23 hours on one host, before independent decks, review edits, retries and uncertainty. The direct baseline omitted flow5. Rebudget from measured public runs and storage footprints before launch. Reserve the host in STATUS and acquire the shared lock. No private execution before M7 FREEZE and verification of the frozen candidate, agreed resource envelope and isolated evidence path. No change to default behavior or physical qualification follows from this study.
