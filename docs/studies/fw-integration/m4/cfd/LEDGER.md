# Recurring development comparison record

Record a row for each physical case and checkpoint and link its paired numeric evidence. Reuse a completed comparison only with matching hashes for the state, method and inputs. The source revision and case identity are part of the comparison even if its state is reused.

| Date and checkpoint | Revision and selection | Matched evidence | Missing or unresolved | Disposition |
| --- | --- | --- | --- | --- |
| 2026-12-14 M4 entry | 48cb94af · B19 bare historical repeat; frozen M3 ff8a8a5f warm-high aft OFF and cold-low forward level (limiting and nearest W6/W12 margins), warm expected forward cruise and OFF launch references | [Entry review and replay](README.md). One current matched case with two CFD grids and two independent mode reconstructions. Three archived neutral cruise angles reviewed separately. | Two sideslip cases, two actual pitch trims, two launch speed conditions, signed controls, dynamics and independent CFD wall geometry overlay. | Optimizer development retains shared CFD differences and reports changes against M3 before accepting approximations; CFD workbench considers the [input-only proposals](PREPARATION.md). |

For later checkpoints record which approximations ran, whether the physical state still matches, current/direct/previous numerical values, differences from each CFD result, grid sensitivity, agreement band and decision effect. Include missing matches as missing rather than counting them as agreement. Link a separate case exercising new geometry, deflection, scheduling or force extraction when the bare point cannot. Carry forward each open finding with owner and follow-up evidence.
