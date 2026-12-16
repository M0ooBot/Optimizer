# Independent public DIRECT client trace audit

The B19 audit reads the pinned public DIRECT client archive from `27ca95cee0d2f8f5aef95abc481d0092e4b7850f` and the frozen B19 light export, intent, workbook and catalog. It verifies the archive and request/response byte digests, reconstructs the mission and declaration fingerprints, and compares the paired preview and response plan preimages. Both requests used the same input and compute settings. The first was a preview and the second requested the complete run without a cutoff. [M7 DIRECT archive](https://github.com/M0ooBot/Optimizer/tree/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct)

```powershell
python -B docs/studies/fw-integration/m8/direct/trace.py b19
python -B docs/studies/fw-integration/m8/direct/trace.py b06
python -B -m pytest --noconftest -q docs/studies/fw-integration/m8/direct/test_trace.py
```

| Checked item | Result |
| --- | --- |
| Input-derived inventory | 147 core roles and four geometry/diagnostic cases. Nine CG stations and 33 distinct mass-level placements. Published cases match the independent roles, atmosphere, supported mass properties, signed roll settings and declared omissions. |
| Case dispositions | 130 direct, 16 declared exclusions and five unresolved. No missing case or estimated result. The unresolved cases are four powered launch cases with profile drag gaps and the neutral VSM sweep. VSM supports four of nine attempted angles and reports 17 separate library calls. |
| Wire accounting | 854 events, 134 dispatches and 151 case-accounted receipts. 279 starts and reaps. 287 attempted and returned operating points, comprising 275 from AVL and 12 from four Flow5 processes. No retries. |
| Exact work alias | The warm expected forward cruise power-off result supplies warm expected CG grid station 0. Independent normalized physical bindings agree. The consumer retains its own role, cites the exact native producer and launches no second process. |
| Flow5 | Highest eligible powered cruise demand selects warm expected aft cruise. Lowest eligible steady-climb margin selects the warm expected initial launch at 8 m/s. Both selected states match their retained direct state identifiers and observation digests. Each diagnostic uses one five-point bracket process and one single-point final process. |
| Provisional and complete CG | Client receives provisional CG at 43.822 s. The provisional observation is retracted and replaced after all nine CG and 24 cruise source cases are accounted for. The client receives complete CG at 1,706.668 s and the final receipt at 1,843.869 s. Both miss the 90 s and 300 s targets respectively. |
| Uncut installation | Motor, thrust point and disc geometry agree with the bound workbook and export. W9 remains open with 15 mm clearance required after cutting. |

The installed event adapter maps operation names, the lowercase AVL method and the grid category into the frozen example checker's vocabulary. Native point identity binds the raw case work ID to the observed command and lattice digests. The only alias condition projected into the older checker has first been independently verified from both physical bindings and the original raw alias ID. Original bytes remain unchanged. The original receipt contains 130 null reasons for supported cases. The committed run and M7 reader correction preserve the distinction between this schema defect and the observed numerical evidence. [M7 DIRECT](https://github.com/M0ooBot/Optimizer/blob/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct/README.md)

Disposable faults cover absent preview cases, contradictory support and requirement coverage, substituted Flow5 winners or point counts, alias source and alias work ID changes, changed native command identity, counter changes, contradictory retry reporting, a returned point relabeled as a retry, and incomplete CG links or altered client time. The observed run contains no retries. The retry tests exercise rejection on this public trace and do not establish behavior of an actual retried DIRECT request.

The client archive supplies compact final results and native event digests. It does not contain the B19 raw saved arrays or plots, and these checks do not read the absolute staging paths in the captured receipt. A portable raw capture or a bound saved-reader run is required to qualify that surface. The separate B06 edit is outside these checks. The audit started zero processes and supplies no blind or release qualification.


## Corrected B06 stock-direct trace

The replay also reads the complete public B06 client capture at `520b0b207083d9a58d11a3d367a76e414faa0ad7` against the earlier frozen B06 light export, intent, workbook and catalog. This is the uninterrupted corrected installation and does not use the earlier cutoff as its evidence. Its normal preview and screen agree on the same plan preimage. [M7 corrected B06 archive](https://github.com/M0ooBot/Optimizer/tree/520b0b207083d9a58d11a3d367a76e414faa0ad7/docs/studies/fw-integration/m7/direct)

| Checked item | Result |
| --- | --- |
| Input-derived inventory | 155 core roles and four geometry/diagnostic cases. Seventeen CG stations and 57 bound mass-level placements. All expected atmospheric, geometry and signed cases remained addressable. |
| Case dispositions | 136 direct, 18 excluded and five unresolved. The corrected wire receipt and direct accounting events omit the optional reason code on success. Four launch states lack supported results and the VSM sweep remains unresolved at seven of nine angles. |
| Work accounting | 782 events, 141 dispatches and 159 accounted cases. All 236 AVL processes were reaped with one returned point each. There were 15 separate VSM calls and zero retries, aliases or Flow5 launches. Both Flow5 selections retain their considered state identities with translation explicitly excluded. |
| Analytic W5 failures | At 8 m/s, power off and the high pitch band, the independently matched parent pitch 18.2851Â° becomes 20.2851Â° against the Â±20Â° stops. The right and left control inequalities intersect to the empty interval [0.2851Â°, âˆ’0.2851Â°]. Both signed commands fail with a âˆ’0.5702Â° travel margin and no AVL source. No missing native evidence is excused on feasible settings. |
| Complete CG and receipt | The client received provisional CG at 33.668 s and complete CG at 688.690 s after retraction. The final receipt arrived at 754.957 s. Both delivery targets were missed. |

The added public tests reject a feasible roll whose native evidence is removed, a changed verdict or sign on an analytically infeasible roll, and reintroduction of a null success reason. The analytical distinction is checked before feeding the release-specific projection into the unchanged registered example gate.
