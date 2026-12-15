# M4 comparison publication and offline replay

The M4 publication retains the committed comparison samples and their telemetry, complete native AVL and VSM evidence, flow5 input and output, and the frozen replay source. Use one release for the 20-sample isolated-switch campaign, any separate accepted-combination campaign, and the flow5 timing control. Each comparison keeps its own schedule, receipt index, timing summary and per-pair correctness audits. The comparison tool writes the original measurements separately. Leave any interrupted directories with the original run. The publisher includes committed recovery conditioning requests in a separate collection.

## Publish as samples commit

Run the publication tool in the evidence checkout with the campaign Python environment and its dependencies. Run it on one comparison at a time. The source checkout argument must point to the exact checkout used for the frozen campaign. In particular, use the original line endings for the project declaration.

```sh
python -m tools.fw_m4_public publish /path/to/raw/single /path/to/release single \
  --checkout /path/to/frozen/checkout
python -m tools.fw_m4_public publish /path/to/raw/combined /path/to/release combined \
  --checkout /path/to/frozen/checkout
python -m tools.fw_m4_public publish /path/to/raw/flow-control /path/to/release flow-control \
  --checkout /path/to/frozen/checkout
```

Invoke the same command again after further samples commit. It skips requests until the client receipt exists, then verifies the original and public versions with the full frozen M4 replay before committing their publication. After the raw comparison finishes, invoke publication again to collect the final timing and audits. New chunks stay in private scratch until path checks, replay and campaign binding pass. An interrupted publisher may leave the sibling `<release-name>.publishing` marker and `.<release-name>-staging-*` scratch directory. After confirming the publisher has exited, remove the stale marker and scratch directory, then rerun the same command. The retry clears chunk files left ahead of the last committed manifest.

The archive reuses matching bytes from the checked-in M3 expanded-cold request. The release pins its reference manifest and result index by SHA-256 and verifies the SHA-256 of each M3 blob it reads. If the checked-in reference is kept elsewhere, supply the global option `--reference` with its directory. For a standalone release that stores all bytes locally, use the global option `--no-reference` when creating the release.

## Verify or replay

```sh
python -m tools.fw_m4_public verify /path/to/release --complete
python -m tools.fw_m4_public show /path/to/release single comparison-timing.json
python -m tools.fw_m4_public replay /path/to/release single cold-disabled
python -m tools.fw_m4_public materialize /path/to/release single cold-disabled /path/to/new/request
python -m tools.fw_m4_public verify-original /path/to/release single /path/to/raw/single
```

Verify incrementally by omitting `--complete`. Add `--all-replays` to reconstruct every published sample, run its frozen benchmark replay, and recalculate the published paired correctness audits. The optional global `--python` selects an interpreter with the campaign dependencies. Replay uses the frozen Python source and saved AVL, VSM and flow5 evidence in a compatible installed Python environment. Use the Python version, distribution versions, distribution RECORD hashes and project lock file retained with the campaign to identify the observed environment. Share the release directory and the pinned M3 reference together for offline use.

## Integrity and redaction

Treat the SHA-256 of `release.json` from the publishing revision as the trust anchor. It binds the committed sample schedule, campaign metadata, object locations, chunk hashes, original and public file digests, native blob indexes and semantic links. Keep each file in `chunks/` referenced by that manifest. The store deduplicates by the SHA-256 of the uncompressed public object. It packs compressed objects and, where needed, fragments into ZIP chunks smaller than 48 MiB. Materialization rebuilds ordinary M4 evidence ZIPs, so their wrapper bytes can differ from the original run. Each native member remains hash-addressed. The original request ZIP digests remain in the release for independent verification against the raw comparison.

Public metadata replaces local invocation paths, machine-specific runtime locations, the timing hostname and the WSL distribution name with labels. Portable evidence and source members preserve bytes where no path replacement is needed. The publisher normalizes source gzip wrappers for reuse across requests. Where a path changes, the release retains the original digest and maps it to the public digest. The publisher rebinds changed case, state, parent, native and flow5 references for replay and preserves the timing, resource and numerical values. Archived pair audits refer to the **original** mission, observation and dense evidence digests. Their public files redact display paths and retain those original identifiers, which the release maps to the published samples. The original and public replay receipts must agree before the publisher commits a sample.
