# Public B19 measured direct and reduced decisions

The offline replay joins the two completed B19 stock screens on 147 mission roles. All physical case inputs match independently reconstructed source bindings, and all 151 published dispositions agree. Each arm has 130 direct, 16 excluded and five unresolved cases. The replay authenticates the two configurations and canonical plans, their shared stock AVL executable, and their distinct installed model package digests. This is one measured direct/reduced pair across different service builds. [Direct client capture](https://github.com/M0ooBot/Optimizer/tree/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct) [Reduced archive and provenance](https://github.com/M0ooBot/Optimizer/blob/e264bbbf376f31793f61b7fb995d38c1d47ecfdc/docs/studies/fw-integration/m7/workflow/b19/reduced.md)

```powershell
python -B docs/studies/fw-integration/m8/reduced/pair.py
python -B -m pytest --noconftest -q docs/studies/fw-integration/m8/reduced/test_pair.py
```

## Supported decisions and measured differences

- Both scopes retain W2 marginal and W3 unresolved. The nominal and broader numeric governors each remain the same across arms. All 24 W6/W12 cruise assessments and their common warm-high aft OFF governor agree. Supported static, climb and endurance threshold calculations agree with the case observations. The CG grid is inconclusive and the installation remains uncut with W9 open.
- All 48 final signed settings have direct probes. The four speed/sign governors persist, at 2.63962° at 8 m/s and 2.78787° at 10 m/s. In each of 12 speed/sign/pitch-edge groups, all four diagnostic parents are within 0.25° of the actual minimum. Measured reduced spreads range from 0.02845° to 0.08206°. Twelve settings at 8 m/s lack supported parents for authority, and the aggregate W5 remains unresolved.
- Reduced raw VSM strips reproduce the summed sample forces and moments. Both arms retain four supported angles out of nine, without a qualified stall result. The same two Flow5 sources retain their pitch warnings and have no axial tolerance crossing. The reduced client also surfaces the two stability and two Flow5 warnings explicitly, while the earlier direct client carries the underlying findings in its detailed report.
- The comparison matches the published 821 rows within their M7 ceilings and 1,095 finite pairs without an M7 ceiling. Under the registered M8 comparison policy, the largest absolute bounded magnitude differences are shown below. The strict sign rule has exceptions. [Published paired numeric rows](https://github.com/M0ooBot/Optimizer/blob/a5e664e3839afdc8df2bc5498d2124f872c9b258/docs/studies/fw-integration/m7/workflow/b19/direct-reduced-comparison.json) [Registered comparison ceilings](../decision-policy.md)

| Compatible quantity | Largest measured difference | Registered ceiling |
| --- | ---: | ---: |
| Lift | 0.0028053 N | 0.10 N |
| Angle of attack | 0.00230° | 0.25° |
| Symmetric command | 0.00893° | 0.25° |
| Required signed roll and remaining travel | 0.0020177° | 0.25° |
| Body moment component and pitch residual | 0.00026860 N·m | 0.02 N·m |
| Electrical power | 0.174265 W, 1.41697% of direct | 5% of direct |
| Steady climb rate and target margin | 0 m/s | 0.10 m/s |
| W6 yaw and roll slopes | 0 and 0.000006 rad⁻¹ | 0.005 rad⁻¹ |
| W12 Dutch-roll damping ratio | 0.0000032443 | 0.005 |

## Exact-sign exceptions

The replay finds 16 true crossings through zero. Each is represented twice in the stored observations, as the pitch residual and as the pitch component of the body moment about installed CG. The CLI reports all 32 field records with case ID, component, value, units and magnitude. The registered exact-sign gate remains unsatisfied. Each arm separately satisfies its 0.0003 N·m trim closure threshold on these cases. No control command or travel direction reverses, and no applicable decision changes.

| Case | Direct pitch residual (N·m) | Reduced pitch residual (N·m) | Absolute difference (N·m) |
| --- | ---: | ---: | ---: |
| `warm-expected.cruise.pack_aft.level` | +3.50667e−5 | −2.44461e−5 | 5.95128e−5 |
| `warm-expected.launch.established.level` | −1.59877e−5 | +2.10873e−5 | 3.70751e−5 |
| `warm-expected.launch.established.full` | +1.70883e−5 | −1.59048e−4 | 1.76136e−4 |
| `warm-low.cruise.pack_forward.level` | +3.85923e−5 | −6.81166e−6 | 4.54039e−5 |
| `warm-low.cruise.pack_aft.level` | +4.19685e−5 | −9.51951e−6 | 5.14880e−5 |
| `warm-low.fast.level` | +2.41591e−6 | −3.37153e−5 | 3.61312e−5 |
| `warm-high.cruise.pack_aft.level` | −1.06607e−6 | +6.22150e−6 | 7.28757e−6 |
| `warm-high.launch.established.level` | +2.73790e−5 | −1.03475e−5 | 3.77264e−5 |
| `design-expected.cruise.pack_forward.level` | −1.71173e−5 | +6.27633e−6 | 2.33937e−5 |
| `design-expected.launch.established.level` | −4.29676e−7 | +1.14327e−6 | 1.57295e−6 |
| `design-expected.launch.established.full` | +4.02766e−5 | −1.48756e−4 | 1.89033e−4 |
| `design-expected.launch.established.steady` | −1.97029e−5 | +1.06329e−5 | 3.03358e−5 |
| `design-low.cruise.pack_forward.level` | +8.96585e−6 | −3.13367e−5 | 4.03026e−5 |
| `design-low.launch.initial.level` | −1.99437e−5 | +4.43071e−6 | 2.43744e−5 |
| `design-high.cruise.pack_forward.level` | +1.50048e−5 | −2.65776e−5 | 4.15825e−5 |
| `design-high.launch.established.level` | +5.70711e−6 | −1.69645e−5 | 2.26716e−5 |

No sign difference comes from a zero encoding. Among the quantities without a paired ceiling, 29 axial residuals cross from negative to positive. They comprise 26 supported level trims (12 cruise, nine launch and five fast) and three supported steady climbs. No held-path surplus crosses zero. Every affected axial residual stays within ±0.01 N in its own arm, with a maximum individual magnitude of 0.00932902 N. The steady-climb margins and verdicts agree. The maximum paired axial difference is 0.01312953 N. The 18 unbounded normal residual crossings also meet the per-arm closure limit, with a maximum paired difference of 0.00266356 N. Body force, thrust, modeled drag, static margins and lateral-mode time quantities retain their differences without a paired numerical verdict where the registration supplies no ceiling.

The reduced ZIP supplies a raw VSM object plus compact AVL results. The separate [direct raw audit](../direct/raw.md) verifies selected D native states, with reduced AVL strips and commands mostly outside the portable comparison. The historical 106-start workload is a separate solver-free projection. This replay compares the measured 275-start direct and 178-start reduced arms and provides zero native dispatches or timing measurements. It does not establish a qualification or release outcome.
