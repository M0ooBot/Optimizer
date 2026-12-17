# B06 D1 held before reservation after clock disagreement

The authority export and package readback passed. A conditionally accepted the single B06 D1 submission at `c667e578`. The canonical A authority record had SHA-256 prefix `ae163a1b`. B concurred with one finite idle session and one separately gated B06 D1 submission at `7aee4a87`. A started one idle session and held admission before reservation when Windows and WSL reported incompatible UTC dates.

| Observation | Reported UTC | Raw evidence SHA-256 |
| --- | --- | --- |
| Original Windows idle launch call, 56 ms to readiness | `2026-12-17T23:38:37.0260411Z` | `7f749a6e7f9dcafca0f76eb6ac4436f545fc52aef4e5853fd4a14e86dc7bf56b` |
| Original guest idle anchor | `2026-12-17T23:38:49.257349+00:00` | `7f04c42aa6e92f8a6dcfdb8f337d2e2199cdecd3e8a6e986cfa8e960539392ce` |
| Subsequent Windows clock reading | `2026-04-07T13:38:37.9854054Z` | |
| Same-boot guest recheck | `2026-12-17T23:39:15.658181Z` | `59ee0ca3ce15ebbd97327c0f35102575db0020e82de43f0d99d1c5849e8420a4` |
| Verified early stop of the original guest idle process through its pidfd | `2026-12-17T23:39:19.763519Z` | `09a89715c6f902600ecd0dd74fcdf7b5f0363264fc9bd714200de3271a2d88cf` |
| Original Windows WSL client exit, code 15 | `2026-04-07T13:39:08.4589905Z` | `8dad82c45296b1efe7dc486d66b8d79e1c7e191d8f5e9de1148db445e7bead69` |

The Windows client wait was observed at `2026-04-07T13:39:08.4645987Z`. Independent elapsed measurement was 42,748 ms. The attached PowerShell returned code 0 separately. The final check verified holder and client absence and confirmed the original guest process was absent on the same boot.

The Windows and WSL timestamps remain in their original clock domains. The cause of the disagreement remains undetermined. The capacity check, watcher, native submission and reader stages were never reached. The registration remains unused.
