# FW-3 C5 handoff replay

C5's original WingBuilder log records 1.37 s to create the selected source and 6.03 s for its light export. The export finished at 02:04:51 on December 13, 2026. The prediction and workbook were committed at 02:07:43. The evaluator started at about 02:07:55 and returned at 02:48:29. The result-record commit followed 56 s later and records the Plane UI import. [C5 prediction and result](../designs/flying-wing-1/DESIGN_RECORD.md#c5-first-stall-moved-inboard-2026-12-13-evaluated)

## Private replay

The replay used the saved C5 run `evaluation-a98640351aea43c1a0bcac408357a177`, a private WingBuilder checkout at `bebc34ec1169b7af3b6700c213f15c358e0ce8f0`, Airfoil Converter at `d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105` and Plane UI at `533cab5`. The WSL2 working directory, builder study, geometry output and Plane UI store were new and private.

| Operation | Time (s) | Verification |
| --- | ---: | --- |
| Copy and validate the frozen workbook | 0.007 | `Parts` and `Mass cases` sheets. Workbook bytes match the light bundle digest. |
| Start WingBuilder MCP | 0.56 | Ready to accept tool requests |
| Create the C5 source | 1.36 | Original source parameters |
| Export the selected light bundle | 6.59 | All 87 files byte-identical to C5's frozen input geometry |
| Copy the saved input design and evaluation | 0.011 | Exact input and result bytes for the import |
| Generate the Markdown verdict table | 0.11 | All W1–W12 verdicts and P1, including the open W10 designer approval |
| Import one evaluation into Plane UI | 0.41 | One C5 revision under the private study. The copied result and WingBuilder manifest hashes match the archive. |

The timings exclude setting up the private checkouts, choosing or editing a candidate, writing its prediction, changing the workbook, evaluating the plane and publishing design records. The replay exercises the ordinary light export and import paths using the selected candidate's existing workbook and result. C5's rebuild needs the archived WingBuilder tolerance change described in the design record.

| Verified file | SHA-256 |
| --- | --- |
| `workbook.xlsx` | `7a8c87344746e510b7277d8c1d72a26cbfad669908f2b28f5a9fee25807fe761` |
| `candidate.json` | `3da73fe9e219eb91904ba182c4b2e7e3a3357f053d1ac9239bccde8a053c8906` |
| `sections.json` | `197e60fcb42dbb95fd9af9a10cadfe2a3ab493ff625192b434b6d462170f0768` |
| `result.json` | `c7b7269e49413f21485110cf6894c2116a7a6c1e4604455dd75296de973bb332` |

## Repeat the handoff

1. Use the saved evaluation's `inputs/designs/flying-wing-1` and `inputs/catalog`. Put a new candidate's selected installation in its own workbook before finalizing the export. Preserve the header and unit rows and use exactly the same saved workbook bytes for WingBuilder and Optimizer. An edit after export requires a fresh light bundle.
2. Start the pinned WingBuilder `tools/phase0_mcp.py` with `--study-dir` and `--fw-export-dir` in the private directory. Give it `--converter-source`, `--fw-workbook` and `--fw-catalog-dir` for the pinned Converter and frozen inputs. For C5, call `fw_create_candidate` with revision `fw3l1-c5` and the `aircraft/fw1/fw3-loop-1/c5-inboard-stall.json` parameters from WingBuilder commit `514bdee`. Call `fw_export_candidate` with source `fw3l1-c5`, revision `fw3l1-c5-light` and mode `light`, then poll `fw_export_status` until done.
3. Put the saved `result.json` under `runs/<evaluation-id>/` in the private design directory. Keep its exact matching `geometry/<revision>/` beside `runs`. Generate Markdown with the command below. It writes only to stdout or the requested output file. Review the evidence before adding it to the design record.
4. Run the Plane UI importer from its environment with a fresh store and study ID. It checks the candidate and section hashes and copies the saved data into the store. Open **FW-1**, then select **Open plane → Aerodynamics → Optimizer**.

```sh
python tools/report_fw_verdicts.py "$design/runs/$run_id/result.json" --output "$private/verdicts.md"
python -m plane_ui.optimizer import-evaluations --source "$design" --data "$private/plane-ui" \
    --study fw3-c5-replay --run "$run_id"
```

The verdict command keeps W10's governing status alongside the warm- and cold-day screens. It also records a separate W7 stall location verdict and P1 eligibility, including blockers. It can use any complete flying-wing evaluation. [Markdown verdict command](../tools/report_fw_verdicts.py)
