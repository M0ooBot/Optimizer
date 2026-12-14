# M2 release manifest

M2 started from [M1 c39fdf29](https://github.com/M0ooBot/Optimizer/commit/c39fdf29f8279d7d9eeeb65528e42c3b8e242c1c) and used the handoff specification at [fccb9b84](https://github.com/M0ooBot/Optimizer/commit/fccb9b84d32e45bee0e5318217a2b679cd5ce513). The release covers the opt-in B19 cruise and low-speed references, component controls and paired timings. W7, W9, W10 and full-routine performance and adoption remain open.

Run the check from the repository root on a fresh checkout.

```sh
python -S tools/fw_m2_manifest.py
```

The check reads the [versioned manifest](manifest.json) and verifies byte lengths and SHA-256 hashes. It uses the Python standard library and starts zero solvers. Compressed files are checked byte-for-byte. JSON and Markdown protocol files use LF-normalized lengths and hashes so Windows checkouts with CRLF work. The listed paths are relative to the repository root. The archived records carry detailed run bindings, fixture and dependency identities, logs and results.

| Study | Commands, evidence and verification |
| --- | --- |
| M1 refresh on `c39fdf29` | [Measurement setup and offline trace and strip replay](refresh.md) |
| Direct AVL and experimental build timings | [Native reference, paired timing and offline physical checks](avl.md) |
| Matched profile | [Calculation and historical evidence replay](profile.md) |
| Bare-neutral VSM | [Pinned source, native controls and offline event replay](vsm.md#cost-and-replay) |
| Fixed-polar wing peak | [Native control and offline bracket verification](wing-peak.md) |
| Initial integrated timing on `9b95875c` | [Paired benchmark and solver-free replay](accumulated.md#reproduce-and-replay) |
| Repeat integrated timing on `e7e2b061` | [Repeat and independent offline audit of both blocks](accumulated-repeat.md#offline-audit-and-reproduction) |
| Client | [Saved-run commands and Linux validation](client.md) |
