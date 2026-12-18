# K7 · Saved body-axis pitch moment

The independent check joins the [pitch-moment extract](https://github.com/M0ooBot/Optimizer/commit/340db14587f8b051eaa501f1ff41b8a22d50040c) to the [signed-state extract](https://github.com/M0ooBot/Optimizer/commit/7e28de1d134776ea96213fa7c0c933019bfc6cb9) by accepted saved index, case and state pointer, including the roll attempt ordinal. It verifies file hashes, identities, N·m units, coverage, support status and exact scalar values. The row comparison checks zero signs explicitly. The fault controls include a negative-zero substitution.

| Saved screen | Final pairs | Final roles with neither field | Roll-probe pairs |
| --- | ---: | ---: | ---: |
| Parent v1 | 83 | 76 | 46 |
| Parent v2 | 83 | 76 | 46 |
| Edit v2 | 83 | 76 | 44 |

All 385 pairs agree exactly for body-axis moment Y about the installed CG and scalar pitch residual. Each screen has 81 supported and two unresolved final pairs. All 135 paired zeros are positive zero in both fields. The parent bridge has no sign or signed-zero changes. Its maximum absolute difference is 1.0182826803983858e-15 N·m for 83 finals and 0 N·m for 46 probes. The 45 zero finals are retained as their own sign state.

The check uses compact projections of the same saved observations. The signed extract carries full observation digests and summary verification flags. The moment extract carries the summary digests, which agree between each roll probe and its own final role. Independent rehashes of the original observations and a physical moment reconstruction remain outside this evidence. The coverage is limited to the three original screens and the two saved pitch fields. Lateral force, child provenance, and support changes remain in their separate reviews.

```powershell
python -B docs/studies/fw-integration/m8/recovery/trial/installed_moment.py
python -B -m unittest discover -s docs/studies/fw-integration/m8/recovery/trial -p test_installed_moment.py -q
```
