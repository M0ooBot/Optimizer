# M8 independent evaluation

**[Public candidate disposition](timed/disposition.md) · 17 December 2026.** The independent review covers all 18 saved results from M9. Reduced equivalence failed, direct remains experimental and M7 withheld FREEZE. The blind split remains sealed.

The [candidate compatibility report](candidate/README.md) covers the nominated stock package, direct and reduced arms, sign discrepancies, timing limits and remaining preflight checks.

Start with [STATUS](STATUS.md) for the current handoff. Only an explicit SPLIT entry releases the tuning hold. Blind scoring requires the separate M7 FREEZE. This directory contains public development checks and methodology. A passing replay gives no assurance of performance on unfamiliar wings.

## What the public checks establish

The [B06 washout trial](edit/README.md) tests the predeclared edit decision against two public stock screens. The [separate strip replay](edit/strips.md) confirms reduced outer lift share. Five supported pitch-trim cases changed from marginal to fail. Withdraw preference for the edit.

The [installed DIRECT checks](direct/README.md) extend the original controls below to two uninterrupted public missions. They include the stage 3 decision, measured times, failure cases, raw sample scope and candidate checks still required.

| Question | Evidence and limit |
| --- | --- |
| Are the right cases planned? | [Independent enumeration](roster.md) recovers 147 historical B19 core cases. The [pinned M7 importer replay](binding.md) exercises six declarations on each of B06 and B19. [Machine-readable results](public-binding.json) include invalid inputs and expected rejections. No solver ran. |
| Are the aircraft inputs physically consistent? | [Mass, CG and inertia](mass.md) and [independent AVL decks](deck.md) trace geometry, installation, sections and control commands. B06 still lacks a matched historical native deck. W9 remains open for both wings. |
| Can both comparison arms agree and still be wrong? | [Public fault replay](replay.md) catches the same wrong limiter in both arms. [Physical identities](physics.md) separate a reproduced metadata conflict from the force calculation. The [public record](public-replay.json) preserves the discrepancy. |
| Are the trace and saved results consistent? | [Event and receipt audit](contract.md) covers the synthetic M7 exchange. Real service telemetry, independent process observations and raw-to-reader checks remain separate obligations. |
| What earns a decision? | The [protocol](PROTOCOL.md), [numerical policy](decision-policy.md), [scoring rules](scoring.md) and [scorecard](scorecard.md) separate missing evidence from failure. Only independently decisive improvements and regressions can support the corresponding cross-family claim. |
| How is the split protected? | The [commitment format](commitment.md) binds the evaluator, source inventory, controls, edits and ancestry decisions. Its synthetic tests cannot establish independence of the selected population. |

## Replay without solving

Use Git history containing the [M0 sources](../m0/fixture-manifest.json) and [M7 contract](https://github.com/M0ooBot/Optimizer/tree/f8bf5a88701dc2564e90684ebcd1bf7e626f5edd/docs/studies/fw-integration/m7/contract). The [binding replay](binding.md#reproduction) also needs the M7 source at `b412ebe318724a8d01f04ca16dceda4444bf2abf` and its locked environment. Use a fresh local temporary directory. For a Windows linked checkout under WSL, point GIT_DIR at the common Git directory and GIT_WORK_TREE at this checkout in Linux path syntax. Check for skipped tests if public history is unavailable.

With Python, NumPy and pytest available, run the following in a shell that expands the wildcard.

~~~sh
python -B -m pytest --noconftest -p no:cacheprovider -q tests/test_fw_m8_*.py
python -B -m tools.fw_m8.replay
~~~

At `c5d7508066c6ae3c9ba98d5b76d7dab8ff512fac`, all 172 tests passed on both Windows Python 3.13.14 and WSL Python 3.12.14. The [public binding output](public-binding.json) came from a separate single-thread CPython 3.13.15 run using the pinned M7 lockfile. Its LF-byte SHA-256 is `6feecb0752de24d0fd7d6ca32939d9ae7943e409130e2d3d5958dd87ab5349ac`. The independent evaluation imports no production decision function to supply an expected answer. The importer replay invokes the pinned production input layer separately as the subject being tested.
