# M3 evidence inventory

From a fresh checkout, run the standard-library checker from the repository root.

```sh
python -S tools/fw_m3_manifest.py
```

The [manifest](manifest.json) inventories every file under this directory except itself. It records each repository-relative path, byte length, and SHA-256. Markdown, JSON, JSONL, CSV, Python, text and console logs use LF for hashing and length. Archives and other binary data are checked byte-for-byte. The checker detects missing required groups, added files and changed bytes. It runs offline without extracting archives or starting solvers.

The protocol ID binds the frozen direct, mission, expanded, VSM and mesh protocol files. The fixture ID binds the M0 fixture inventory and B19 mission declaration. The source ID binds the named Git revisions. Captures retain their individual source archive, tracked patch, dependency and solver identities where recorded. This directory-wide hash check complements the run-level replays and the [M0 fixture verifier](../m0/fixtures.md).

After intentionally freezing new or revised evidence, regenerate and run the check again.

```sh
python -S tools/fw_m3_manifest.py --write --source mesh-tools-overlay=511b082be5b69101410d96c90f1f77bbca599a55
python -S tools/fw_m3_manifest.py
```

Use a repeatable `--source NAME=FULL_GIT_COMMIT` with `--write` when the named capture source differs from the default. Supported names are `study2`, `refresh`, `expanded` and `mesh-tools-overlay`. Confirm the revision in the capture provenance before overriding it.

The [expanded results](expanded/expanded-results.md) link each request's hashes and records. The [expanded protocol](expanded-protocol.md), [direct capture notes](direct.md), [mesh protocol](mesh-protocol.md), [VSM comparison](vsm.md), [history replay](history.md) and [M2 refresh](refresh.md) describe their respective scopes and evidence.
