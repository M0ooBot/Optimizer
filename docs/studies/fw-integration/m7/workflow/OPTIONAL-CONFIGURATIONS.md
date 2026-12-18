# Proposed opt-in stock configurations

Keep `stock-direct-v1` as the only enabled routine configuration until the experimental configurations have separate reviewed evidence. Preserve the legacy default and the existing unmodified stock AVL baseline. This is an implementation proposal without threshold, solver or scheduler tuning.

| Configuration | Numerical methods | Work bounds |
| --- | --- | --- |
| `stock-powered-v1` | Bounded local powered prediction with fresh direct verification for level, full and steady trim. Exhaustive signed roll. | Reserve three direct powered points per applicable case, one available-power lookup and at most three additional electrical lookups, eight local iterations per local system and 72 total per powered case. |
| `stock-roll-v1` | Direct powered trim and selective signed roll. Retain every declared command in the roster. | Reserve nine fresh points for every applicable signed setting until the required parents and common travel are known. Release the unused reservations after selection. |
| `stock-reduced-v1` | The powered and signed roll methods from the two separate configurations. | Apply both sets of bounds. Keep full direct variation and CG-grid coverage. |

## Bind one named policy through the request

Add immutable policies in `fw_successor_routine_bindings.py` and use the same policy to validate the request, derive the plan and dispatch cases. The policy carries its ID, method versions, switches, powered limits, signed selection rule and existing command band. Bind this into `_configuration` with the stock AVL digest, pinned diagnostic methods and resource policy. Leave the existing direct policy payload and scheduler behavior unchanged. Keep experimental policies disabled outside a reviewed operator enablement. A caller selects a name and cannot construct arbitrary switches or binaries.

`plan_routine` keeps the existing logical roster and shows each role, diagnostic and declared gap. Its policy-specific graph marks launch full-thrust work as dependent on the compatible power-off seed when powered prediction is enabled. Give the independent launch references opening slots when those seeds must run first. Preserve the current direct opening, aliases and admitted resource limits. Separate worst-case native bounds, settled selections, estimates and aliases in preview and dispatch records.

Pass the frozen policy through the routine worker protocol to `run_routine`, `run_ready_queue` and `WorkContext.case`. These layers already accept switches at the scheduler and case level. Use the existing `build_reduction` and `trim_powered`, with a bound same-condition seed or its allowed power-off ancestor. Preserve the existing force, moment, electrical and profile support requirements. An unsupported prediction or exhausted allowance produces its own result. Record local iterations, electrical lookups and actual fresh direct verification separately. Keep the scope and evidence of the VSM and eligible flow5 diagnostics identical across comparable arms.

## Preserve signed roll evidence and scoped rechecks

Select direct roll probes independently by speed, sign and pitch setting, using the known parents across all applicable mission roles. Check each limiting predicted parent and every prediction within the existing 0.25° command band of that signed minimum. Check unsupported predictions directly when possible. Keep estimates provisional until the common-travel prerequisites settle. Retain the parent state digest, exact command, observed sign, margin, estimate status and source IDs. Retract a provisional observation when a later parent changes its basis or displaces its selected command. Carry estimates through the public observation envelope without redefining the geometry, aerodynamic, launch, low-speed or CG milestones.

Use the existing `direct_roll` and `direct_powered` investigations for exact selected cases. A child keeps the parent method fingerprint and identifies each direct replacement and prerequisite. Reserve the exhaustive direct cap of 12 for a powered recheck and nine for a signed roll command even when the parent configured lower work. Use those caps in preview, incremental bounds and runtime accounting. Explicitly invalidate affected estimates or diagnostic selections when their parent digest or travel basis changes. Leave the immutable parent evidence available to both readers.

## Qualify each use before enabling it

Exercise solver-free package tests of the policy routing, preview and actual dispatch IDs, prerequisite expansion, exact reuse, scope admission, signed opposite limits on different parents, common-travel tightening, unsupported estimates and fresh attempt accounting. Add fault controls for an omitted signed limiter and an invalid paired measurement. Confirm requests with the direct policy continue to use the same solver work and scheduler configuration.

Run isolated public pairs only after the published split permits them, with the same stock binary, declared scope, mesh, resources and measurement definition. Check each optional method against direct cases for numerical differences, changed support and governors, and keep failures visible. Confirm integrated combinations against the independent evaluation and exact candidate protocol. Configuration names remain experimental until their own checks qualify the requested domain. No tuning, private evaluation or default switch is part of this proposal.
