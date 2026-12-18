# A06 held during entry

On December 18, 2026, A opened the A06 reservation at `03:09:45.139101Z` after B’s scoped concurrence at `35d47eb4`. The Windows start-authority sealer returned exit code 2 with a usage error because A’s command omitted `--authority-export-join-sha256`. In a separate entry operation, the original Windows PowerShell capacity helper returned exit code 1. The retained capacity record contains the entry claim. The readback found no saved capacity streams or completed capacity receipt, so the helper failure remains unexplained. [Admission request](ADMISSION-06.md)

| Original capacity event | UTC |
| --- | --- |
| Helper start | 03:10:21.3156445 |
| Helper OS exit, code 1 | 03:10:24.1841661 |
| Attached capacity shell held exit, code 1 | 03:10:34.8366631 |
| Original shell wait observed | 03:10:34.8511668 |
| Foreground caller return observed, code 1 | 03:10:35.2178046 |

A stopped at entry. No watcher or native scope started. There was no dispatch, Windows start approval, approved Linux request or FIFO. The three earlier off-lock authority records were retained separately.

Five paired readings passed independent offline replay at each of startup, entry and close. The complete raw intervals were within the approved ±1 ms bound. No release checkpoint ran. [Paired affine preflight](CLOCK-AFFINE-PREFLIGHT.md)

| Checkpoint | Common guest-lag interval (ns) | Raw SHA-256 |
| --- | ---: | --- |
| Startup | −260,561 to +431,182 | `aa88eb6c80b31423a36995dabd76dbf978d8dc78b0a6cbca3dbe664d083cb646` |
| Entry | −291,290 to +260,610 | `813289fa3e1f9662912c87b1f17328f15632cbb02218d373a984c16ce7320abb` |
| Close | −326,744 to +266,256 | `95d01b95ccc3ab737bd2077ba64c315758833944e4af4df96210611c16ffc772` |

A observed holder release at `03:11:05.6770591Z`. The guest sleep received SIGTERM through its original pidfd and its exit was witnessed. The WSL client exited with code 15 at `03:11:06.3964695Z`. The original idle owner’s exit code 0 was observed at `03:11:11.1492202Z`, and the attached caller returned 0 separately. At `03:11:19.6836845Z`, A verified on the same guest boot that the original holder, guest sleep, shared lock and six known Windows process generations were absent.

A later read-only inventory verified the unchanged selected registration, preparation and preview, no consumption marker or holder lock, empty attempt and proof-output directories, and an empty Windows watch directory. That guest inventory ran on a later boot. It reopened the retained SIGTERM and exit witness and left the same-boot process observations with A’s original closure.

| Retained evidence | SHA-256 |
| --- | --- |
| Entry capacity claim | `b32ecc87082d4d9f0ed937cccd33a0749837f9aec3fe819e372280732cf09e3b` |
| Guest SIGTERM and exit witness | `ff544dca5252b45b6c546b33659c059de6476d5944a806b6822f51c5d98a5a2c` |
| Original idle client exit | `fd352111cc40dc9541b4c154f01f9904473d1442d0c35bea5596cf592e4e9412` |

Keep the original entry evidence and all previous dispositions intact. This hold provides no native, reader or comparison credit. [Previous pre-start hold](PRESTART-HOLD.md)
