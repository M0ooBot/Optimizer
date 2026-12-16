# Public candidate identity

The preserved M7 wheel matches source `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a`. It has SHA-256 `07b3c5265e29604fbbe16bacc003808d93f1b6120f8dc3fb291c9bff4f85bfb5`. The check verified all 799 wheel file entries against `RECORD` and all 794 packaged code and data files byte-for-byte against Git. It also compared the wheel tag, project identity, Python requirement, dependencies, extras, entry points and license with the pinned source. Recomputing the runtime model digest from package paths and file bytes yielded `1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce`. [M7 candidate handoff](https://github.com/M0ooBot/Optimizer/blob/3f273682a0148bfa5d7cb1e445b33dde3f928593/docs/studies/fw-integration/m7/candidate/README.md)

| Public revision | Arm | Physical mission roles | Preview cases | Recomputed plan SHA-256 |
| --- | --- | ---: | ---: | --- |
| B19 | D | 147 | 151 | `4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea` |
| B06 | D | 155 | 159 | `31b685aafd41e9a68ad3752a9b8b6a26cae7defdfc1a6179cc7cfd0009f83da4` |
| B06m7 | D | 155 | 159 | `37f887e9bf9731fee0c56980b3b59ce090ea767dca8041161c8cdb11a1fa7ec2` |
| B19 | R | 147 | 151 | `f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925` |

All three candidate D preview requests and responses exactly match the respective earlier public captures. The check recomputes the plan fingerprints, binds the visible cases and planned work to their preimages, and verifies the mission hashes against the earlier saved physical missions. It independently builds the roster from the original export, intent, workbook and catalog and checks the physical role, signed command, mass, CG and inertia for each case. All previews retain the bare-neutral 8 m/s VSM case. B19 includes the qualified Flow5 paths. B06 and B06m7 explicitly exclude both Flow5 paths and allocate them zero native starts. The preview traces each contain a submission and a ready plan with zero dispatches.

The B19 R receipt, saved result, scheduler and VSM object match the manifest. The R request and final response validate against the pinned experimental schema, as do its two preview events and 996 screen events. The three D preview captures validate against the pinned direct schema. The script evaluates the vocabulary used by those two schema documents with local references and SHA-256-pinned bytes. The R case conditions match D, with the four supported full-power launch cases additionally depending on their matching power-off observations. The saved R run accounts for 130 direct, 16 excluded and five unresolved cases. Its VSM remains unresolved with four of nine supported angles.

The saved R deployment links the preserved model digest to the nominated stock AVL, all four Flow5 worker and library digests, the VSM source and package versions, and the installed NeuralFoil profile policy and file digests. Recomputing both configuration fingerprints from the stock policy choices and captured deployment bindings gives `e62d6d94ef330a172f78012d244aecdca7413bc2ee2dbf6f29798711d1e3206c` for D and `683753ce83ac707cb756831db9aa2e2c6d5b2512bc5c37fd24bcd5f63dd3fec2` for R. The candidate uses static scheduling, eight CPU slots, five workers, one math thread per worker and 12,288 MiB. Saved R resources confirm the worker, CPU and thread values and a sampled peak below the limit. The R record enables only the paired bounded-powered and signed-roll policies. M7 nominated no distinct F deployment. [Portable R manifest](https://github.com/M0ooBot/Optimizer/blob/e264bbbf376f31793f61b7fb995d38c1d47ecfdc/docs/studies/fw-integration/m7/workflow/b19/reduced/manifest.json)

The checks verify the binary and runtime hashes recorded in the public evidence. The native executables, runtime dependencies and Plane UI are external to the wheel and were not read, loaded or exercised. The inner planner digest remains part of the authenticated, reproducible plan preimage. The offline role checks reconstruct its physical content without recreating that internal planner document. The historical direct runs used earlier packages. Fresh candidate D timing, same-package paired timing, installation and final qualification require their own evidence.

Run from the Optimizer root using Python 3.11 or newer, the checked-in M8 evaluator, PyYAML and the pinned Git objects.

```powershell
$env:PYTHONPATH = '.'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python -B docs/studies/fw-integration/m8/candidate/check.py
python -B -m pytest --noconftest -p no:cacheprovider -q docs/studies/fw-integration/m8/candidate/test_check.py
```

Fault controls cover altered wheel files and dependency metadata with rewritten `RECORD`, a missing package member, a changed preview rehashed after editing a signed command, wrong arm, revision or CPU allocation, and alternate reduced solver, profile, diagnostic or resource bindings.
