# M8 numerical policy for development decisions

This registration applies to modeled decisions under [M7 CONTRACT](https://github.com/M0ooBot/Optimizer/blob/f8bf5a88701dc2564e90684ebcd1bf7e626f5edd/docs/studies/fw-integration/m7/contract/CONTRACT-v1.md). It precedes private generation and scoring. Study thresholds below define what the comparison can resolve. They do not change aircraft requirements. Keep the original threshold, sign, inclusivity, model band, reference, units, validity domain and prerequisite chain on every row. Use the stricter applicable rule whenever limits overlap.

## Like-for-like measurements

For D versus R and D versus F, use [M4 paired acceptance](../m4/reduction-protocol.md#paired-acceptance). The maximum absolute difference is the amount below, with zero additional relative allowance except for electrical power. Use the same amounts for investigating rows near a boundary and limiters near one another. Always retain the actual lowest margin and sorted identities. A near tie expands the inspected set. It cannot excuse a missing case, support loss, sign error, classification change or missed governor.

| Quantity at the same physical reference | Difference or investigation width |
| --- | ---: |
| Lift | 0.10 N |
| Each moment component | 0.02 N·m |
| Each angle and achieved or remaining control travel | 0.25° |
| Electrical power | 0.05 times the absolute direct value in W |
| Steady climb speed and target margin | 0.10 m/s |
| W6 yaw or roll slope and signed margin | 0.005 rad⁻¹ |
| W12 Dutch-roll damping ratio | 0.005 |

At zero reference power require zero difference. Do not divide by a small reference. For power ranking compare absolute margins in W with a width of 5% of the smaller absolute direct demand. Require exact signs, case roles, settings and prerequisites. For R versus F and changes confined to native execution, require [M9 exact equivalence](../../../FW_SOLVER_SPEED_TRIALS.md#rules-for-every-timing-claim) on matched work, including warnings and model support. An unlisted quantity with no independent limit remains unassessed. Exact equivalence cannot replace an independent calculation.

Use [M3 balance tolerances](../m3/mission-protocol.md) of 0.003 N normal, 0.0003 N·m pitch and 0.01 N axial for steady equilibrium. Held-path excess has no zero axial requirement. Matched-lift roll requires 0.002 N lift and 0.00002 rolling moment coefficient. Retain the [raw reconstruction thresholds](physics.md), including 1e−5 s⁻¹ on matched nominal roots, only for compatible raw representations. Missing input or transformed reference evidence prevents the associated claim.

## Parent and edit

Assign the objective at registration by the single requested edit. For fixed-fin rise or area, maximize the minimum applicable W6 yaw stiffness margin. For washout, maximize the minimum signed pitch-stop margin. For a hinge edit, maximize the minimum signed remaining roll travel. Check every applicable atmosphere, mass, station, speed, parent, pitch and command sign before reducing to the minimum. Use rad⁻¹ for stiffness and degrees for travel. The material difference is 0.005 rad⁻¹ or 0.25° respectively. These are analyst-selected resolution floors based on M4. They confer no physical confidence level.

Compare variants using the independently reconstructed signed margin intervals. Take the minimum of all lower endpoints and separately the minimum of all upper endpoints. Require the less favorable endpoint of the difference to exceed the positive materiality floor for improvement, or the more favorable endpoint to fall below the negative floor for regression. A point estimate needs independent justification for zero uncertainty. Unknown bounds, an overlapping interval or equality requires abstention. Count either endpoint crossing an applicable hard constraint as decision-critical.

Protect equivalent direct support and the prescribed hard constraints first. Enforce all bound requirements, both cruise stability criteria, roll and pitch travel, power availability and steady climb. A candidate that introduces a hard failure cannot be preferred. Never call both infeasible designs a successful recommendation. Among supported designs allow at most 5% additional matched electrical demand relative to the parent, 0.10 m/s loss of steady climb margin, 0.005 rad⁻¹ loss on either stability slope margin, 0.005 loss of damping margin and 0.25° loss on either travel margin. Use zero additional loss allowance on any other declared hard margin with comparable evidence. Evaluate loss against worst compatible endpoints. If allowance compliance cannot be determined, withhold the preference. Missing physical validation stays visible even on a model-only comparison.

## Operating envelope

Retain one complete pass through the registered arms, all required diagnostics and the independent governing and boundary decks. Include at least one extra exact review edit and its paired evidence. Budget 24 host-hours for the initial study, including independent calculations and contingency, with a 90-minute upper bound on any individual mission subject to stricter server limits. Use one request at a time, at most five workers under the current contract, one math thread per process and at most 12,288 MiB. Size storage at twice the sum of measured compressed public evidence for the intended arm counts plus scratch space for the largest live request and a reserve for the host. The [historical estimate](PROTOCOL.md#capacity-and-stopping-rules) is provisional. Check capacity and wall time again at CANDIDATE. If insufficient, preserve the original denominator and withhold the affected claims. No competing benchmarks. One documented infrastructure repeat at most per affected attempt, under the original hashes and caps.

The [selection, reviewer and retirement rules](PROTOCOL.md) apply independently of numerical agreement. Preserve the exact implementation and policy digests at SPLIT. Record any later method change and its effect on the commitment before continuing.
