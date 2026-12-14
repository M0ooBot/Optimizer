# M2 direct aerodynamic references

M2 adds an opt-in B19 reference workload to the experimental successor. Finned AVL cruise and its matched NeuralFoil profile calculation use the mission's fixed cruise speed. A separate bare neutral VSM diagnostic uses the low speed from the same mission. See the [client and offline readers](client.md).

| Work | Evidence and remaining limits |
| --- | --- |
| Refresh the single-case control | The [M1 refresh](refresh.md) repeated the frozen B19 protocol on unchanged M1 `c39fdf29`. Capture-on warm medians were 1.090 s for geometry, 36.964 s for loads and 37.272 s through committed reply. |
| Direct AVL | The [native and timing experiments](avl.md) cover the attached-flow force, moment, trim and Trefftz reference, sparse direct states and separate fresh invocations. |
| Matched profile drag | The [profile replay](profile.md) covers matching and complete-area assembly, omitted deflected-strip handling and empirical MH45 clean-section error. An unsupported row leaves total drag and dependent power open. |
| Bare neutral VSM | The [diagnostic and control replays](vsm.md) preserve the 8 m/s B19 curve and its unresolved section limit and wing peak. Independent controls exercise local crossing, endpoint, missing flank and continuation rules. A separate [fixed-polar native control](wing-peak.md) qualified a wing peak between 17° and 19°. It leaves the B19 findings open. |
| Accumulated request | The [initial paired benchmark](accumulated.md) measures both VSM settings through committed reply on `9b95875c`. The [repeat block and independent audit](accumulated-repeat.md) cover hardened `e7e2b061` under the same request and measurement protocol. |
| Physical and routine scope | W7, W9, W10 and mission outcomes remain open. M2 preserves the uncut B19 installation and physics. A complete routine, control authority and adoption remain unmeasured. |

The [release manifest and offline check](manifest.md) bind the evidence bundle and replay commands. Measurement criteria and the next milestones are in the [implementation specification](../../../FW_SOLVER_IMPLEMENTATION.md).
