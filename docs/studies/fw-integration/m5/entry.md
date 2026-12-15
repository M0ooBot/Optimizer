# M5 entry decision · 15 December 2026

The M4 handoff is reproducible. Use it as the correctness reference. Measure M5 on fresh controls before drawing a timing conclusion. The M5 branch starts at e717be8c. The clean replay export at e090f11234a24b1b722727052a9c8683aee1b639 adds the three planning documents and the project instructions. The M4 timed code remains 608769b0.

| Offline check | Observed at entry |
| --- | --- |
| [M4 inventory](../m4/manifest.md) | All 222 files verified. |
| [Public release](../m4/publication.md) | Complete verification covered 20 single, eight combined and eight flow-control samples. |
| Combined cold powered + roll | Replayed 147 cases from 1,224 blobs. The saved request used 106 AVL processes for 106 points, 65 electrical solves, no retries and no lifting-line calls. Two flow5 checks used four native invocations for 12 operating points. The recorded 865.766 s is historical. |
| [Stability](../m4/stability/README.md) | Recomputed all 24 direct cruise rows and 24 six-panel comparisons. Direct W6 and W12 each fail 24 times, governed by warm high-mass aft power-off cruise. Only the 12-panel reference is eligible. |
| [CFD register](cfd/LEDGER.md) | Both span and dynamics reports reproduced byte for byte. Regenerating the [combined cold comparison](../m4/cfd/combined/recurring.json) changed only relative paths. |

The first local Python environment lacked psutil. The successful checks used the WSL project interpreter from the M3/M4 work, the VSM dependency directory on PYTHONPATH and a separate scratch directory on the Linux home filesystem. The small /tmp filesystem was nearly full. No installed packages or native executables changed.

## Reproduction

Use a clean LF export of the entry commit for the following commands, with the campaign Python environment and PYTHONPATH including src and the project root. Set CHECK to a fresh directory under the same path as the original combined report in a scratch copy, or allow for differences in relative links. For the [span and dynamics commands](../m4/cfd/README.md) use the linked checkout with the historical Git objects available and FW_CFD_GIT=git.exe when crossing from WSL to Windows. Compare the two outputs against the LF exports.

    python -S -m tools.fw_m4_manifest
    python -m tools.fw_m4_public verify docs/studies/fw-integration/m4/release --complete
    python -m tools.fw_m4_public replay docs/studies/fw-integration/m4/release combined cold-powered+roll
    python -m tools.fw_m4_stability_replay --check
    python -m tools.fw_m4_crosscheck docs/studies/fw-integration/m4/release "$CHECK" --public-campaign combined --checkpoint combined --round cold --date 2026-12-15

| LF archive member | SHA-256 |
| --- | --- |
| m4/manifest.json | 0f97f6e12d9fb4f19466680622114ae8179de8919708898d8d837f1d40558321 |
| m4/release/release.json | 515e38257eea5e058d6db7621b62bc7417273cdc34dcd12c2e882e0ba6379c49 |
| m4/stability/replay.json | 4b7c2b8f09d30b26159872dbad945473a9c2706fc8a59a0aa0a65afab6cf4202 |
| m4/cfd/span-results.json | 88cf6b2e1bb3a0badacbb802333d3a172715b8a5d02d2ac53473205ad5bdc5a9 |
| m4/cfd/dynamics-results.json | 17d6219bcce7a88e919574b49d02ad621a5ae1ae797a08b921a245e1363251ea |
