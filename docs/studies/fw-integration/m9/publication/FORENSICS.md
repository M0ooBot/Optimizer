# Offline publication-control forensics

Use the same completed, sealed control captures and reviewed plan and audit digests as the [publication-only comparison](../study/README.md#review-the-receipts). The diagnostic replays the unchanged strict gate before explaining differences. It preserves a strict rejection and issues a publication delta only when the original gate accepts the pair.

```sh
study=docs/studies/fw-integration/m9/publication
TMPDIR="$DISK_TMP" taskset -c "$AUDIT_CPU" nice -n 19 "$SERVER_PYTHON" -I -B "$study/forensics.py" \
  --full "$FULL_CAPTURE" --full-binding "$FULL_PLAN_SHA" "$FULL_AUDIT_SHA" \
  --sink "$SINK_CAPTURE" --sink-binding "$SINK_PLAN_SHA" "$SINK_AUDIT_SHA" --git git.exe
```

Use `--self-check` in place of the sink capture and its binding to verify the completed full control without a comparison. The tool reads the sealed captures and writes JSON to stdout. Check `strict_pair_status` for the comparison disposition. A successful diagnostic can still describe a rejected pair.

The recorded hook interval must match the sealed controller audit and fit inside the observed client submission-to-control receipt window. The full saver interval must also bound the recorded staging duration and fit between the available pre-saver service marker and committed event. The sink retains a bounded recheck duration and no ordinary response. Exact internal stopwatch endpoints were never emitted, so this check validates the retained duration and its bounds.

The supplement checks original Flow5 worker bytes, VSM serialization and normalized VSM digest, public case source IDs, and the Flow5 producer's captured AVL ordinal, deck and command hashes. It classifies only fields with an exact source and a retained worker clock. A changed entire Flow5 digest stays unexplained when worker files reveal timing differences but the original normalized Flow5 object cannot be reconstructed from supplemental material. Differences in decision hashes, physical case fields, native work and raw files remain visible. The diagnostic does not establish solver correctness or service timing.

Run the solver-free tests from the checkout root.

```sh
python3 -I -B -m unittest discover -s docs/studies/fw-integration/m9/publication -p 'test_*.py' -v
```
