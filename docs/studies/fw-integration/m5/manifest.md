# M5 evidence inventory

Verify the complete repository evidence from a fresh checkout with Python 3.11 or newer. This command uses the standard library and starts no solvers.

```text
python -m tools.fw_m5_manifest
```

The inventory binds the original 12-sample campaign and the 16-sample follow-up to their reports, portable release manifests and every published chunk. Each report and release must name the same frozen comparison. The verifier checks ZIP member names against the release object index and hashes each archive as stored. The inventory also binds the native controls, CAD and CFD study notes, protocol files and the prior M4 manifest. Text files use LF-normalized hashes and sizes for cross-platform verification. Archive hashes and sizes use the original bytes.

Run `python -m tools.fw_m5_manifest --write --partial` to inventory an in-progress milestone and record missing files or samples. Verify that inventory with `python -m tools.fw_m5_manifest --partial`. Publication calls for a complete inventory generated with `python -m tools.fw_m5_manifest --write`. Use the commands in [publication.md](publication.md) to replay individual solver-free evidence records beyond the repository inventory check.
