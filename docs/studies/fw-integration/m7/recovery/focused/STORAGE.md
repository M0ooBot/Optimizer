# Signed-stage allocation calibration

Use the original public M7 stock-direct saved run for the same wing. The archive manifest binds each member's logical size and digest. The saved index links a case and each native attempt to the dense record, raw files and intermediate and final states. Verify the archive and reuse a previously verified restore on the intended Linux filesystem. The B06 archive also includes a child and geometry variant. Use the original B06 parent only. The later M9 timed inventory binds member paths to digests and separately reports run-level allocation on its measured volume. It supplies independent completeness evidence. The M9 inventory and portable saved-index bundle have no per-object Linux allocation suitable for this calibration. [B06 original parent archive](../../workflow/b06/README.md) · [B19 original direct archive](../../workflow/b19/README.md) · [Signed-stage requirements](SIGNED.md)

| Wing | Approved run | Manifest SHA-256 |
| --- | --- | --- |
| B06 | `fw_routine-d6b177fec7bf4d29ae81308391a91271` | `b8b399c575033b84f3e6b5588ddf0146a5a8b61570114fc14380e67350fac011` |
| B19 | `fw_routine-0f04552c56704bebb3a7d23a98ee0b60` | `f4b0f73341ead16216202f5462a14fe46698889817f77229e93375031ecbf53c` |

## Calibrate in a separate read window

1. Coordinate the calibration read and any needed verified archive restore before reserving the solver window. Confirm the restored and retained input roots are on the same Linux-native filesystem as the future signed output. Check the filesystem type locally with `findmnt`. The calibration binds the Linux device number and filesystem fragment size. Use the exact previously retained public `inputs` directory and `intake.json` from that wing's authenticated preflight. It checks the intake roster and hashes against the independently pinned B06 Git fixture or B19 frozen source manifest, then hashes the measured named files. An archive snapshot alone omits stage-only inputs and intake metadata. If either source is unavailable, obtain it in a separately authorized window and leave calibration pending.
2. Run the calibrator on one CPU and retain its JSON in the local study area. It reads the pinned manifest and result, checks the stock executable binding and the 12-chordwise AVL header for each distinct observed deck, and looks up file allocation by exact owning index. It authenticates the staged input roster from the fixed public Git source and verifies the listed sample bytes, saved index, manifest and distinct decks. The earlier archive verification binds the remaining bytes. Each file is charged `max(st_blocks × 512, filesystem-block-rounded size, one filesystem block)`. Directory allocation is charged for the staged source and snapshot.
3. Each attempt gets the sum of its unique referenced native files and any retained states. Price raw-only attempts in the same maximum and retain their sample counts by group. Both powered and roll groups require state-bearing samples. Charge a shared digest separately on each attempt. Take the largest from the 48 signed roles and same-wing powered and OFF launch, cruise and fast evidence, including records with larger native output. Separately take the maximum dense case allocation and add two complete allocated archived result and scheduler equivalents plus four filesystem blocks to each case. That overhead proxy charges whole archived control files per case for the focused event, journal, queue and mission/projection copies. It is deliberately conservative and does not infer actual focused spool usage. Take the larger measured size of the staged source and frozen snapshot for `input_bytes`.
4. Retain the calibration's SHA-256, authenticated input roster digest, and exact source bindings. Before staging and each later admission check, call `require_calibrated_filesystem(calibration, destination)` on the existing output parent or actual output directory as applicable. A mismatch requires calibration for the intended filesystem. The signed runner keeps its `--signed-calibration` and `--signed-calibration-sha256` flags. Use the signed admission helper's existing ×2 evidence factor, two input copies and separate 2 GiB host reserve. For a first storage screen before new staging, price five arms at 720 starts and 72 cases each. Then price each exact bound arm and repeat the free-space checks in SIGNED. Compare actual allocation growth and retain any overrun or early-stop evidence. The sampled file sizes and metadata proxy are an admission estimate, with no deterministic upper bound on native output or crash debris. [Calibrator](calibrate_signed_storage.py) · [Admission helper](signed_admission.py)

~~~bash
FOCUSED=docs/studies/fw-integration/m7/recovery/focused
M7=docs/studies/fw-integration/m7
umask 077
taskset -c "$AUDIT_CPU" nice -n 19 python3 -I -B "$FOCUSED/calibrate_signed_storage.py" "$WING" \
  --manifest "$M7/workflow/$WING/archive/manifest.json" --restored "$VERIFIED_RESTORE" \
  --staged-inputs "$RETAINED_PUBLIC_INPUTS" --destination-parent "$SIGNED_PARENT" \
  --git "$GIT" > "$CALIBRATION"
sha256sum "$CALIBRATION"
python3 -B -m unittest discover -s "$FOCUSED" -p test_calibrate_signed_storage.py
~~~

The tool emits `fw-m7-signed-storage-calibration-v1` only after both the evidence and allocation inputs pass. No public archive or real allocation input was read while building and testing this tool. Synthetic tests cover block accounting, mesh checks, archive reference reuse, raw-only accounting, state-bearing sample checks, incomplete raw artifact rejection, filesystem mismatches and modified stage-only input declarations. A real numeric calibration remains pending the separate read window.
