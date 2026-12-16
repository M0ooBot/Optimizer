# B19 reduced preview, event and scheduler replay

The exact public B19 `stock-reduced-v1` screen completed with 151 accounted entries, including 130 direct, 16 excluded and five unresolved. All 48 signed roll settings received direct probes. The client saw 168 provisional estimate versions and no terminal estimate-only setting. Twelve directly probed settings still lack W5 authority because their launch parents are unresolved. This run provides no measured signed-roll workload reduction.

## Evidence and accounting

The replay verifies the ZIP and all 11 member digests at `e264bbbf376f31793f61b7fb995d38c1d47ecfdc`. It checks both recorded requests, response digests, canonical plan preimage, the preview and dispatch fingerprint, and the saved/returned run identity against the R nomination at `3f273682a0148bfa5d7cb1e445b33dde3f928593`. It verifies the nomination's wheel bytes separately and checks the model package, stock AVL and diagnostic identities exposed by the saved run. The preview tool made no native calls. The screen used eight logical CPUs, five workers and one math thread per worker with the nominated resources.

The verifier joins 996 ordered client screen events to retained scheduler evidence. It checks accounting against the planned and returned cases and tracks each native attempt from start to finish, including the case, work, method and process identity. At finalization, every process and operating point is accounted for. One exact reuse links a CG grid case to the returned forward cruise process. There were no retries.

| Measured reduced work | Count |
| --- | ---: |
| Logical dispatches / cases accounted | 134 / 151 |
| Native process starts / reaps | 182 / 182 |
| Native operating points attempted / completed | 190 / 190 |
| AVL starts outside / inside signed roll | 82 / 96 |
| Flow5 process starts / operating points | 4 / 12 |
| In-process VSM calls | 17 |
| Bounded powered-prediction cases / direct checks | 38 / 44 |

Each provisional estimate is matched to a previously accounted launch parent, the case's signed helix and pitch setting, the compact parent state's recomputed hash and the full parent hash witnessed by the retained scheduler. The full parent bytes are absent from the comparison subset. For each version, the verifier checks its active identity, recalculates the diagnostic travel cap from the eligible trims already accounted for, and recalculates the signed control interval and travel margin. The archived forecast command is an input to this replay. It verifies that 120 versions were retracted when their estimate or selection changed and 48 were retracted once returned direct probes existed. It confirms that no estimate survived accounting and that all twelve speed/sign/pitch groups contained four final near-tied candidates within the 0.25Â° band. These are observations about this capture and stock-reduced policy behavior. The complete native raw files are outside the portable subset.

## Delivery and scope

The actual client received geometry at 0.755 s, low-speed evidence at 10.240 s, aerodynamic evidence at 39.248 s, launch evidence at 39.338 s, provisional CG at 45.338 s, complete CG at 1,157.817 s and the full answer at 1,219.806 s. This recorded run missed both the 90 s complete-CG and the 300 s final targets. The earlier M7 direct capture uses a different package. This run alone gives no matched estimate of delivery improvement for the nominated pair.

M7's separate historical M5 workload replay projects choosing 12 direct signed settings and leaving 36 as estimates, with 106 projected AVL starts. That selection and workload are outside this measured execution. The historical projection supplies no elapsed time, CPU, memory, delivery improvement, or terminal support evidence for the nominated reduced arm. The current paired numerical evidence is pinned separately at `a5e664e3839afdc8df2bc5498d2124f872c9b258`. Aircraft acceptance, W5, physical stall, release, CAD and blind eligibility remain open.

## Reproduce

Run from the Optimizer worktree with Windows Python and pytest available. The verifier reads Git blobs in memory and does no native work.

```powershell
python -B docs/studies/fw-integration/m8/reduced/events.py
python -B -m pytest --noconftest -q docs/studies/fw-integration/m8/reduced/test_events.py
```
