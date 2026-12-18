# Independent K7 Plane UI readback

The compact public evidence at `db5dc6c2ce1654eba418f62faa284f4f3451c31a` binds the launcher and browser records to the original parent B06 and edited B06M7 stock-direct-v2 saves. Each save records 19 distinct operating-case selections and exports, plus a native loading export and a VSM export. The saved W2, W3, W4, signed W5, W6 and W12 case links appear in the selections with the same reader support and roll margins. Both reports retain 17 CG stations, 13 warnings and both disabled Flow5 phases. The VSM summary supports seven of nine states and leaves physical stall open.

The six published JSON downloads match their transaction byte counts, SHA-256 digests and saved owner. Both high-pitch OFF signs at 8 m/s have helix −0.07 or +0.07. The exported intervals run from +0.28510° to −0.28510° on B06 and from +0.84085° to −0.84085° on B06M7. Their margins are −0.57020° and −1.68170°. Both are supported analytical failures with zero native roll evaluations for these cases. The separate low-pitch cases govern signed W5 travel and use the non-bracketing equivalent command shortfall.

| Warm-expected pack-forward level cruise | B06 | B06M7 |
| --- | ---: | ---: |
| Downloaded native strips | 284 | 284 |
| Integrated wind-axis strip lift, including tips and fins | 7.965801 N | 7.953719 N |
| Main-wing lift inside the shared 0.46518921 m semispan | 7.158647 N | 7.220253 N |
| Main-wing lift in the outer 40% of that span | 3.087045 N | 3.075779 N |
| Outer share of main-wing lift | 43.1233% | 42.5993% |
| Electrical power | 18.085521 W | 18.415105 W |

The verifier integrates each downloaded strip by projected overlap with the common span. Each strip contributes its wind-axis lift per projected metre over that overlap. The integration matches the published comparison, including separate tip and fin loads. The downloaded array digests match the browser reports and each selected observation digest matches the signed-forces extract.

Both installation readbacks agree with the saved postchecks. In geometry axes, the motor station is (368.7, 0, 16.0) mm. The thrust point and nominal 254 mm disc are both at (401.0, 0, 16.0) mm. The root-chord axial screen shows possible motor overlap and disc separation at the root chord. The aerodynamic and mass models remain uncut. W9 stays open until CAD establishes actual motor and propeller relief and verifies 15 mm disc clearance after cutting.

The final record binds six distinct run and result-index pairs and reports clean waits and matched inventories covering 13,577 files, 3,136,544,666 bytes and 48 directories. For five of the six trees, file counts, bytes and directory counts agree with earlier public postchecks. The targeted child identity matches its separate signed-forces entry. I also checked the fixed child totals against the [earlier public capture summary](https://github.com/M0ooBot/Optimizer/blob/7e28de1d134776ea96213fa7c0c933019bfc6cb9/docs/studies/fw-integration/m7/recovery/b06-trial/preflight/b06-signed-forces.md). Its 2,225 files, eight directories and 514,459,295 bytes agree with the final check. The summary records separate capture and reader closure digests. The full file inventory remains unpublished. The two browser before-and-after digests match within each save. Their linkage to the original secure capture and final tree relies on the published preservation attestation and receipt bindings.

This offline check has bytes for the two high OFF exports and the native loading export per save. The remaining operating-point and VSM downloads are supported by their transaction records and saved summaries. The live UI, original saved trees and original guard records are outside the compact evidence. Screenshots are reviewed separately.

Run from the worktree root.

~~~powershell
python -B docs/studies/fw-integration/m8/recovery/trial/installed_browser.py
python -B docs/studies/fw-integration/m8/recovery/trial/test_installed_browser.py
~~~
