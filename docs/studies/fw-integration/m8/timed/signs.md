# Exact-candidate B19 numerical and sign review

The cold pair and all three warm pairs reproduce the same 16 nonzero pitch residual sign crossings. They appear as 32 field records per pair because the saved pitch residual equals the Y component of total body moment about the installed CG. The M8 exact-sign gate remains unsatisfied in all four pairs. The signed travel and modeled check verdicts agree within the observed scope. [Sealed M9 evidence](https://github.com/M0ooBot/Optimizer/tree/8c98b81376702ca272269e0f08c739b7de87f012/docs/studies/fw-integration/m9/timing/b19) [Registered comparison policy](../decision-policy.md)

| Pair | Paired mission roles | AVL load states reconstructed per arm | Distinct pitch sign crossings | Duplicate published fields | Same case IDs and exact D/R readings as earlier M7 pair |
| --- | ---: | ---: | ---: | ---: | --- |
| Cold | 147 | 77 | 16 | 32 | Yes |
| Warm 1 | 147 | 77 | 16 | 32 | Yes |
| Warm 2 | 147 | 77 | 16 | 32 | Yes |
| Warm 3 | 147 | 77 | 16 | 32 | Yes |

Each 151-case receipt retains 130 direct, 16 excluded and five unresolved outcomes. The affected 16 underlying values are listed in the [earlier signed exception table](../reduced/pair.md#exact-sign-exceptions). The replay emits each exact value, absolute delta, case ID and unit in JSON for all four timed pairs. Each crossing is linked by arm to its result digest, dense case object, installed-CG reference, body axes and distinct JSON pointer. The replay checks every attempt file inventory against its canonical digest. The native files themselves are outside this sealed Git summary, so their listed digests and pointers establish provenance links without re-reading their bytes. Earlier M7 D/R runs used different service builds. These eight attempts use the nominated model and all four independently reproduce the same signed readings.

## Numerical scope

- The replay recomputes aerodynamic force and moment from the retained AVL coefficients, original B19 atmosphere and independent area, chord, span and installed CG. It derives installed thrust and its moment from the thrust axis and station and checks the total body force, pitch moment, lift and normal residual. All 77 aerodynamic states in each arm close these identities. Supported states stay within the 0.003 N normal and 0.0003 N·m pitch limits. The separately pinned original B19 atmosphere supplies the solver density. Its difference from workbook reconstruction stays below 1e−6 kg/m³.
- All 821 published M7-bounded metric pairs per round reproduce their arithmetic and magnitude gates. The 1,095 other published pairs have no M7 limit. The replay applies an additional M8 limit only where the registered quantity applies. The largest differences are 0.00280529 N lift, 0.00893° symmetric command, 0.00201767° required signed roll and remaining travel, and 0.000268603 N·m body moment and pitch residual. Electrical power differs by at most 0.174265 W, or 1.41697% of direct. Climb-rate and target-margin changes are zero. The signed pitch exceptions satisfy absolute moment tolerance.
- Every pair has 29 axial and 18 normal residual zero crossings in quantities without paired ceilings. The replay derives axial residuals from source thrust, incidence, path angle, weight and the retained modeled drag. It does not recalculate the drag model. Each axial crossing is either level trim (26) or steady climb (three). No held-path surplus crosses zero. Every supported paired level and steady axial residual stays within its 0.01 N per-arm gate. The replay also found zero signed-zero encoding differences.
- The 48 signed command and travel rows per arm reproduce the 10.2747° diagnostic cap, signed physical interval and remaining margin. Both arms retain four near ties in each of 12 speed/sign/pitch groups. The replay independently ranks measured and qualifying-parent governors. Twelve signed settings lack supported parent authority. Required roll commands retain their sign across arms. W5 remains unresolved.

The attempt records include original compact aerodynamic fields. Metrics absent from those records, such as electrical demand, stability outputs and most control values, come from the sealed pair rows. The replay checks their arithmetic and ceilings, and verifies that each role carries the same numerical field inventory as the authenticated earlier comparison. Numerical values come from the timed evidence. The timed records lack the original native solver files, stability outputs and roll probes needed to rederive these quantities. The sign gate remains unsatisfied, and this audit supplies no timing, release or blind qualification outcome.

Run from the M8 checkout with the pinned Git objects available.

```powershell
python -B docs/studies/fw-integration/m8/timed/signs.py
python -B -m pytest --noconftest -q docs/studies/fw-integration/m8/timed/test_signs.py
```

Fault tests cover altered original inventories, wrong JSON pointers or units, missing and duplicated sign records, inconsistent duplicate body pitch, changed aerodynamic coefficients, detached paired readings, transfer of a metric to an excluded role, an independently exceeded axial closure threshold and a substituted signed governor. No solver dispatch occurs.
