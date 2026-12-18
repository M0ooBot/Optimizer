# M6 · Reviewing a saved flying wing

[Release decision and timing distributions](RELEASE.md) · [Six diagnostic checks](acceptance.md) · [Scored engineering reviews](review/README.md) · [Tests and reproduction](verification.md)

**The successor remains experimental.** The existing development engine is the default. Reading a saved aircraft does not require starting Plane UI or a solver. An explicit investigation is a separate compute request. The installed-propeller cutout, physical low-speed limit and independent stability checks remain open.

## Open a run

Use [the eight saved-result tools](../../../FW_SAVED_READER.md) or the companion [Plane UI saved-results workspace](https://github.com/M0ooBot/Plane-UI/blob/codex/fw-solver-m6/ui/spec/saved-results.md). The report lives under **Aerodynamics → Optimizer → Study**. It uses the same case and evidence IDs as the agent. A [worked historical example](archive/README.md) distinguishes the original screen from a matched comparison. For a real single-point native capture, use the [portable B19 records](cost/README.md).

To inspect the 147-case B19 mission, start from the Optimizer checkout, with the project Python environment active. Set `PYTHONPATH` to include `src` and keep the output outside the release directory. This command restores a saved sample and its evidence partitions without solving.

~~~sh
python -m tools.fw_m4_public --no-reference materialize \
  docs/studies/fw-integration/m5/follow-up/release m5 cold-immediate-alias-promoted-cg \
  /path/to/study/flying-wing-1/runs/cold-immediate-alias-promoted-cg
~~~

Pass `/path/to/study/flying-wing-1` as the source design and `cold-immediate-alias-promoted-cg` as the run ID. For API access, pass the design as a Python path to `inspect_saved` or configure the MCP designs root to its parent and pass the design folder name. For Plane UI, use the documented `import-results` command in the companion checkout. Do not use a current aircraft to fill missing fields in an older run.

## What this sample tells the designer

- **Check stability before choosing a shape.** The direct archive and the promoted queue result both show model failures in all 24 cruise cases for W6 and W12. The warm, high-mass, aft battery, power-off case governs both. Cnβ is 0.022334/rad against 0.040/rad and Dutch-roll damping is 0.01812 against 0.080. Preserve the [independent equations and the proposed sideslip test](cfd/REPLAY.md). Steady CFD alone cannot establish dynamic damping.
- **Keep the missing evidence visible.** The 147 rows include 90 supported dispatched results, one reused result, 16 declared gaps, four unresolved dispatched results and 36 estimate-only settings. The nine CG stations are marginal. They do not establish a feasible interval. The diagnostic VSM sweep has four supported states out of nine. It cannot close W7. Both flow5 comparisons warn about pitch even though axial residuals are small. Their drag stays outside the reported sum.
- **Check the installation in CAD.** In the uncut model the centreline motor is at x = 394.7 mm. The thrust point and 254 mm disc centre are at x = 427.0 mm. All three are at y = 0 and z = 16 mm. The motor envelope and disc can intersect the uncut wing. Provide relief for both, then check actual installation and 15 mm swept-disc clearance in final CAD. W9 stays open. No relief was assumed in the aerodynamics or mass properties.

## Review and recovery

Follow [the engineering review procedure](../../../FW_ENGINEERING_REVIEW.md) to inspect data beyond the warnings, propose bounded edits and compare separate revisions. The [operator rubric](review/RUBRIC.md) is for scoring only. Keep it outside a blind review. The [four scored exercises](review/README.md) include a controlled Tern edit, an independent reconstruction and a separate evaluation. Its analytical model has no authority over B19.

The [six diagnostic checks](acceptance.md) show what the saved data can support. In particular the [independent B19 assessment](review/A-repeat.md) proposes checking load distribution and trimmed flight before changing the geometry. The [offline CFD exercise](cfd/rehearsal/README.md) shows how a later matched result could reopen one recommendation without revising an earlier saved verdict.

The [compatibility rehearsal](compatibility.md) covers the opt-in direct cruise question, immutable parent and rollback. The MCP successor selection has **one** supported finned cruise case. Broader routine experiments run through the study harness. The [protocol](PROTOCOL.md), [test record](verification.md), [capture measurements](cost/README.md) and [shared findings](cfd/LEDGER.md) preserve the limits of each result.
