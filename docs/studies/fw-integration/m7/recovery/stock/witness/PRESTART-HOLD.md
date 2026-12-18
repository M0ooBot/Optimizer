# B06 D1 held before native launch

On December 18, 2026, A acquired the reservation at `00:35:48.489012Z`. The entry capacity query returned 0 and reported 921,553,678,336 B available on the registered Windows backing. The watcher was admitted at `00:37:02.993Z`. The independent early admission checker returned 0, observed at `00:38:12.3362751Z`, with 36.153 s remaining before the holder’s 180 s scope-start deadline. The checker PID was not recorded. A withheld scope start when the deadline passed at `00:38:48.489012Z` without authorization. Stage 5 never started. There was no Linux bootstrap, service approval, solver dispatch or reader. [Original disposition](https://github.com/M0ooBot/Optimizer/commit/93c63661) · [Prospective admission rules](NATIVE-ACCEPTANCE.md)

The startup, entry and close raw clock records each contain five paired reads. Independent offline recomputation covered all 45 Windows pair constraints at each checkpoint. The unpadded and allowed affine fits, both original Windows zero-rate checks, the guest elapsed check and the full raw ±1 ms cross-host bound passed each time. The close check was on the same guest boot. No release checkpoint ran. The hold was the missed authorization deadline. [Clock acceptance rules](CLOCK-AFFINE-PREFLIGHT.md)

| Paired checkpoint | Common guest-lag interval (ns) | Original raw SHA-256 |
| --- | ---: | --- |
| Startup | +100,717 to +710,840 | `12aabe7334bb1a059ef788c3e10ad3e173049f6dfb33066c7b5ccf5702a67fa3` |
| Entry | −150,893 to +500,530 | `c6eb0715904e1140336b983f1adce3912d2783dc9f75e8409ca81ea80056cf02` |
| Close | −224,494 to +346,138 | `03ff140d18f46a72d4d19a81d2ac08c8ef0aafc48199ea17bee52df1aab8fc50` |

The original watchdog timed out with no authentic Linux finish and zero attributed targets. The watcher and its parent exited with code 1 at `02:22:03.2523837Z` and `02:22:03.2886935Z`. The primary and passive consoles returned held status 1. The independent observer began at `01:55:45.613Z`, acquired all four original handles and verified their actual exits. The passive process exited at `02:23:03.0980056Z`. The independent observer reported two clear targeted samples by its terminal at `02:23:03.4191463Z`. Its return code 0 was observed at `02:23:03.4501047Z`. That return verifies the targeted teardown observation.

| Original evidence | SHA-256 |
| --- | --- |
| Windows start approval | `0e581e0eeec690866e156d43f664c0f062e8053c3ed8450435a0d4a9c2596a96` |
| Entry capacity | `9072d1a6ffbdd8ee35f01c3942644dca91332518e269165333f0137bc61a31c0` |
| Watcher admission | `f122bdec6a79e42672ad334511561d0b484605ee91430c80c717c049e74d6ae5` |
| Early Windows admission | `5b3248da808403ab99dfd9af229257686f1b6ec5e3e6e55ca941dbdcd46dc46b` |
| Watcher held closure and host wait | `39028e3b3d470e0f1a5e0073b0b964cc1a2dadead32c5424d95dd0f4c8888774` · `1a6f1adc41418a34987b1e1b500eae5e1aad40812aef05086f518768e4c3d109` |
| Owned parent terminal, hold and post-exit samples | `83912e4f7f47e14291598204e8e462ed4d80c979b6aeeb5e05d194fc4eedc6bd` · `727eb7b122dc6629d3105cd0dee77ebbdd24e98a5054f16bdf11c13d9d9ed39c` · `1beb7c75cec9daca5de5bf6a35c2a36ca65b845f404c2359e6612653360f6b66` |
| Passive original owner wait, held | `822677cc0d44623eb2548474638d0eb0c6bebd61954eb9be4fc8d2d57ea08f5b` |
| Independent held observer source and terminal JSON line | `a0d19b4095d09f385390bd9e66c4221ab6f46218d95cf656dfbc87adaed09ddf` · `8e19db4ffde6ba994fe6a9fba521ddedcac572523e34819986efc0bf3ed5b3e6` |
| Idle client exit | `f9bf48506aef932c32a15136a37f3876f5705f50dd1ad6c9b7ee377dcb6575dd` |
| Read-only Linux inventory JSON line | `205e392d3491a33de59aa59580c5d5127428a492ccf8c6ac7346f758a728dc80` |

A released the holder at `02:23:39.7083256Z` and verified the separate owned idle client’s exit 15 at `02:23:40.3967800Z`. The Linux inventory returned 2 at `02:23:51.2756326Z`. It verified the exact unused registration and absence of a consumption marker, launcher claim and attempt directory. Two same-owner descriptor checks were denied, one descriptor entry and one descriptor directory. A later identified the processes on the same boot as the older user-session systemd and its PAM helper. The denied reads remain a coverage gap. Both console JSON-line digests in the table exclude a line ending.

A’s separate guest metadata check on the next boot returned 0 at `02:30:20.7148766Z` using checker source SHA-256 `1516a40b90a7a6606d97460cd88f2c169b42d2f0edcd64520b4e844c69e5fe0b`. The old file metadata matched. No claim, attempt directory or consumption marker was present, and two targeted process samples were clear. The check did not reread file payloads, open or hash the FIFO, or establish descriptor-table coverage.

The separate held-only Windows inventory returned 0, observed at `02:32:37.9734912Z`. It recorded 6,045 watcher files, 22 outside files and three clock files, totaling 6,070 original files with no pending or partial suffixes. It checked six known process generations. The exact admission-checker, capacity-console and idle-console PID and creation FILETIME were unrecorded and remain outside that coverage. The retained idle-gate SHA-256 matched `55ed80c2e082d4dddc7cce724034c9ea50a4e997db333d3ab74755b8b530c754`. The full inventory SHA-256 is `943c3857820f45c526750fee8bd6579ceb12b52c1833480dcdf6b03ad624bcd3` and the summary SHA-256 is `9622154ea7339c8760862255a9be9883b117cbfb33bef242c8a9e411f89dfa2a`.

Preserve the held evidence in place. The attempt earns no native progress, timing, reader or comparison credit. There is no authorization to reuse its active roots or repeat the launch.
