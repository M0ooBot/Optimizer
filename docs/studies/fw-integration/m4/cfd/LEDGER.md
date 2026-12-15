# Recurring development comparison record

Record a row for each physical case and checkpoint and link its paired numeric evidence. Reuse a completed comparison only with matching hashes for the state, method and inputs. The source revision and case identity are part of the comparison even if its state is reused.

| Date and checkpoint | Revision and selection | Matched evidence | Missing or unresolved | Disposition |
| --- | --- | --- | --- | --- |
| 2026-12-14 M4 entry | 48cb94af · B19 bare historical repeat; frozen M3 ff8a8a5f warm-high aft OFF and cold-low forward level (limiting and nearest W6/W12 margins), warm expected forward cruise and OFF launch references | [Entry review and replay](README.md). One current matched case with two CFD grids and two independent mode reconstructions. Three archived neutral cruise angles reviewed separately. | Two sideslip cases, two actual pitch trims, two launch speed conditions, signed controls, dynamics and independent CFD wall geometry overlay. | Optimizer development retains shared CFD differences and reports changes against M3 before accepting approximations; CFD workbench considers the [input-only proposals](PREPARATION.md). |

## Cold recurring reviews

All three reviews use B19 at source revision `608769b0` and compare each arm against its paired direct control. Each arm covers 147 optimizer rows and seven holdouts. The 125 missing finned CFD matches refer to the same roster across arms. Each review reuses the entry's one matched bare physical case on two grids. No new CFD solves ran.

| Review date and checkpoint | Comparison | Physical coverage |
| --- | --- | --- |
| 2026-12-14 [Single arms](single/recurring.md) | Variations, signed roll, discrete CG and powered prediction, each against direct | Finned sideslip, deflected cruise pitch, signed roll, symmetric pitch response and 8/10 m/s launch lack compatible CFD. |
| 2026-12-15 [Combined arms](combined/recurring.md) | Powered prediction plus selective roll against direct | The same finned cases remain uncovered. Signed settings supported by estimates retain their direct coverage gaps. |
| 2026-12-15 [Flow5 control](flow-control/recurring.md) | Direct with flow5 enabled versus disabled | Flow5 provides a separate induced-drag and pitch check. Finned OpenFOAM and independent dynamic coverage remain open. |

Both W6 and W12 retain 24 modeled failures in each arm. The W12 reconstruction checks the saved model equations. Physical rate derivatives, inertia and independent dynamics remain unresolved. CFD wall geometry also awaits an independent overlay, and W9 remains open.

Raw recurring counts include unmatched fields and changes in direct coverage, including estimate-only roll settings. Use the paired audits to identify missed decisions, changes in governing cases and timing. [Warm paired results and audited outcomes](../results/results.md)

New CFD cases require designer approval before launch. The next proposals retain the conditions and approximate costs. [Input-only proposals](PREPARATION.md)
