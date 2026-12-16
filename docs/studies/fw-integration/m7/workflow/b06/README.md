# B06 public designer workflow

**Keep the 2.5° parent as the comparison control.** Both designs have unresolved engineering issues. The [3.5° trial](shape-comparison.md) reduced outer loading but increased the governing pitch demand and left both signed roll checks failing. The [prior proposal](../B06-PROPOSAL.md) required all three improvements. It would be premature to prefer the edit or accept either design.

1. Follow [the service guide](../../../../../FW_ROUTINE_SERVICE.md) to stage B06 and authenticate its [re-export](../rebind-b06.md). Review the [parent](parent.md) and [client evidence](../../direct/B06.md).
2. Inspect [the investigation and rollback checks](faults.md), [saved-reader audit](raw-reader.json) and [pinned Plane UI screens](ui/README.md). The selected powered result belongs to the child. The unchanged off case comes from the parent.
3. Compare [the edited client trace](../../direct/b06m7-client.tar.gz) to the parent and review the [matched results](shape-comparison.json). The edited trace has SHA-256 `32660482718064b74a6629e8f24f686f3dfb45cbdd55a19719afa42a3a500af8`. It contains the new preview and all 768 events, with 229 starts and reaps. Complete CG arrived at 675.04 s and the response at 755.34 s. Both timing goals were missed.
4. Check the physical installation on the uncut export. The motor x station is 368.7 mm. The thrust point and nominal disc are at 401.0 mm. The axial screen flags possible motor overlap. It cannot settle swept-disc clearance. Keep W9 open for both cutouts and at least 15 mm final disc clearance in CAD. The analysis does not credit removed material.

## Restore all three saved runs

The [manifest](archive/manifest.json) has SHA-256 `b8b399c575033b84f3e6b5588ddf0146a5a8b61570114fc14380e67350fac011`. Seven ZIPs preserve 6,795 files with 4,490 unique chunks and the installed wheel. The three records reference service `8d70dcd1dae579ee0488bf99043e5a02e33ca01b`, package fingerprint `9d82a819adc1af30848341fd07c6064b1af289952fc1e4acfbf08598ff58062a`. Original absolute operator paths remain in the public evidence.

Start at the Optimizer repository root. Use a fresh absolute destination for `RESTORED` and an interpreter with the reader dependencies for `READER_PYTHON`. Allow room for the restored files and temporary output. The original files total 1,568,247,157 bytes before filesystem allocation.

```sh
A=docs/studies/fw-integration/m7/workflow/b06/archive
python3 -I -B "$A/archive-tool.py" verify "$A"
python3 -I -B "$A/archive-tool.py" restore "$A" "$RESTORED"
python3 -I -B "$A/archive-tool.py" replay "$A" "$RESTORED" --python "$READER_PYTHON"
DESIGN="$RESTORED/designs/flying-wing-1"
PARENT=fw_routine-d6b177fec7bf4d29ae81308391a91271
CHILD=fw_routine-c41178d87a274ccea07f7061393c1ff7
EDIT=fw_routine-97904e23974c4a659b8ec654941d6b83
PYTHONPATH=src:. "$READER_PYTHON" -B tools/fw_m7_evidence_audit.py "$DESIGN" "$PARENT" "$CHILD" audit.json
PYTHONPATH=src:. "$READER_PYTHON" -B tools/fw_m7_compare.py shape "$DESIGN/runs/$PARENT/result.json" "$DESIGN/runs/$EDIT/result.json" comparison.json
```

Use the original wheel and configuration when submitting a new child. The service rejects a changed executable package or scheduler against an old parent. Read-only inspection remains available across compatible reader versions.

The [local verification record](archive-verification.json) predates the Git handoff. Its publication flag refers to the offline packaging tool. Per-file hashes and the three original result hashes matched, and the isolated reader reopened geometry, strips and raw commands for each run. No solver ran during restore or replay.
