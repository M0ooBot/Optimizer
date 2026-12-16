# M9 constrained preview pilot

At 09:12 UTC on 16 December 2026, M9 captured an ordinary installed preview of public B19. The operator recorded WSL affinity CPU 19 and corrected service `8d70dcd1dae579ee0488bf99043e5a02e33ca01b`, wheel SHA-256 `e93ba564c65a25afef4b1ae459d1ecdf57ec39ae9a13a7e541031150d2512a50`. The archive binds the observed preview response and effective resource policy. The operator supplied the host affinity and installed wheel identity.

The request bytes matched the archived DIRECT B19 preview request, including its requested eight CPUs. The returned plan bound **one CPU slot, one worker, 10,508 MiB and one math thread per worker**. The 151-case roster, roles, aliases, gaps, coverage, work bounds and physical evidence declarations match the historical DIRECT preview. The historical preview bound eight CPU slots, five workers and 12,288 MiB. The two plan fingerprints are distinct.

The only events were `submitted` and `plan_ready`. Case dispatches, native process starts and operating-point attempts all remained zero. The client preview receipt was 0.859 s. That records the constrained preview path alone. This proof supplies zero eligible service timing pairs and no nominal trial binding. [Replay report](preflight-report.json) · [Historical DIRECT evidence](https://github.com/M0ooBot/Optimizer/tree/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct)

The [portable archive](preview-01.tar.gz) has SHA-256 `5243cb1f60d20a040acf7856c451be347bdbd45f3a4ab37bd65f13b7da99f8d0`. Its manifest binds the SHA-256 of all four original wire files and all four portable files. Request, event stream and preview response preserve their original bytes. The portable receipt omits the three operator location metadata fields and retains the original request and response digests, offsets and protocol fields. The replay verifies the exact portable receipt, checks the two event offsets against it and recomputes both plan fingerprints from the public evidence.

```powershell
python -B docs/studies/fw-integration/m9/pilot/preflight.py verify docs/studies/fw-integration/m9/pilot/preview-01.tar.gz --report docs/studies/fw-integration/m9/pilot/preflight-report.json
python -B -m unittest discover -s docs/studies/fw-integration/m9/pilot -p 'test_*.py' -v
```
