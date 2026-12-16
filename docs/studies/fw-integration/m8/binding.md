# M8 public input-layer binding replay

The replay compares the normal M7 importer and stock-direct preview from `b412ebe318724a8d01f04ca16dceda4444bf2abf` with independent expectations from the original M0 B06 and B19 inputs. It reads B06 from `0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae` and verifies the published B19 archive SHA-256 before extracting the public inputs. Production code is obtained by Git archive into temporary storage. A separate Python process calls only the bound importer and preview entry point, with process launch and socket connections prohibited during subject execution. The replay started zero solver processes.

The independent side reads intent, workbook, catalog and original light export data, reconstructs component mass, CG and inertia, derives the common grid and enumerates cases using the M8 roster. It independently compares the mission provenance, case identities, roles, speeds, climb inputs and signed roll settings. It checks the exact direct prerequisites, diagnostic gap ledger and distinct process and operating-point allowances. Independent section geometry supplies reference area, mean chord and span. Workbook control directions and travel must match the exported controls and locked intent. It joins each mapped preview condition to the internal logical row and verifies the plan fingerprint. The ISA pressure tolerance is 0.01 Pa, the density tolerance is 1e−6 kg/m³, and the mass property comparisons use 1e−8 in each SI quantity. [Mass identities](mass.md) · [Case roster](roster.md)

## Observed public results

| Public declaration | B06 core cases / named gaps / aliases | B19 core cases / named gaps / aliases |
| --- | ---: | ---: |
| Two launch roles at 8 and 10 m/s | 155 / 16 / 0 | 147 / 16 / 1 |
| Two distinct launch roles at 8 m/s | 155 / 16 / 6 | 147 / 16 / 7 |
| First launch speed missing | 155 / 56 / 0 | 147 / 56 / 1 |
| No launch roles | 59 / 0 / 0 | 51 / 0 / 1 |

All four positive declarations agreed with the independent checks for both designs. The same-speed replay retained both logical roles and found exact reuse only where the independently bound work matched. The missing-speed replay preserved unaffected work. Duplicate role IDs and an export-conflicting declaration of 25 m/s cruise were rejected for both designs. Each positive declaration kept the bare-neutral VSM allowance visible. B06 flow5 was open for the unmatched contour, and B19 flow5 was open for the unavailable worker. When no launch was declared, the conditional climb diagnostic was absent by design.

B06 derives 17 grid stations, and B19 derives nine. M7 uses one expected-mass battery path and recomputes low and high mass properties at the same physical battery positions. The B19 M0 archive used separate battery positions for the low and high mass levels. The expected-mass grid stations agree. On both days all nine low and high stations change relative to their respective M0 positions. The largest battery shift is 1.018 mm at low mass and 3.779 mm at high mass. The B19 cold atmosphere has the label `design` in the newly bound intent-based mission. The common-grid differences follow the declared M7 calculation. [Historical B19 fixture](../m0/fixture-manifest.json)

| Geometry coordinates in mm, aft/right/up | B06 | B19 |
| --- | ---: | ---: |
| Motor station | (368.7, 0, 16) | (394.7, 0, 16) |
| Thrust point | (401.0, 0, 16) | (427.0, 0, 16) |
| Nominal 254 mm disc centre | (401.0, 0, 16) | (427.0, 0, 16) |
| Uncut root-chord projection | Motor may overlap. Disc centre plane lies beyond the root chord. | Motor and disc may overlap. |

Both previews keep the uncut model and W9 open. The designer must check the actual motor relief and swept-disc CAD with at least 15 mm disc clearance after cutting. The root-chord projection uses the nominal disc and does not establish installed clearance.

## Reproduction

Use the pinned M7 lockfile to prepare an isolated Python environment and use one math thread. On a linked Windows worktree called from WSL, pass the shared Git object directory in Linux path syntax. Choose a temporary directory on the Linux disk with room for the public source and archived inputs. The public experiment used CPython 3.13.15 and `/var/tmp`.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  python -B -m tools.fw_m8.binding --git-dir /path/to/common/.git --temporary-parent /var/tmp
python -B -m pytest --noconftest -q tests/test_fw_m8_binding.py
```

The 18 disposable tests cover missing or duplicate cases, consistently corrupted roll, CG and atmosphere, stale thrust and disc axes, premature cutout clearance, wrong reference dimensions, duplicated or foreign prerequisites, forged budgets and gaps, foreign aliases and work allowed on an open diagnostic. The replay consumes no private inputs and checks the pinned input layer only. Actual dispatch, process lifecycle, bound service reads and numerical or physical qualification await their separate evidence.
