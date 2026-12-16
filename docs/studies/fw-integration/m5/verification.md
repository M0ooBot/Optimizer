# M5 verification record

The complete timing releases have 28 committed samples with no conditioning runs. Each original compared successfully with its portable copy. All 28 public samples replayed with the captured source and the comparison audits regenerated from evidence. Both reports were independently checked against the private results, including the three original work-count failures. Replay success verifies the measurement record even when the measured change fails its gate.

| Campaign | Scheduled / published | Verified against originals | Offline replay | Standalone ZIP chunks |
| --- | ---: | ---: | ---: | ---: |
| [Original](original/release/release.json) | 12 / 12 | 12 | 12 | 32 |
| [Follow-up](follow-up/release/release.json) | 16 / 16 | 16 | 16 | 34 |

Use the [release commands](publication.md) from a checkout with the campaign dependencies. For both directories the campaign key is m5. The public archive is self-contained for stored results. The verification against originals additionally needs the recorded private directory. The [inventory](manifest.md) verifies the checked-in digests. The standalone release manifest SHA-256 values are 6483522329d867048aaca4f7668919ba68b5362904d67a4fce0d448b24436948 for the original and 064c6ee6eb9375bcaf3630bdb3212834f157c57a5f69cea899ec700c5ccaac73 for the follow-up.

## Regression checks

The following suites overlap. Counts apply to each run separately. The WSL environment used Python 3.12.14 and kernel 6.18.33.2-microsoft-standard-WSL2 on this device. Each timed source was staged as a clean detached Linux checkout with LF text. The two larger WSL regression runs used the verified B19 design and included the native tests, outside the timed campaigns.

| Source and environment | Scope | Outcome |
| --- | --- | --- |
| 8c3c5a06 Linux | M3 through M5 and successor suites | 361 passed, 2 Windows skips |
| 8205c989 Linux | Same selectors with the added follow-up tests | 394 passed, 2 Windows skips |
| 6d637026 Windows | M4 inventory, results, publication, successor native termination, M5 benchmark, inventory and report | 95 passed, 2 native B19 cases deselected |
| ac967620 Linux | All M5 tests, including the later publication and pivot-pair controls | 75 passed |

The Linux selectors were tests/test_fw_m[345]*.py and tests/test_fw_successor*.py for the large suites and tests/test_fw_m5*.py for the focused suite. Use the project Python environment, the VSM dependency directory and the source tree on PYTHONPATH, offscreen Qt, a dedicated TMPDIR with sufficient space, FW_SUCCESSOR_TEST_INPUTS pointing to the verified B19 inputs and PLANEOPT_M1_B19_DESIGN pointing to its designs/flying-wing-1 directory. The Windows checks excluded test_native_b19. Both Windows-only termination cases passed there.

See the [publication, service and native-worker tests](faults/README.md) for deliberate faults. Normal timing samples ran sequentially with concurrent jobs inside each request. Native solver experiments and the [full private-build numerical check](native/private-pivot-pair.md) have separate evidence. Results from these controls do not enter the timing distributions.
