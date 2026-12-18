# Public pitch-sign continuity

This ledger tracks the 17 B06 and 16 B19 historical D/R pitch crossings. It reads the four nominal pairs per wing from the immutable replay at 03e07f067ea4bbf5ce729cec59adb50289986c9c, verifies each replay's SHA-256, and requires the same physical roles in all four pairs. The historical row keeps the day, mass case, placement, phase, part of the mission, speed, power mode, exact pitch values and saved evidence digests. Pitch residual and its duplicate body-Y field count once. [Historical replay](../REPLAY.md)

Focused input is the path-free stdout JSON from a completed five-arm public sign audit produced by the reader at 3629f6b02afb5846f3f753af6d540ef725d36c4c and the runner at 5e0af916fde934487e6bd1e3f723a858cf7ef325. Use an operator-approved regular file containing that exact stdout, together with the admission group digest and the audit stdout digest recorded independently after exit 0. Supply an ordinary file path. Directories, devices, pipes and symbolic links at the final path are rejected. On Linux and WSL the reader opens the file without blocking or following a final symbolic link, then verifies the descriptor before reading. The audit summary format has no embedded signature or reader revision. The operator supplies those two trusted digest records and attests to the reader revision used. The ledger verifies the supplied bytes, wing, stage, identity, distinct arms and attempt ordinals, frozen role IDs, per-arm evidence dispositions and the reader's common five-arm conclusions. The pinned reader establishes each focused role's frozen physical condition before emitting it. This tool independently joins the replay condition to the resulting role ID and recalculates the compact comparisons. [Checkpoint readback](../focused/CHECKPOINT-READBACK.md)

From the Optimizer checkout, pass both reviewed reports when available. Omit either wing's option to retain its historical rows and mark its focused comparisons pending. Supplying an incomplete report fails with exit 2 and produces no ledger.

~~~sh
tool=docs/studies/fw-integration/m7/recovery/continuity/continuity_ledger.py
python3 -I -B "$tool" --git "$GIT" \
  --b06 "$B06_SIGN_REPORT" "$B06_GROUP_SHA256" "$B06_REPORT_SHA256" \
  --b19 "$B19_SIGN_REPORT" "$B19_GROUP_SHA256" "$B19_REPORT_SHA256"
python3 -B -m unittest discover \
  -s docs/studies/fw-integration/m7/recovery/continuity -p test_continuity_ledger.py
~~~

Compare one registered contrast at a time within an authenticated group. The common mask includes roles with selected native pitch in all five arms. A contrast can use additional roles only when both audited compact arm rows carry selected native pitch. Those rows appear under outside_common_mask. The denominator for each contrast maximum is the number of its comparable_roles, which includes qualifying rows outside the common mask. A role outside the common mask can therefore set or tie the maximum. Other roles retain an explicit unavailable basis for the affected arm. Rejected row reasons and relevant raw-only or native-failed attempt points remain in the per-role observations. Each paired delta is right minus left in N m, with the exact sign, both unrounded source values and all ties for the largest absolute change. A nonzero reversal and a transition into or out of exact zero are separate kinds. Both signed-zero encodings have sign zero. The historical cold direct-v1 to focused direct-v1 comparison records repeated observations by matched role.

The focused evidence covers the historical pitch sign scope. All rows carry pending statuses for full installed stock coverage and the separately corrected installed D/AD comparison. Power, support, broader pitch sign searches, other governors and qualification still require their own registered audits. [A scope and historical coverage decision](../STATUS.md)
