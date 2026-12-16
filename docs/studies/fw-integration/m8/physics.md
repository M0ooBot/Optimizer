# M8 public physical checks

The solver-free replay reads the frozen M4 bare B19 native bundle and all 24 cruise cases in the M3 expanded B19 receipt. The tool verifies the two archive SHA-256 pins and the content hash of every selected M3 native blob. It uses the M3 study's independent, standard-library balance audit and the M4 study's independent lateral equations. It imports no production scoring, roster, cache or solver code. A separate M0 declaration pins the expected cruise mass, CG, atmosphere, speed and installed motor geometry. The M4 bare archive supplies the B19 aerodynamic reference dimensions for the finned cruise cross-check. [M3 balance audit](../m3/balance.md) · [M4 archive and lateral equations](../m4/cfd/README.md)

## Replay

~~~sh
python -m tools.fw_m8.physics --bare-only
python -m tools.fw_m8.physics --dynamics
python -m pytest --noconftest -q tests/test_fw_m8_physics.py
~~~

The first command exits 0. The full command exits 1 with documented propulsion metadata disagreements after completing the aerodynamic and numerical checks. Use a Python environment with NumPy for the optional W12 reconstruction. No native or CFD process runs.

## Observations

| Check | Public evidence |
| --- | --- |
| Native strip mapping | 308 bare and 380 strips per finned cruise case. Native FSB coefficients and STRP areas give strip forces. CPOML leading-edge vertices supply physical cross-stream widths and verify STRP geometry. Each saved strip is compared by ID, surface, geometry and signed body and wind force. |
| Bare lift and pitch | 1.877595243774 N of reconstructed lift and −0.4333134141 N·m of strip pitching moment about the native origin. The first test expected 1.877595244365 N from the existing M4 reparse at an overly strict 1e−12 N. The observed difference of 5.91e−10 N lies inside the new 1e−8 N comparison bound. The reconstructed value matches the sum of archived per-strip wind forces within floating-point roundoff. |
| Normal, pitch and axial balances | All 24 cruise cases reproduce the saved normal and pitch residuals. The 12 level cases also reproduce their axial residuals within the declared 0.01 N equilibrium limit. The thrust moment is formed about each actual CG and included once. |
| Propulsion context | All 12 archived level cases declare positive installed thrust with a nested condition showing off and zero. The installed context check fails on all 12. The 12 actual off cases satisfy the context check. |
| Sections and controls | The 286 bare deck sections agree with the normalized overlay on leading-edge coordinates, chord and incidence. Both control groups share their hinge row. Symmetric pitch gain is positive on both sides. Differential roll gain changes sign across sides. The two hinge extents match the B19 export lateral endpoints at 239.46 and 453.17 mm. |
| Mass and CG | The B19 mass component ledger gives 0.9191957732 kg and CG x = 0.3064936194 m. Central component tensors are unavailable in this ledger. A separate manufactured case checks the parallel-axis calculation when all central tensors are present. |
| Stability | Native derivatives reproduce all 24 W6 failures. The W12 nominal equations reproduce all 24 nominal failures when using the saved inertia, with root agreement within 1e−5/s. The warm high-mass aft off damping ratio is 0.01811939. |

The raw force check uses the M2 ceiling of 5e−5 qS per component, with the M3 1e−4 N·m bound for the integrated moments. Mapping and saved arithmetic comparisons use a 1e−8 absolute round-trip limit, with 2e−5 m or m² where FSB geometry is printed to five decimals. The normal and pitching equilibrium limits are 0.003 N and 0.0003 N·m. Tests reject a signed control inversion, strip-force sign errors, swapped strips at identical total force, stale same-size geometry, lost or duplicated strips and contradictory propulsion. Reordering intact strip records is permitted by stable ID. [M2 native protocol](../m2/avl-protocol.md) · [M3 physical limits](../m3/balance.md)

## Open evidence

The processed section overlay and B19 hinge endpoints cover one archived geometry. The full original-export section/airfoil transformation and independent native deck assembly need repeating per parent and edit. This replay has no selected launch, grid or signed-roll capture. The earlier M3 audit supplies public signed-roll arithmetic. Every new design needs its own control extent, hinge, command, reference and symmetry qualification. W12 uncertainty bands and independently supported physical inertia and rate derivatives remain open. The calculation uses the archived uncut installation and leaves W9 open. No compatible matched experiment or new CFD calculation is introduced by this replay.
