# M8 independent M7 receipt audit

The solver-free auditor reads the approved M7 CONTRACT example directly from Git commit f8bf5a88701dc2564e90684ebcd1bf7e626f5edd. The request, preview, 26 scheduler events and committed result are synthetic public fixtures. The auditor independently reconstructs the example plan fingerprint from the published fields and compares the plan and configuration identities throughout the exchange. The sample fingerprint recipe is checked only by the public-example entry point. The generic exchange check compares the declared identity across surfaces and requires a separately bound fingerprint preimage for real runs. The auditor does not import or execute the M7 test double. [Pinned M7 public contract](https://github.com/M0ooBot/Optimizer/tree/f8bf5a88701dc2564e90684ebcd1bf7e626f5edd/docs/studies/fw-integration/m7/contract)

~~~sh
python -B -m tools.fw_m8.contract
python -B -m pytest --noconftest -q tests/test_fw_m8_contract.py
~~~

The committed example accounts for eight logical cases, dispatches three and preserves the four named omissions. Its three native process starts are all reaped. Two attempts return operating points. There is one retry after cleanup and one alias tied to a pending source that subsequently returns. The audit verifies logical and native counters separately and matches every case's published support, reason and source IDs to its accounting event. It checks preview order, dependency and case bindings, monotonic event times, the configured worker and work caps, provisional CG replacement, terminal cleanup and the final evidence link. A before-dispatch deadline carries no committed receipt.

Mutation tests exercise a consistently substituted native method, a shared stale plan fingerprint, changed or absent work IDs, duplicate cleanup, an unknown or incompatible alias, a retry of returned work, a missing return, cases claiming failed or foreign evidence, missing gap rows, unsupported dispatch, an unreaped terminal, source retraction gaps, and altered counters, case bindings, fingerprints or result links. The tests skip if the pinned public objects are unavailable locally.

This is an independent check of the public stock-direct example's envelope and declared work and provenance. The envelope shows what the scheduler reports reaping. Actual process lifetime validation needs a separate supervisor observation. Exact alias compatibility in this example comes from matching operation and condition. Real direct runs need the full native input bindings, reference and command identity. Per-case physical correctness, actual installed power bindings and the saved plot and array surfaces require the DIRECT handoff and matched raw evidence.

The synthetic trace uses one stock AVL operating point per fresh process. A flow5 bracket may attempt several points in one process. A general exchange therefore needs independent method-specific operating-point counts supplied alongside process events. Process starts, process cleanup, retries and returned operating points remain separate totals.
