# Synthetic CFD release rehearsal

This offline exercise uses synthetic quantities and leaves the live CFD register intact. The 16 December 2026 [release snapshot](release.json) carries a pending FW-CFD-02 comparison, an open interpretation of the modeled yaw margin, and a provisional 10% fin-area experiment. The [separate W9 record](installation-w9.json) calls for checking the motor and propeller cutout in installed CAD. The release and W9 are bound by SHA-256 and preserved byte for byte. [Frozen protocol](../handoff-protocol.md)

| Checkpoint | Evidence and disposition |
|---|---|
| 16 Dec 2026 | The signed samples are pending. The modeled Cnβ remains 0.030/rad against the 0.040/rad minimum. The fin experiment remains provisional. |
| 7 Jan 2027 | The available pair has a different geometry hash. Both recommendations carry forward. |
| 9 Jan 2027 | The matching pair gives 0.050/rad. The +0.020/rad difference exceeds the 0.005/rad review band, and the modeled margin changes sign across the two methods. Reopen the fin experiment and withhold its direction pending a matched investigation. |
| 10 Jan 2027 | The same comparison hash is already assessed. Replay produces no additional finding. |
| 11–12 Jan 2027 | The failed and pending replacements leave the fin direction withheld. |

The qualified pair holds geometry, mass, CG, reference area and span, moment reference, axes, atmosphere, commands, trim basis and operating point fixed. Each signed sample binds to the same condition hash. The replay divides both dimensional yaw moments by the same 28.215742464 N·m reference and computes the central derivative over 4° in radians. A missing, unusable or unbound sample prevents comparison. The accepted comparison SHA-256 is `b9c1830440045a41f17ad2356dc0397858f3d5cfb512dd9bafb16accc6aa51e8`. The saved W6 verdict remains a modeled failure. Dynamic stability is unassessed. [Input evidence](evidence.json) · [Dated assessment](follow-up.json)

Run the byte-for-byte replay and seven targeted controls from the repository root.

~~~sh
python -m tools.fw_m6_cfd_handoff --verify
python -m pytest -q tests/test_fw_m6_cfd_handoff.py
~~~
