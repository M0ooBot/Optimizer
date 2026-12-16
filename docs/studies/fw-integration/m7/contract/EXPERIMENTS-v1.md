# Explicit experimental routine configurations

A reviewed server may enable any of the named stock experiments by repeating
`--routine-experiment ID`. The default server keeps the optional names disabled.
Use the same flag with `tools/fw_m7_client.py` when it starts the server. Set
`engine` to `fw-successor-routine-v1` and `configuration` to the exact enabled
name in both preview and execution requests. Legacy remains the default engine.
An omitted routine configuration is invalid.

- `stock-powered-v1` uses bounded powered prediction with stock AVL checks.
- `stock-roll-v1` uses selective direct checks of signed roll estimates.
- `stock-reduced-v1` combines those two policies.
- `stock-direct-v1` continues to use the existing stock direct contract.

All four stock policies use the reviewed `avl-stock-3.52-v1` native method. A
recognized nonstock binary, including `avl-velsum64-v1`, is rejected for stock
requests before launch. Experimental policies preserve the bound geometry,
mission roles, complete direct CG grid and direct variation treatment.

Select the experimental contract from the explicit configuration ID in the
request. [The extension schema](experimental-v1.json) reuses definitions from
[the stock direct schema](schema-v1.json). Load both from the same directory
in an offline schema registry. Existing stock examples and event payloads
use the original schema unchanged.

All experiment progress records include their configuration ID. A signed
roll estimate uses the normal observation envelope with
`observation_kind: "signed-roll-estimate"`, a stable observation ID,
the bound source case ID and digest, and no timing milestone. The service
checks the estimate against the finite signed target in the plan and the
already-accounted source case digest from the worker. A later
retraction removes that observation from current evidence. An estimate-only
case references its live observation and retains the owning run ID. The
estimate counter advances once for each published estimate observation,
including a replacement. Accounting for an estimate-only case leaves that
counter unchanged. Clean partial publication retracts unfinished estimates.

Investigations retain the parent's exact configuration and use direct
recheck allowances. A direct recheck can require different dependencies from
the reduced screen. The investigation menu and incremental work ledger
report the direct scope and bounds. Previous estimates and replaced
diagnostics remain available in their original owning runs.
