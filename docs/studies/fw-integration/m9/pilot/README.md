# M9 constrained preview pilot

At 09:12 UTC on 16 December 2026, M9 captured an ordinary installed preview of public B19. The operator recorded WSL affinity CPU 19 and corrected service `8d70dcd1dae579ee0488bf99043e5a02e33ca01b`, wheel SHA-256 `e93ba564c65a25afef4b1ae459d1ecdf57ec39ae9a13a7e541031150d2512a50`. The archive binds the observed preview response and effective resource policy. The operator supplied the host affinity and installed wheel identity.

The request bytes matched the archived DIRECT B19 preview request, including its requested eight CPUs. The returned plan bound **one CPU slot, one worker, 10,508 MiB and one math thread per worker**. The 151-case roster, roles, aliases, gaps, coverage, work bounds and physical evidence declarations match the historical DIRECT preview. The historical preview bound eight CPU slots, five workers and 12,288 MiB. The two plan fingerprints are distinct.

The only events were `submitted` and `plan_ready`. Case dispatches, native process starts and operating-point attempts all remained zero. The client preview receipt was 0.859 s. That records the constrained preview path alone. This proof supplies zero eligible service timing pairs and no nominal trial binding. [Replay report](preflight-report.json) · [Historical DIRECT evidence](https://github.com/M0ooBot/Optimizer/tree/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct)

The [portable archive](preview-01.tar.gz) has SHA-256 `5243cb1f60d20a040acf7856c451be347bdbd45f3a4ab37bd65f13b7da99f8d0`. Its manifest binds the SHA-256 of all four original wire files and all four portable files. Request, event stream and preview response preserve their original bytes. The portable receipt omits the three operator location metadata fields and retains the original request and response digests, offsets and protocol fields. The replay verifies the exact portable receipt, checks the two event offsets against it and recomputes both plan fingerprints from the public evidence.

```powershell
python -B docs/studies/fw-integration/m9/pilot/preflight.py verify docs/studies/fw-integration/m9/pilot/preview-01.tar.gz --report docs/studies/fw-integration/m9/pilot/preflight-report.json
python -B -m unittest discover -s docs/studies/fw-integration/m9/pilot -p 'test_*.py' -v
```

## Nominal pilot registration · 16 December 2026

The [single-request pilot](../transport/README.md#one-cold-b19-stock-pilot) tests whether the ordinary client, retained server, resource observer, installed stock deployment and full published record can be reconciled. Use a single cold server, public B19, one ordinary submission, static priority, no mission deadline and no optional numerical configuration. Keep all failures. There is no paired estimate or selection threshold in this pilot. Preserve the original uncut model and all warning and gap outcomes.

Use M7 DIRECT `27ca95cee0d2f8f5aef95abc481d0092e4b7850f` for the requests and the corrected deployment above for both preview and screen. These are the staged input checksums and the identifiers observed in the constrained preflight. Recheck the actual configuration and record its full nominal plan fingerprint separately before dispatch. Resource binding can change the fingerprint. Do not substitute either the historical fingerprint or the constrained one.

| Input | SHA-256 |
|---|---|
| Preview request | `42f50878df302a1c85a673c5ad754e37c8414db1f57668197623777e588b50e5` |
| Screen request | `20cfdb2b44587ea941bbc96a1d801450c409de4253bb1470eca4c8de6dabe8b0` |
| Dependency path file on this host | `385762de9d87fab7fc993b40a1b0ff4e1bab52cc3cf920439da95c81c3f1c76d` |
| Planner | `28c029df72ab67647227c039c122d82928b3bcc64fd5165d9991088352f089ac` |
| Mission | `934a6d512ed82e1be57368040d8f56331a1fc88231dddab4d3d5b193b4caef68` |
| Preflight configuration | `e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c` |
| Stock AVL | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |
| Flow5 worker | `81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75` |

Require CPUs 0–7, five workers, a single math thread per worker, 12,288 MiB including the 384 MiB coordinator reserve, and the qualified diagnostic libraries. Monitor the whole service from a separate CPU. Use dedicated disk scratch. Record free host memory and storage, pressure, peak observed RSS, gaps in sampling and overlapping activity. Do not infer unused reservations from RSS. Require owner handoff, an exclusive lock and matching inputs. Report the actual start and release in [STATUS](../STATUS.md).

Compare the fresh preview and saved result to [B19 DIRECT](../client/public-m7-direct-replay.json). Expect 147 mission entries, three diagnostics and one geometry entry. The reference accounted for 151, with 16 exclusions, five unresolved results and one alias. It started and reaped 275 AVL and four flow5 processes covering 287 external points, and made 17 VSM library calls. Check the 133 pool dispatches separately from the 134 logical dispatches. Reconcile any change, including the corrected success-reason encoding. Preserve exact events and client clocks through returned receipt, cleanup and run-index checks. Do not replace a failed sample or present one observation as a speedup.
