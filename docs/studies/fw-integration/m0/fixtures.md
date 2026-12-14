# M0 fixture verification

The [fixture manifest](fixture-manifest.json) pins three Git revisions and hashes their fixture inputs. It records the requirement and expected observation for each of the 12 fixtures. The feasible and infeasible labels apply to archived checks of compact CG samples. B06 has historical screen evidence and no full flight verdict. B19's nine stations are unresolved. The asymmetric control settings and near-limit signed margins are synthetic. Numerical or physical results for those new variants remain unestablished.

## Replay without solving

From the successor checkout, run this with Git and the pinned Study 2 Python 3.12 environment. The three listed Git commits must be available locally. The Study 2 archive binds its dependency lock, and the offline flow5 reconstruction imports its Python geometry tools. Its archived native files supply the operating points.

```sh
python -B -m tools.fw_successor_fixtures /tmp/fw-m0-fixtures
python -B -m unittest discover -s tests -p test_fw_successor_fixtures.py
```

Use a fresh output path. If running from WSL with a Windows-created linked worktree, set `GIT_DIR` to the WSL path of the owning checkout's Git directory, or use a Linux checkout. The verifier reads Git objects through isolated `git archive` snapshots. Text hashes marked `lf` normalize CRLF to LF. Binary archives keep byte-for-byte hashes. The pinned Study 2 verifier and B19 unpacker also run their original checks. No checkout, original evidence file or historical component approval is modified.

The run in WSL Ubuntu with Python 3.12.14 verified 119 Study 2 files, 889 parent hashes, both B06 trials and 190 installed B19 strips. Pinned unpack verified the B19 archive and all 98 listed files. The B06 archive used the frozen candidate geometry, intent, workbook and 23 catalog JSON files, omitting historical catalog source directories. The catalog JSON files matched the B19 frozen catalog. Both compact parity calculations reproduced their saved outputs. The launch audit checked static thrust, eight baseline states, the corrected level trim and 3,040 strip rows. The archived 8 m/s axial excess of +4.18746 N belongs to the +9° lookup sensitivity. The primary full-thrust case covers 189 of 190 strips and its axial excess remains unresolved. The flow5 reconstruction matched the saved JSON and CSV after line-ending normalization. The drag audit cross-checked provenance, method, row coverage and the six of ten MH45 cruise points within the 15% threshold. Verification made zero solver calls and zero lifting-line calls.

The verification report is written as `fixture-verification.json` under the output directory. `frozen-b19/inputs/designs/flying-wing-1/geometry/b19` contains the verified geometry. `study2/` contains the rectangle ZIP and compact geometry. `compact-control-records/` contains the retained numerical comparison records and historical catalog.

## Workload represented by the archives

| Archive | Retained work | Successor scope |
| --- | --- | --- |
| Study 2 progressive | Prior screen and fixed-speed evidence, including the historical lifting-line stall estimate and guard. First aerodynamic evidence took 39.25–41.60 s and the warm median was 209.01 s. | Fixed speeds come from the mission. The historical stall estimate has no dispatch role. The successor planner adds a bounded diagnostic sweep and reserves additional applicable routine work. The Study 2 ceiling of 24 calls belongs to its archived protocol. |
| Drag B | Direct replay of one installed 190-strip cruise condition and MH45 measurement comparisons. | Profile drag is scoped to each supported condition and its actual strips. Gaps propagate to the dependent outputs. |
| Launch B | Eight baseline conditions at 8 and 10 m/s took 30 direct AVL states. The full local roll reference comprised 48 signed settings and 136 calls. Additional corrected trim and low-speed evidence are retained. | Reserve four cases per applicable airborne launch speed. The nominal reduced roll starts with 12 signed probes across the two speeds and accounts for corrections separately. The 5–6 m/s window and transient release simulation are outside the routine roster. |
| Flow B | Three fixed points at 8, 10 and 12 m/s across two unequal meshes. The reconstructed pitch discrepancy remains visible. | Select at most one highest-demand powered cruise point and one smallest-margin steady climb point. Keep the comparison independent of the AVL balance. |

These archives supply reference evidence for individual components. The successor timing includes applicable diagnostics, cleanup and evidence publication. The uncut B19 reference keeps W9 open.
