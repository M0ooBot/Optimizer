# Prospective loader-cache identity check

This study prepares a separate policy for a future build. The original 1,105,251-byte toolchain manifest remains the reference. The later static diagnostic found matching measured bytes and a change only to the generated glibc cache’s inode and two timestamps among the role records. Build01 remains held and its original discrepancy remains unknown. [A’s proposal](https://github.com/M0ooBot/Optimizer/commit/b6a0d3d78a28659f6ea2f2d39e1bb84e2993b47a) · [B’s source-only decision](https://github.com/M0ooBot/Optimizer/commit/a72d5ddc8970570466c4661e954dba692fc674fe) · [Static diagnostic](../UI-TOOLCHAIN-DIAGNOSTIC.md)

- The manifest policy checks independently pinned raw records against the immutable reference. On a verified different boot, the generated cache’s inode, `mtime_ns` and `ctime_ns` are the only role fields eligible for a separate approval. The cache’s canonical path, type, device, ownership, mode, link identity and count, 126,271-byte length and full content digest remain mandatory. Other roles, aliases, headers, packages and platform fields must match exactly. Boot and clock evidence have separate checks. [Manifest policy source](manifest_policy.py)
- `propose_first` returns inert proposal bytes for an unrecorded boot. An independently pinned registry anchors that boot’s first observation. `check` requires the exact first observation, original initial event and approved profile, plus a separately pinned approval when the cache triple differs from the reference. An existing first observation applies from the initial check. A changed object, profile or boot holds the attempt.
- The evidence verifier checks independently supplied metadata and cache bytes for the initial, pre-dispatch, post-wait and closure gates. It validates each path and retained-handle bracket, the boot, namespaces and covering mounts, decoded scoped cache rows, target identities, effective search evidence and approved UTC and monotonic bounds. The decoder accepts bounded little-endian glibc v1.1 data up to 4 MiB, with at most 16,384 table entries, 128 scoped names and 1,024 scoped rows. [Cache evidence source](cache_evidence.py)

## Offline synthetic checks

From this directory, use Python 3.10 or later and the standard library.

```sh
python -I -B -S -m unittest discover -s . -p "test_*.py" -v
```

The 30 checks cover unchanged and permitted cross-boot inputs, exact registry and approval joins, missing or repeated gates, stale clocks, extra manifest fields, changed bytes and mappings, conflicting aliases, and same-boot replacement or identity changes during a read. Three integration checks compose both real validators. They exercise an approved first observation through closure and reject independently valid evidence for another cache path or a relaxed schedule under the original approval. Fixtures use invented records and cache images.

## Prospective timing and approval

| Existing build ceiling | Proposed placement |
| --- | --- |
| Before reservation, on the same boot | Under a separate future decision, collect and seal the initial observation. Independently approve the binding and exact gate schedule before acquiring the holder. |
| Entry strictly before +15 s | Recheck the exact approved initial record and perform the live pre-dispatch gates alongside full static qualification and current capacity, clock and holder checks. Complete any manual review before reservation. |
| One compiler invocation, up to 15 s including termination | Preserve the original command, limits and attached waits. |
| Through +50 s | Price the post-wait and closure checks alongside independent physical absence, stream retention and static ELF inspection. |
| Through +60 s | Reserve the original holder return and independent same-boot release verification. |

The study checks sampled evidence. A future caller must establish genuine independent observations, preserve raw inputs and failures, and price the added reads, effective-lookup checks and handoffs inside the ceilings above. Before any operational decision, independently review exact commands, source and evidence digests, timing, disjoint protected custody, and the binding and approval records. A separate decision is required for fresh initial evidence. Any later use also requires a new operational decision and A’s live approval. The current work consists of source preparation and synthetic checks. [Existing build limits](../UI-BUILD-01.md)
