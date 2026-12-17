# Focused B06 public evidence replay

All five stock configurations retain the design-high conditional W3 failure and leave the warm-high W3 assessment unresolved. Overall LEVEL trim and electrical equilibrium remain unresolved for both roles. The two OFF prerequisites each have an attempted native solve and no comparable pitch state. The four published arm comparisons have zero pitch sign crossings and zero transitions to or from exact zero in the two comparable LEVEL roles. The two OFF pitch gaps remain explicit in every comparison. [M7 focused evidence](https://github.com/M0ooBot/Optimizer/tree/651d32fa8d91f7f4bc21b116b06a7e067e6eb864/docs/studies/fw-integration/m7/recovery/seed) · [Registered M8 decision policy](../../decision-policy.md)

| 8 m/s initial LEVEL role | Normal residual, N | Pitch residual, N·m | W3 margin, ° |
| --- | ---: | ---: | --- |
| Design-high | +0.0000200132723 | −0.00000735459615 | −13.10386 nominal, −15.10386 worst, −11.10386 best |
| Warm-high | −1.66401725 | +0.153859880 | Unavailable |

The calculation uses the sealed B06 direct preview for the four physical roles and OFF dependencies, the uncut thrust installation, mass, actual CG and pitch allowance. It reconstructs body force from the recorded delivery and installation axis, transfers the thrust moment from the application point to actual CG, adds the retained native pitch moment scalar and checks normal force from lift, projected thrust and weight. Design-high meets the 0.003 N and 0.0003 N·m closure limits. Its +19.77053° command exceeds the ±6.666667° W3 allowance across the entire ±2° band. The incomplete matched strip drag in the public summary leaves axial closure unresolved. Warm-high misses both closure limits. [Sealed direct preview manifest](https://github.com/M0ooBot/Optimizer/blob/13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53/docs/studies/fw-integration/m9/timing/b06/handoff/manifest.json) · [Earlier B06 support audit](../../timed/b06_physics.md)

V1 stores the 0.8 N request in the saved scalar. V2 retains that exact lookup setpoint in its own field and stores delivery exactly as 0.8000000000000005 N at design-high and 0.8000000000000006 N at warm-high. The vectors agree across arms and the maximum scalar difference is 5.551115123125783 × 10⁻¹⁶ N. All selected LEVEL records and their linked snapshots identify attempted power. The projected channel power plus the declared 2 W avionics load matches the projected attempted pack power. The powered and combined arms report bounded fallback for both LEVEL cases, with five direct evaluations and four native starts in each arm. The selected operating-point snapshots support the observed delivery and the inventory supports the starts. The projections carry only reported counts for the earlier lookups and the warm-high pre-dispatch stop. [B06 public avionics input](https://github.com/M0ooBot/Optimizer/blob/0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae/designs/fw1-b/flying-wing-1/intent.yaml)

## Provenance and limits

The replay pins the Git bytes of <code>results.json</code> at <code>8d4647c130873d734ff4d32e35f18b7f39788f3b8a5833a660d2c87ca1232b2b</code> and <code>verified.json</code> at <code>988e3262d9f4eade47dea6537c677380a3a76f477195a14533b3796418f2c212</code>. The former cites a separate native-run compact projection at <code>71369370a1f4f704de1e2b41ff27b5debd330039ec3c085c2f123eadc1fda832</code> and preserves the initial readback failure. The latter records the successful M7 readback. The two projections agree on the mission, five arm fingerprints, 20 roles across arms and 30 reaped attempts. The original direct fingerprint also matches the sealed preview. The reproduced wheel, model, stock AVL and corrected reader pins are documentary at this scope. [M7 build pins](https://github.com/M0ooBot/Optimizer/blob/651d32fa8d91f7f4bc21b116b06a7e067e6eb864/docs/studies/fw-integration/m7/recovery/build/README.md) · [M7 readback method](https://github.com/M0ooBot/Optimizer/blob/651d32fa8d91f7f4bc21b116b06a7e067e6eb864/docs/studies/fw-integration/m7/recovery/focused/VERIFY-SEED.md)

The 895 object byte checks belong to M7's readback. The replay joins its reported digests and values to the published summary and recomputes the arithmetic. It has no native deck, executable, lifecycle trace, raw strip coverage, voltage or duty fraction, power catalog lookup trace, or total body moment vector. It counts each published pitch residual once. It supplies no signed-roll, full-mission parity, client timing or switch qualification. W9 stays open.

~~~powershell
python -B docs/studies/fw-integration/m8/recovery/seed/check_seed.py
python -B -m unittest discover -s docs/studies/fw-integration/m8/recovery/seed
~~~

All 16 checks passed. The controls use only in-memory copies and include missing or swapped evidence, a synchronized lookup-setpoint change within the delivery tolerance, erased conditional W3 evidence and exact pitch sign and zero transitions.
