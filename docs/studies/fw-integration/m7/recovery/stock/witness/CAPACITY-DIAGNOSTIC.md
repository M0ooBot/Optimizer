# Isolated Windows capacity diagnostic

On December 18, 2026, A ran one foreground stock Windows PowerShell 5.1 capacity query under B decision `d613d597`. The separate 360-second reservation opened at `03:25:13.902914Z` and A released it at `03:26:10Z`. The diagnostic kept the registered executable and encoded command, with the original 25-second exit limit and up to two seconds to drain both streams. The earlier A06 helper’s exit code 1 remains unexplained. [A06 entry hold](ENTRY-06-HOLD.md)

| Original event | UTC |
| --- | --- |
| Stock helper started | 03:25:41.7448596 |
| Stock helper OS exit, code 0 | 03:25:43.7068696 |
| Original held-handle wait observed | 03:25:43.7345781 |
| Both stream EOFs observed | 03:25:43.7629368 |
| Original attached PS7 console OS exit, code 0 | 03:25:59.5345895 |
| Original console wait observed | 03:25:59.5469243 |
| Attached caller returned, code 0 observed | 03:25:59.8198612 |

The helper wait took 1,993 ms on the diagnostic stopwatch. A verified the three original Windows generations were absent at `03:26:00.1608800Z` and `03:26:06.2286405Z` before release. No watcher, stock submission or reader ran.

Independent readback matched the original console’s hashes and the terminal receipt’s stream hashes and lengths. Both streams reached EOF within the approved bounds with no overflow. Stdout matched the registered backing identity and exceeded its existing capacity floor. Stderr contained four PowerShell CLIXML progress records.

| Retained evidence | Bytes | SHA-256 |
| --- | ---: | --- |
| Claim | 939 | `a5814b801a4f0894fe8673e0bbbeedd705b74e0a03976a950d327eb1bc091b15` |
| Terminal receipt | 1,616 | `bdcf46a9227702dc2dc7a01524ef8c58cceeed42226dd82182c4380bb70d90ec` |
| Raw stdout | 262 | `3cb4d18ab9432196c5c463eea25a422be5ee7353ab69cd1ddc3561702d85379f` |
| Raw stderr | 1,087 | `d8d9823c391ee03395edd88f35dc4479ef6d2d0877ca720e3acc6d0142931bcf` |

Before the live query, four mocked dispositions passed. They covered zero exit with complete capture, exit 1 retained through rejection, interrupted capture after a known zero exit, and partial output with an unobserved exit. Four separate in-memory stream controls covered exact binary content, overflow with a retained prefix, partial capture before EOF, and an unavailable stream. The diagnostic supplies evidence for this query only.

## Prospective ordinary helper capture

Move bounded stream retention and the original process/wait receipt ahead of the ordinary exit-zero check. Retain failed or incomplete results under separate exclusive evidence names, recording EOF and truncation for each stream. Keep the existing executable, arguments, deadlines, progress-only stderr rule, backing identity and capacity floor. Publish the ordinary capacity receipt only after a timely observed zero exit, both complete streams within their limits, and all existing content checks.
