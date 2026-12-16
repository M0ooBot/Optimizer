# Timed B19 candidate identity and decisions

All eight completed public M9 B19 attempts matched the request and preview bytes for their nominated stock arm. Each attempt's saved inventory contains the same 96 independently hashed B19 input files. The audit verifies the candidate wheel against Git and recomputes both captured B19 plan fingerprints. It joins the reported request and preview hashes, the result and scheduler hashes, and the case, dense object, and reuse locators for each attempt. Each receipt accounts for 151 planned entries, comprising 130 direct, 16 excluded and five unresolved. [Sealed M9 evidence](https://github.com/M0ooBot/Optimizer/tree/8c98b81376702ca272269e0f08c739b7de87f012/docs/studies/fw-integration/m9/timing/b19)

| Arm | Configuration | Preview plan SHA-256 |
| --- | --- | --- |
| D | `stock-direct-v1` | `4207a0c04bf336a9b07c06548d7c0ef45412073abe62295353622e43137346ea` |
| R | `stock-reduced-v1` | `f5d76390694fafc0df1843c753b29ea242ee0af5311128f21863b7012ea8e925` |

The campaign report cites the exact nominated source, wheel, runtime model and stock AVL hashes. The independent [candidate identity replay](../candidate/identity.md) verifies the preserved package bytes and derives the static stock D and R configuration fingerprints from the recorded deployment. The timed audit verifies each cited frozen request and preview against Git, including the independently enumerated physical case roles and signed conditions. Visible timed AVL reference geometry is checked against that plan. The compact timing release carries hashes and locators for the original saved payloads and transport captures. Per-attempt installed runtime bytes, the dispatched plan event, and the full saved case, scheduler and transport bodies still require the original captures for independent replay.

Each of the cold and three warm pairs contains all 147 physical roles. The support and check projections agree, with the single plan-authorized reuse and the 38 bounded-powered R roles identified separately. The four R runs published 180, 180, 168 and 168 provisional signed estimates in round order. Every version has a matching retraction and each of the 48 signed settings ends in direct evidence. Version order, retraction chronology and source parent hashes are checked for every retained estimate. The portable history stores estimate hashes and source links. Its payload scope supports lineage and lifecycle checks.

| Check | Result in all four pairs |
| --- | --- |
| W2 static margin | Marginal in the nominal summary. Governing case `design-expected.cruise.pack_aft.level`. |
| W3 pitch stop | Unresolved in the nominal summary. Governing case `design-expected.fast.off`. |
| W4 common roll travel | Unresolved, with `design-expected.fast.off` governing the diagnostic cap. |
| W5 signed roll | Unresolved, with `warm-expected.launch.initial.off.roll.minus.low` the lowest direct setting with parent authority. Twelve native-probed settings per arm lack qualifying parents. |
| W6 directional stability and W12 lateral modes | Each criterion fails in all 24 cruise roles. The lowest retained directional margin and the lowest nominal Dutch-roll damping occur at `warm-high.cruise.pack_aft.off`. |
| Flow5 | Cruise uses `warm-expected.cruise.pack_aft.level` and climb uses `warm-expected.launch.initial.steady`. Both retain high pitch discrepancies and remain within the reported axial threshold. |
| Low-speed VSM | Unresolved, with 4 of 9 supported angles in the bare-neutral 8 m/s curve. |

The W2 replay checks the band and class from the retained nominal margin. W3 uses the retained signed pitch and the original intent's throw and band. W4 and W5 check available travel from measured pitch, signed control stops and parent support. W6 uses retained yaw and roll slopes with the original threshold and band. The W12 check confirms nominal damping failure. Full W2 derivative and W12 sensitivity reconstruction require the saved observations. The P1, W7, W9 and W10 gaps remain open. These identity and decision checks support the public receipt review. See the [timed numerical and resource checks](README.md) for the separate sign, timing and qualification gates.

Run from the Optimizer root with Python 3.11 or newer and the M8 evaluator dependencies.

```powershell
$env:PYTHONPATH = '.'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
python -B docs/studies/fw-integration/m8/timed/identity.py
python -B -m pytest --noconftest -p no:cacheprovider -q docs/studies/fw-integration/m8/timed/test_identity.py
```

Tests exercise changed package and arm previews, rehashed input substitutions, displaced observations and CG, stale estimate parents and overlapping generations, and common-mode changes to decision classifications, signed travel, diagnostic parents and support.
