# Independent routine workload

Run the public test without loading Optimizer or its test fixtures.

```sh
python -B -m pytest --noconftest -q tests/test_fw_m8_roster.py
```

`enumerate_roster` reads the public M0 mission and protocol as input declarations. It derives application by atmosphere and mass, placement, phase, speed role, power mode, roll parent, pitch offset and signed helix. The retained case IDs let the test compare all 147 independently enumerated trim, grid and roll rows with the archived M3 cold result. The same test checks mode, context, speed, placement, applicable seed, roll parent and sign, and declared gaps. The first comparison flagged a 10 m/s forward roll row because its archived seed names `warm-expected.launch.established.off`. The M3 roll record inherited its powered parent's trim seed as metadata. The corrected check verifies the independently derived roll parent ID, the inherited metadata against that parent's archived seed, and the trim seed on the non-roll rows. No stored winner, production planner or production decision function supplies an expectation.

The additional rows describe the inputs and geometric prerequisites, W6 and W12 applicability, common travel, day-level stall gaps, conditional path-limit work, the neutral VSM angles and refinement allowance, and the two eligible or visibly unsupported flow5 slots. A blocked full-thrust case can leave the conditional path-limit follow-up unresolved while independent steady trim remains applicable. W4 is required for a common authority conclusion. Local roll can still provide an explicitly provisional aerodynamic diagnostic while W4 remains unresolved. A flow5 candidate still needs measured support and independent governor scoring before selection.

`inspect_public_export` checks the baseline light export's structure, declared hashes, wing and fin sections, two elevon hinges and XLSX container. The compact public geometry/workbook pair passes this structural preflight. Qualification of additional layouts, workbook-to-mass and inertia reconstruction, section-to-native geometry mapping and corresponding diagnostic support require separate checks. Keep B19's uncut geometry and mass inputs and W9 open.

`compare_evidence` compares a stage's logical case records using evaluator-defined binding fields. Normalize each surface independently from observed content and bound artifacts. Retain repeated IDs before comparison, including repeated role labels at the same speed. Report one row per required case in the stage's published scope, including reasoned gaps and aliases. A native event stream may contain several events per case. Keep those events available to check attempts and recovery independently. Final stages reject uncompleted case statuses and declared gaps with a reported native attempt. Identical physical fingerprints permit shared work between distinct requirements, for example the B19 forward cruise trim and grid station 0.

M7 preview, dispatch, raw, summary and plot adapters, supported-domain assertions and full stage comparisons await the versioned M7 CONTRACT and example. The M3 archive test covers its saved core records. The corruption tests for the five surfaces exercise the neutral comparator with disposable projections.
