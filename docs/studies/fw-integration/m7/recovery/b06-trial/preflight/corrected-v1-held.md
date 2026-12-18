# Corrected B06 v1 attempt held during native work

The installed replacement parent B06 stock-direct-v1 run was submitted at 14:47:29.935 UTC on 18 December 2026 under the [corrected preflight](approval-corrected.json). The corrected model was `bdb875c46cb0b6e30246952d03929a9303495b90430d7d837f586ef11120667a`. The guard confirmed inherited umask `0077`. The installed client matched the approved plan in the fresh same-server preview before submitting the ordinary request.

The guard stopped on an “unbound zombie” error. The ledger contains 12 earlier samples of the same process generation and its terminal retirement. The guard had discarded the ready process handle before evaluating the still-listed zombie. The last visible case accounting was 115 of 159 at 382.39 s. The client had received provisional CG at 32.96 s. At cancellation it had received 136 native starts and 131 finish events, with no complete CG, commit notification or ordinary success reply. The corrected trial runs directory remained empty. The 395.568052874 s interval measures delivery of a cancelled attempt receipt. It cannot serve as a completed reference timing.

The guard delivered cooperative SIGINT to its original client, which sent the MCP cancellation notification for request 2. The client observed the standard MCP `Request cancelled` result during teardown. The server log records normal request handling followed by its expected duplicate-response suppression on cancellation. It contains no distinct service error before the guard hold. The original server wait was 0, pidfd exit and client cleanup passed, and no escalation was recorded. The attached unit wait was 1 and external closure was clear, with zero scope swap and zero memory limit events. The five unmatched progress entries have no corresponding client finish receipts. Independent process closure does not recreate them.

| Retained original evidence | SHA-256 |
| --- | --- |
| Sealed immediately after the attached wait | `387a0c199b830bcfa1b62863cd3711bbdb1230cef1ed5ceb212bc4c7d9194f0d` |
| Client receipt | `75a03d11547df06b5e94e0732af0672478f3446c2b51fe25451a6469c512d6fe` |
| Cancelled delivery | `42e6ac8d2be45dd5db7f80fdf721edadd1e2d993e0f57551dc7785daae524b56` |
| Client progress | `1a1c08220db03855c5d9351de771f55fe95c9cdc1c97f898169b8a0fe70af297` |
| Guard terminal | `84dffe49481a9d8914033eb82ab0729146318acef1db0c333e9b79bf91560f36` |
| Guard observations | `f271125630eb2161bca1b2f6f2902e0dc0daae1d04bb7eb1ebfbf7500f253676` |
| Independent closure | `520cce6906a2ce301d52186950ac53ad413d8b9f92d253709a9bc30ddfeed031` |
| Measured attempt summary | `6590ca95724d2d024752ad9734aa839e4c80521cd89417f24a0c1a286aa1587b` |

The guard's unbound-generation hold remains authoritative for this attempt. The prior full v1 run held on client framing has its own record. A comparison still needs an accepted completed replacement reference. [Guard policy](../operator/README.md) · [Original frame-limited attempt](frame-rebind.md)
