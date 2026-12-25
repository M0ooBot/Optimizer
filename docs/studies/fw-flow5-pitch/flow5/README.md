# flow5 runs for the B19 pitch offset

flow5 v7.58, uniform-doublet triangles, inviscid, neutral elevons, 12 m/s. Cm is on the MAC about the archived CG, nose up positive. Raw runs are not in the repository, they stay in `runs/matrix` under the build folder.

**The rebuilt solver reproduces the archive, and its Cm is about the right point with the right sign. The 48 × 8 mesh is not converged in pitch, and refining the chord does not settle it.** At CL 0.306, thick-surface Cm goes from −0.0008 with 8 chordwise panels to +0.0077 with 48.

## Gate

Pass. v12-g48 (5 angles), v12-g48-direct, neutral-12 and v8-g48 (5 angles) match the archived polar in every printed column, including CL, induced drag and Cm. [Comparison](gate.json)

## Variants

48 × 8, incidence 0 to 8°. Slopes are least-squares lines; zero-lift values come from a quadratic in CL. [All polars](results.csv) · [All points](points.csv)

| Variant | Mode | CL per deg | dCm/dCL | Zero-lift incidence | Cm at zero lift |
|---|---|---:|---:|---:|---:|
| full | thick | 0.0888 | −0.0750 | 1.765° | +0.0223 |
| full | thin | 0.0852 | −0.0726 | 1.921° | +0.0233 |
| bare | thick | 0.0602 | +0.0398 | 0.994° | +0.0078 |
| bare | thin | 0.0576 | +0.0183 | 1.113° | +0.0123 |
| nocamber | thick | 0.0889 | −0.0750 | 2.583° | +0.0234 |
| nocamber | thin | 0.0852 | −0.0739 | 2.634° | +0.0189 |
| notwist | thick | 0.0886 | −0.0746 | −0.884° | −0.0044 |
| notwist | thin | 0.0851 | −0.0651 | −0.712° | +0.0042 |
| plain | thick | 0.0888 | −0.0738 | −0.067° | −0.0032 |
| plain | thin | 0.0852 | −0.0671 | 0.001° | +0.0000 |
| halfthick | thick | 0.0859 | −0.0651 | 1.845° | +0.0228 |
| halfthick | thin | 0.0852 | −0.0726 | 1.921° | +0.0233 |

Do not rely on the thin Cm values, for the reason under "Moment check".

## Mesh and wake

Cm at CL 0.3 for `full`. Meshes are half-span strips × chordwise panels per side.

| Mesh | Thick | Thin |
|---|---:|---:|
| 36 × 6 | −0.0028 | −0.0022 |
| 48 × 8 | −0.0003 | +0.0013 |
| 72 × 12 | +0.0013 | +0.0044 |
| 48 × 16 | +0.0023 | +0.0050 |
| 96 × 16 | +0.0022 | +0.0057 |
| 48 × 24 | +0.0039 | +0.0077 |
| 96 × 24 | +0.0038 | +0.0081 |
| 48 × 32 | +0.0053 | +0.0107 |
| 96 × 32 (thick), 144 × 24 (thin) | +0.0051 | +0.0083 |

The chordwise count matters and the spanwise count hardly does. In thick mode, Cm at zero lift levels off near +0.028 from 24 panels. The slope does not: dCm/dCL goes from −0.080 at 24 to −0.065 at 48, and the lift slope falls from 0.0922 to 0.0881 per degree. A wake of 10 or 100 MAC instead of 30, or 20 wake panels instead of 5, moves Cm at CL 0.3 by at most 0.00002.

## Moment check

- **Definition.** `WingXfl::panel3ComputeInviscidForces` sums (panel centroid − CG) × (−Cp × area × normal). `AeroForces::Cmi` takes the y component and divides by the custom area and chord. With x aft, y starboard and z up, that is nose up positive. The flat tip-closing panels are left out.
- **Integration.** Summing the exported panel pressures gives flow5's Cm within 0.00001 at all 20 points checked. [Record](moment.json)
- **CG.** Moving only the CG by +10 mm in x and +20 mm in z changes Cm by the transfer of the pressure force, within 0.0000004. CL does not change.
- **Two different forces.** CL comes from the far field and Cm from surface pressure. In thick mode the two lifts agree within 0.0043 in CL at 48 × 8 and 0.0012 at 48 × 24.
- **Thin mode does not close.** Its pressure lift misses the far-field lift by up to 0.070 in CL at 48 × 8 and 0.042 at 48 × 24, so its printed Cm and CL describe different loads.
- **Second route.** [circulation.py](circulation.py) takes the moment from the solved doublets, without pressures. Its lift matches the far field within 0.007. At CL 0.3 and 48 × 24 it gives +0.0019 thick and +0.0099 thin, against +0.0039 and +0.0077 from pressure. It leaves out forces from wake-induced velocity. [All polars](circulation.csv)

## Trailing edge and fins

Follow-up asked for by the audit, thick mode. The expectation was written in [trailing.py](trailing.py) before the runs: less than about +0.001 from a sharp edge. "Sharp" shears the gap out linearly along the chord. flow5 merges the upper and lower trailing-edge nodes, so the blunt contour is closed over the last panel.

| Cm at CL 0.306 | 8 | 16 | 20 | 24 | 28 | 32 | 48 |
|---|---:|---:|---:|---:|---:|---:|---:|
| full, blunt | −0.0008 | +0.0018 | +0.0028 | +0.0035 | +0.0041 | +0.0049 | +0.0077 |
| full, sharp | −0.0003 | +0.0027 | +0.0039 | +0.0043 | +0.0040 | −0.0004 | refused |
| notwist, blunt | −0.0282 | −0.0240 | −0.0222 | −0.0208 | −0.0195 | −0.0185 | −0.0158 |
| notwist, sharp | −0.0284 | −0.0250 | −0.0235 | −0.0218 | −0.0210 | −0.0221 | refused |

- Up to 24 panels the sharp edge adds 0.0005 to 0.0010 for `full`. For `notwist` it subtracts 0.0002 to 0.0012, a sign the expectation did not predict. Cm at zero lift rises in both, by 0.0000 to 0.0011.
- The sharp runs stop being usable at 28 to 32 panels. At 32, strip circulation jumps unevenly by up to 17% for `full`. At 48 flow5 refuses the mesh because the smallest panel is under 50 vortex core radii. Panels that almost touch at the edge are the likely reason; this was not proved. The convergence question from the two-dimensional study is therefore **not answered** in flow5.
- 16, 20 and 28 panels were added after the irregular result at 32.
- `plain` without fins has a Cm at zero lift of −0.00001 at 48 × 8 and 0.00000 at 48 × 24. With fins and tip blends it is −0.0032 and −0.0033, and in thin mode it is zero. So the offset needs both thickness and the fins or blends.

[Results](trailing.csv)

## Build

[build.sh](build.sh) follows FLOW5.md with the same tag, patch, worker source and compiler. Differences:

- Development packages were downloaded with `apt-get download` and unpacked into a private sysroot. The five named packages have the recorded versions; [the full list](sysroot-packages.txt) includes newer dependencies from resolute-updates.
- `qt.conf`, include paths and library paths point into that sysroot. The unused `flow5-app` was not built.
- Only `libXFoil` has the recorded hash. The other two libraries and the worker differ. [Hashes](binaries.sha256)
- `worker` is the archived 64-foil build. `worker-audit` also exports trailing vortices, panel pressures and doublets, and made all the runs outside the gate.
- The download step was first run by hand with the same commands. The script has not been run from an empty directory.

## Replay

From the worktree root, with `T` a persistent build folder outside `/tmp`, `A` an extracted `fw-flow-b/native.tar.gz` and `H=docs/studies/fw-flow5-pitch/flow5`:

```sh
export PYTHONPATH=src:.
bash $H/build.sh $T
.venv/bin/python -B $H/gate.py $T $A NEW_DIR
.venv/bin/python -B $H/solve.py $T $T/runs/matrix        # about 10 minutes from empty
.venv/bin/python -B $H/moment.py $T $T/runs/matrix
.venv/bin/python -B $H/circulation.py $T/runs/matrix
.venv/bin/python -B $H/trailing.py $T $T/runs/matrix
```
