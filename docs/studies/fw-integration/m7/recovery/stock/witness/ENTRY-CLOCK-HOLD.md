# B06 D1 held at the entry clock check

On December 18, the fresh idle session reached entry under the [prospective paired-clock rule](CLOCK-PREFLIGHT.md). A held the reservation from `00:12:18.943389Z` through verified release at `00:13:10.6339300Z`. Entry held before the capacity query and before Windows authority preparation. The watcher directory and native attempt root were empty, the holder lock was absent at readback and the exact B06 D1 registration remained unused.

Each of the three raw records contains five original paired observations and an actual clock-only WSL client exit code of 0. The entry record held on local elapsed-clock agreement. Its full guest-lag interval passed the ±1 ms bound.

| Check | Common guest lag (ns) | Assessment | Raw SHA-256 |
| --- | ---: | --- | --- |
| Startup | +289,352 to +906,606 | Agreement in sample | `98a0bb6eae7fb145d8a88859f65405836c7c0190cd202656fb75c6afbabdb392` |
| Entry | +183,651 to +711,328 | Held on Windows response-edge elapsed check | `26f8f43a50adb2124af079b861b5d1a2d6b46311c8527002d64be738d6707b36` |
| Close | +155,215 to +710,015 | Agreement in sample | `dbeb93a3a569427f81ba4eee25f26676a64270387ac8115c8aba1f9185b15756` |

From the first to the last entry response edge, Windows UTC advanced 139,173,100 ns. The Windows performance-counter brackets allowed an elapsed interval of 139,136,000–139,164,000 ns. The resulting UTC excess of **+9,100 to +37,100 ns** excluded zero. Each of the four adjacent response-edge intervals individually includes zero. A steady relative clock rate is compatible with all five response brackets. The record cannot distinguish that explanation from a small step hidden by measurement uncertainty.

The original probe reads Windows UTC through managed `DateTime.UtcNow`. The .NET Windows implementation can use the precise native UTC API or its fallback. The retained record does not identify which path ran. The observed UTC representation uses 100 ns units, which cannot alone explain the measured excess. Windows performance counters and UTC serve different timing purposes. Any prospective change to the preflight would need an independently measured and reviewed local elapsed-clock bound. The original saved timestamps and strict live UTC ordering and freshness checks remain the reference. [.NET Windows UTC implementation](https://github.com/dotnet/runtime/blob/main/src/libraries/System.Private.CoreLib/src/System/DateTime.Windows.cs) · [Microsoft timing API guidance](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps)

The original guest idle process was stopped through its verified pidfd and observed stopped at `00:13:11.269494Z`. The original Windows WSL client exited with code 15 at `00:13:11.2742226Z`. Its wait was observed at `00:13:11.2779921Z` after 110,058 ms elapsed. The attached PowerShell returned 0 separately. A verified the original generations were absent on the same guest boot after release.

## Closed idle records

These eight original evidence files were independently reopened and hashed before any archival action.

| Role | Bytes | Original SHA-256 |
| --- | ---: | --- |
| Guest idle anchor | 902 | `632bfb79303348306cb0971a5f7cd35a50fec1d119562db76c8fbf80d5ec0a6c` |
| Guest pre-reservation sample | 902 | `8dad1b99d8ffcf6f9229c5be15f5cc5b52dd0310e5db7f92d3773e9c2d3042df` |
| Guest hold check | 904 | `cf26fcf8aa2c1448a8e28f58c71a6a3bccec8b97c8bf26b65808211fa892675e` |
| Guest hold stop | 1,040 | `217c82bfe0f9fae8884e80d8fdbd45ccf81f5cf664231c7eb4af6624ab69bb1d` |
| Windows idle owner start | 619 | `cd0470f2d1287e53e784c0fd8f5c40ab3cb3a66c8cd6dfe0feae1acb9dcbb59f` |
| Windows idle admission sample | 339 | `43bdcfeef80fa684169bf5ae9fc70e696797802374cd7a4e8379a5989a6ca1f3` |
| Windows idle close sample | 339 | `19aea1b21b6cde1f6c5e5c221f4719ffd295d5f67c3c631023797ab10493d573` |
| Windows idle owner exit | 267 | `6f1b306aad273d7aa7e990212a9cde7d959a38e60b6bccc78d6f96bc511e8ed2` |
