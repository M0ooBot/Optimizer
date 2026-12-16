# B06 geometry replay and installed-input rebind

The [public proposal](B06-PROPOSAL.md) was sealed at Optimizer commit
`eb60101e60a0ce74956dbdd58384872d18658292` before export. The historical
parent inputs came from Optimizer `0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae`.
Wing Builder `06946dcab3d137175d2a87506b2701c41cf45dd1` and Airfoil
Converter `d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105` produced light
exports from the original parameter file and then from that file with just
`wing.washout_deg` changed.

The replayed B06 section file is byte-identical to the historical one.
The nominal outer-panel root incidence stayed at 0° and the tip moved from
−2.5° to −3.5° on both mirrored panels. The nominal panel half-span stayed
452 mm. Wing Builder recomputed the fin joint as the outer panel changed.
The right joint moved 0.902 mm inward and 0.399 mm forward in the exported
CAD frame. Both fin section sets contain 37 rows and their cap extent is
602.000 mm to the reported precision. The parent and variant exports took
34.17 s and 35.33 s, respectively. These are geometry generation times.

| Frozen or derived input | B06 | b06m7 |
| --- | ---: | ---: |
| Candidate manifest SHA-256 | `a27f20f31ffdd8af9959c35631270acd795d107455a33374903351dfe0a6773d` | `21d8beed746cb1a0e9c0ffd08dba0422a607bb23b3bed1c50e696d578c846d45` |
| Sections SHA-256 | `45ef14e6c6e95ce69d73efe625db3be992137ffaf33f89b7a28e950312aad0db` | `5b3cefc0da11f00e489565889de73a5035abcbea307631e50f06a6bc5627d384` |
| Expected installed mass (kg) | 0.814641511 | 0.813560922 |
| Forward and aft battery stations (mm) | 105, 150 | 105, 150 |
| Forward / aft CG x (mm) | 238.245796 / 246.504030 | 238.005233 / 246.274436 |
| Forward and aft CG z (mm) | 3.509832 | 3.679502 |
| Forward CG pitch inertia (kg·m²) | 0.009361167 | 0.009321626 |
| Reference area (m²) | 0.220856427 | 0.220541318 |
| Reference span (m) | 1.204000001 | 1.204000000 |
| Installed CG grid stations | 17 | 17 |
| Logical aerodynamic and propulsion rows | 155 | 155 |

The [machine-readable rebind](rebind-b06.json) records the full CG vectors,
inertia matrices, installation stations, reference dimensions and solver-free
plan hashes. The workbook, catalog and intent hashes match across revisions.
Both use the declared 8 and 10 m/s launch tests, 12 m/s cruise, 16 m/s fast
test and 8 m/s VSM diagnostic. Both have an uncut installation, possible
motor overlap in the root-chord screen and a disc separate in that same axial
screen. Final CAD still needs to check the motor and swept disc and establish
the 15 mm post-cut disc clearance. The flow5 contour translation is unqualified
for either export.

The [rebind program](rebind-b06.py) authenticates the staged parent files
against the historical Git object, opens both real exports through the normal
Optimizer input reader, and regenerates the direct mission before any native
solver launch. It uses the package's distributed geometry and spar mass,
installed component catalog, battery track and inertia calculations. The counts
are planned rows and grid stations. Power, outer loading, roll authority,
stability and shape preference still require paired numerical evidence.

Run from the Optimizer worktree in WSL, with the output from
[the workflow command](../../../../../tools/fw_m7_workflow.py) already staged.
Use `--git git.exe` when the worktree's Git metadata uses Windows paths.

```sh
export PYTHONPATH=src:.
export TMPDIR="$HOME/fw-m7-coord/tmp/planning"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -B docs/studies/fw-integration/m7/workflow/rebind-b06.py \
  "$HOME/fw-m7-coord/public-stage/b06" --git git.exe
```
