# M9 public recovery sources

On 2026-12-17 at 04:20 UTC, WSL metadata checks confirmed the original nominal B19 and B06 client captures, official saved run folders, and local saved-result exchange bundles were available for all eight attempts per wing. The raw audit blobs, operator plans, capture indexes and all 16 attempt records matched the existing public handoff digests. The publication records named saved-result and scheduler hashes matching their handoff rows. All 16 official result and scheduler file pairs existed, and each local gzip had its recorded length. The local bundle manifests had the same attempt rows as the portable handoffs and the published saved-result hashes. These checks did not reread the saved results, gzip payloads or native files. The earlier full audit and exchange verification remain the basis for prior byte verification. Use the documented WSL access and exchange verifier for a fresh byte-level check when a read window is available. [Exchange procedure](../timing/SAVED_RESULT_EXCHANGE.md) · [Independent first-round verification](https://github.com/M0ooBot/Optimizer/blob/8689a2080f733a5a010cee7178b697b0c275d505/docs/studies/fw-integration/m8/timed/disposition.md)

## Exact SHA-256 anchors

Use raw Git blob bytes for the audits and portable handoffs. The saved definitions and snapshots belong to the historical candidate, source revision `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a` and wheel SHA-256 `07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5`. The two public handoffs contain the exact D and R requests and previews. The local exchanges hold the eight exact saved `result.json` bodies per wing. Keep the local payloads and original operator paths on the operator host. [B19 inputs](../timing/b19/handoff/manifest.json) · [B06 inputs](../timing/b06/handoff/manifest.json) · [Deployment](../TIMED.md)

| Record | B19 | B06 |
| --- | --- | --- |
| Sealed audit | `159ef1981e7ae5e9aa2c26c9789ca75b88a75fe20183199ea77b0701d38bd2ce` | `dea6e2890ef700e6163491c408e384260eaa50d0963111cf93181224f4dedfbd` |
| Portable handoff manifest | `173ea51db2d1c092e51a1ca10dc181ec14a3612b66a90a7eb1f768a3551b0a6d` | `b64bac99c6881bedc73997fd928dd35c4eb76a5b4d2eacf9920c5ea05672d0aa` |
| Local saved-body manifest | `5f792e47bfa8e7a593c3b30a99fe5097a18f30f664b6c75d018d9e4fc3deac31` | `1ee2f778f60015e0041ebb9d455b8f679d6231d8d8dd24d914eea2b254fa2115` |
| Original capture index | `3ffc0694311e6a2b67fd5d746bfa203599d1db0f300ceb8107c74e8c71d5badf` | `e4c2a8af62992870757ace437ff29df8f64e8b7cd54e8ea6e09ef0ca335e5973` |
| Reviewed operator plan | `380ae3b2435dcfd3019ce39c7f32b6c95426325f1dd1476e5a9095213e9a1ac5` | `1e0490d864c7f836464566bcffcfb1e0b42285be621ad868cf8cb138ce26596d` |
| Decompressed detail stream | `5d0a67f03918562e3637e76a364088ac85ded267b6bc373bc3f21e3b8ff5f774` | `30410a5ed6c80422dc7eef29c9342a3502061295157bb0b9a47166bcc2c466c1` |
| First warm D published file inventory | `c33f02eb3d62c37720e8e2fb1a97d4e3b4519949dbf863b5c74057d2f380f0eb` | `10f777a23de7b18ad3ddf3fae1daf2896b20008db91a58a60ec39f23607b8d04` |

The four saved-index gzip files per arm total the following bytes from the local bundle manifests. These are compressed `result.json` indexes only. Complete evidence also includes native objects, Flow5 where eligible, scheduler and input snapshots, and separately retained campaign captures.

| Wing | D saved-index gzip bytes | R saved-index gzip bytes |
| --- | ---: | ---: |
| B19 | 13,679,916 | 12,379,559 |
| B06 | 5,960,509 | 5,549,064 |

## Fixed B19 replay input

Use the nominal stock direct `b19-warm-1-d` attempt under the original campaign. The capture supplies the run ID in `publication.run_id`. Resolve it as `runs/<run_id>` under the approved owning design directory for the D arm from the sealed operator plan. The saved run contains `result.json`, `scheduler.json`, `inputs/`, `objects/` and `flow5/`. The first warm direct attempt is fixed even though three other direct attempts retained the same file count. The prior audit has a digest of its entire saved file inventory, including its 158 files under `flow5/`. [Sealed report](../timing/b19/report.json) · [Sealed file map](../timing/b19/details.jsonl.gz) · [Prior audit logic](../timing/evidence.py)

For a path-safe check, select `kind == "attempt"` and `id == "b19-warm-1-d"` in the decompressed detail stream. Its `original_files` object has 2,795 relative POSIX paths mapped to the raw SHA-256 of each file. The SHA-256 of its sorted, compact JSON matches the attempt's `saved.original_inventory_sha256` in the audit. This check passed on the sealed details without rereading the original folder. The historical audit also checked saved links to the input snapshots, Flow5 artifacts and content objects. The same inventory check passed for the first warm B06 D attempt, with 2,279 files and no saved files under `flow5/`. [Canonical digest implementation](../client/measure.py) · [B06 report](../timing/b06/report.json)

| B19 first warm D binding | SHA-256 |
| --- | --- |
| Original attempt record | `8984e9db21bbd405f4079fb7bd809e9bf85e17ce47ae6df317dbc7c44f6d1b92` |
| Saved result | `8b4cbc9ea4457b1246309798399874ccd530bca0809fe4d50996049368f9e9cc` |
| Saved scheduler | `818abd129b2f722f3c689927461515525282b43086a0f738d6131e0e176a935b` |
| Structured client response | `f1934452b5525e5cb527db5744edefdd7d0ae60fcd47eb13b7fd7095bc250df8` |

## Earlier Flow5 comparison

The earlier corrected-service full-saver and incomplete-sink arms were a separate study on deployment `8d70dcd1dae579ee0488bf99043e5a02e33ca01b`. The strict comparator rejected the pair. The original forensics traced the differences in eight Flow5 worker files and the VSM object to verified clock fields. The full arm response retains Flow5. The incomplete sink has neither a full runtime Flow5 object nor the exact reference-mapping inputs necessary to reconstruct it from the retained supplement. The differing whole-object digests remain unresolved. The sealed B19 candidate inventory authenticates its own saved file bytes and supplies no missing object for that earlier pair. Keep the prior rejection and leave the pair without a savings estimate. [Original rejection](../publication/README.md#two-completed-study-attempts--16-december-2026) · [Forensics](../publication/FORENSICS.md)
