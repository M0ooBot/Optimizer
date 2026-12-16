# Independent audit of public B19 DIRECT raw evidence

The adapter checks selected records from the [pinned public M7 saved run](https://github.com/M0ooBot/Optimizer/tree/7f29f4d3c37d1e3da1f9d715fd4da1354e52b7f1/docs/studies/fw-integration/m7/workflow/b19) without restoring a run directory. It verifies the archive manifest, the ZIP parts it reads, the selected chunks, the complete files and the saved object addresses. The original [DIRECT client trace](https://github.com/M0ooBot/Optimizer/tree/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct) and the saved scheduler independently identify each selected returned attempt by case, command and lattice digests, and process identity. Numeric state IDs are scoped to the owning case.

From the M8 checkout:

```sh
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  python -B docs/studies/fw-integration/m8/direct/raw.py --dynamics
PYTHONPATH=. python -B -m pytest --noconftest -p no:cacheprovider -q \
  docs/studies/fw-integration/m8/direct/test_raw.py
```

Use `--git git.exe` from WSL when it is needed to resolve the Windows-linked worktree. The audit fetches only selected members but those members span all five ZIP parts. The reader verifies and decompresses them in memory without leaving a disk restore. The optional W12 mode calculation uses NumPy. The remaining checks use Python’s standard library and the registered M8 helpers.

| Public evidence | Audit result |
| --- | --- |
| AVL lattice, case selection and raw forces | Checked 13 points, including the common W6/W12 nominee, the two Flow5 source trims, the two launch parents and the observed roll and cruise points required by the reader report. Each finned point reconstructs 382 section sidecars and retains 380 strips. Maximum normalized profile-point displacement is about 1.04 × 10⁻⁵ chords. The command and lattice digests identify a unique successful return in both scheduler and client records. |
| Signed roll | Audited both signs at 8 m/s at low pitch and at 10 m/s at nominal pitch, plus both 10 m/s low-pitch points in the reader report. Checks bind the independent launch role, parent lift and pitch, the declared ±0.07 helix and 2° band, the native command and rolling-moment residual. These are fixed-pitch roll points. The low-pitch pitching residual is retained. |
| W6 and W12 | The selected warm/high aft power-off case yields Cnβ 0.022334 rad⁻¹ against 0.04 and Dutch roll damping 0.018119387771288287 against 0.08. Both checks fail and agree with the published selected case. The maximum difference between independently reconstructed and retained W12 roots is 1.43 × 10⁻¹⁴ s⁻¹. The separate [compact decisions audit](decisions.md) checks the wider case roster and governor ranking. |
| Flow5 | Both public sources bind to their AVL observations. Five native bracket CSVs and one native matched CSV per phase reproduce integrated lift, induced drag and pressure pitch. Both pitch discrepancy flags remain visible. The published projected strips have ordered, positive widths and close to the integrated lift and induced drag. The audit checks conservation and source binding. Reconstructing the published projection from mesh and panel pressures is outside this replay. |
| VSM | Nine bare, neutral points at the declared low speed account for 17 in-process calls. The four supported angles are 0°, 2°, 4° and 6°. The remaining five preserve section support gaps. Forces and moments close against the archived strips. The supported-area fraction uses the geometric source-strip areas. The independently reported native mesh area uses a separate definition. |
| Reader evidence | All two cruise points, four signed roll points and the grid-to-forward-cruise alias in the [pinned reader observations](https://github.com/M0ooBot/Optimizer/blob/f93ae544515f2b4c9e1af65f5cf47b224598d6df/docs/studies/fw-integration/m7/workflow/b19/raw-reader.json) bind to the archived command, selected observation and dense strip source. The alias has the same physical inputs as its source and no separate native start. Flow5 projected-array provenance is attached to the physical source case. |

Fifteen focused tests exercise changed case, work and process bindings, wrong command and lattice digests, changed source rows, false successful completion, stale signed state, contradictory propulsion metadata and a reordered projected array with unchanged totals.

This audit covers selected B19 raw points and published reader observations. Complete raw coverage, a fresh corrected-reader or Plane UI replay, and comparison of plot values against their original arrays remain separate. The reconstructed numerical balance and reproduced warnings leave physical stall, control authority outside checked support and final CAD clearance open.
