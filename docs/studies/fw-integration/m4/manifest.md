# M4 evidence inventory

Run the standard-library checker from the repository root in a fresh checkout.

```sh
python -S -m tools.fw_m4_manifest
```

The [manifest](manifest.json) records the repository-relative path, byte length and SHA-256 of every file under this directory except itself. Paths use POSIX separators and sort by their full path. The checker hashes files in blocks and counts Markdown, JSON, JSONL, CSV, Python, checksum lists and console logs after converting CRLF pairs to LF. Binary files retain their original bytes, including the archives, images and flow5 upstream patch.

The inventory binds the M4 protocols, revisions reported by the campaign and component evidence, the M3 inventory and the M3 expanded-cold request. It checks the publication chunk set and digests, the declared cold and three warm rounds and their control order, the published receipt index, and the links between the results tables and the public campaign configuration, original samples and comparison digests. The final inventory requires the isolated-switch and flow5 control campaigns. A separate combination campaign, when included in the publication or the results tables, must have the same complete accounting.

The inventory check reads published comparison metadata and runs offline. To validate every object or run a frozen replay from saved evidence, follow the [publication and replay instructions](publication.md). Verify the rest of [the M3 inventory](../m3/manifest.md) independently.

After intentionally updating the evidence, run both commands again.

```sh
python -S -m tools.fw_m4_manifest --write
python -S -m tools.fw_m4_manifest
```

Add `--partial` to generate or check a draft during collection. The draft records missing files, samples, receipt index entries and comparison metadata, and requires the explicit flag during verification. Run the commands without that flag once collection and publication finish.
