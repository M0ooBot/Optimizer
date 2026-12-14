# Shared B19 geometry fixtures

Each case derives from the same 143 exported bare-wing sections in the B19 light archive. The source revision defines aft/right/up coordinates, a 473.707815 mm main semispan, a 150 mm centre junction and a 239.46–453.17 mm elevon interval. All fixtures retain neutral controls, the original warm atmosphere, forward CG, 0.9191957732 kg mass and aerodynamic references. The coefficient area is 0.255768474 m², compared with 0.255419626 m² for the projected XY outline. The fin-cap reference is separate. These geometry fixtures do not represent new designs, measured parts, trim or installed cutouts. W9 remains open. [Geometry manifest](cases.json) · [Station differences](geometry-differences.csv) · [Study 1 G01–04 source audit](../../fw-study-1/geometry/)

| Change | Audited result |
|---|---|
| Sweep forward or aft | ±25.000 mm at the tip quarter chord and zero at the centre junction. Chord, projection area and local twist remain fixed. |
| Less or more washout | Tip twist changes from −5.886° to −3.886° or −7.886°. Matching the exact projected chord while rotating about quarter chord changes true tip chord by −0.632 or +0.896 mm. This couples a small chord and Reynolds effect to the twist comparison. |
| Less or more taper | Signed tip chord change is ±14.936 mm. The actual projected-span station integration gives k = 2.004245, with area preserved to floating-point precision. |
| MH45 | The measured C. Fox coordinates replace the outer section after the declared transition and change maximum thickness by up to −0.0241 chord fraction and absolute camber by up to +0.00205. |
| S8036 | UIUC nominal coordinates replace the outer section after the same transition and change maximum thickness by up to +0.0394 chord fraction and absolute camber by up to +0.00140. |

The foil variants interpolate each source upper and lower ordinate at the original local section's respective x/c coordinates. A blend rises linearly from 150 to 239.46 mm. The fixed chord frame and point count preserve spanwise registration and the exported hinge mask. Physical section mass changes and manufacturing tolerances are outside this diagnostic setup. See the [MH45 source archive](../../fw3-issue-28/sections/sources/mh45-as-built.dat) and the [S8036 source coordinate record](../../fw-study-1/taper/geometry.json).

G03 uses the stock WingBuilder projection in AeroSandbox for A/B and the unchanged rib-aligned VSM constructor for C. The manifest includes the actual node counts, leading and trailing edge agreement and VSM chord-projection and quarter-chord metrics on both meshes. Bare VSM still samples the strongly curved centre on finite strips. G04 records signed LE, TE, quarter-chord, twist, projected sweep, chord, section shape and TE gap changes at each matching station. The A/B and C common comparisons include their distinct lattice and local flow conventions. The native reproductions still use the untouched export. [Solver audit and shape hashes](cases.json)

## Reproduce

Use the verified Study 1 adapter environment and run from the repository root. Extract `docs/studies/fw3-issue-28/baseline/b19-frozen.tar.gz` outside the checkout and set `$bundle` to the revision directory below `inputs/designs/flying-wing-1/geometry/b19`. Use a writable external folder for `$fixtures`. The case manifest records the canonical geometry hashes shared between Windows and WSL.

```powershell
$env:PYTHONPATH = 'src;tools/aero29/adapters'
& $py -m tools.fw_study_1b.geometry.fixtures --bundle $bundle --fixtures $fixtures --output $geometryAudit
```
