# B19 joint comparison

The [joint schema](SCHEMA.md) and [frozen protocol](../PROTOCOL.md) distinguish dimensional load matching, attachment, supported local section limits, and physical validation. The case roster covers nine geometries, three methods, six weight demands and two lower lift controls at 8 m/s. The reduction retains explicit unattempted combinations and records the actual mesh separately from its requested target. The archived W7 and launch results remain the reference records under [the original study](../../fw3-issue-28/baseline/W7.md).

## Read the outputs

- [Cases and eligibility](results/b19-cases.csv) contain attempted aerodynamic states and their native statuses. [Demand results](results/b19-matched-demands.csv) retain directly rechecked loads, algebraic matches with unresolved attachment and screened interpolation or refusal reasons. The mass-and-speed demand requires direct re-evaluation.
- [Folded lift](results/b19-common-span-loads.csv) includes dimensioned force and force per metre in 20 equal-width main-wing bins plus the exact outer and elevon boundaries. Each original signed strip contributes in proportion to its covered projected interval. [Native section margin](results/b19-native-span-margin.csv) uses each method's own section coefficient and peak. Missing denominators stay blank. Regional lift shares remain available from verified force closure even when the peak or attachment cannot be established.
- [Paired deltas](results/b19-paired-deltas.csv) use each method's variant minus its matching base. [Sign stability](results/b19-sign-stability.csv) separates qualified changes from algebraic load-only ranges. [Cross-method stability](results/b19-cross-method-stability.csv) reports compatible control targets without pooling different solver load definitions.
- [Events](results/b19-events.csv) and the [failure inventory](results/b19-failures.csv) retain scope, model gaps, primary/alternate configurations and superseded backend refusals. The [decision table](results/b19-decision-table.csv) keeps first encounter, conditional speed, weighted reserve, observed separation and controllability distinct.

![Direct aircraft CL at 8 m/s on the three baseline representations](results/b19-direct-lift.png)

Each point is a direct baseline solver state at 8 m/s. Hollow points have unresolved attachment. Crosses at the bottom indicate attempts without valid direct CL. The horizontal weight line is computed from the frozen mass, density and reference area. Shaded legacy A/B ranges use their 0°–4° fit CL, and the shorter independently sampled AVL comparison extends to the blue dash-dot ceiling on B. The legacy fit and regression probes use their specified operating conditions, alongside the separate 8 m/s comparison.

![B19 base spanwise load and section reserve on the lower control targets](results/b19-span-margin.png)

The upper curves use folded lifting loads at the attempted equal-lift controls. Dotted traces are algebraic force matches or section ratios with unresolved attachment. A fold allocates force over strip width and does not average utilization. The lower panels retain each method's native strip location. Only directly matched numerical loads are plotted, and only where a strip has a supported denominator before the local peak. Unmatched probes remain in the native margin table with their failure status.

![B19 regional lift share variation on the two lower controls](results/b19-share-direction.png)

Each horizontal segment covers the numerical paired ranges across the retained configurations. A hollow endpoint uses algebraically matched loading with attachment unresolved. An x denotes incomplete solver pairs. The shaded band is ±0.02 regional lift share. Movement beyond it is a load distribution change in this model, with no observed B19 effect on stall resistance.

## Legacy LL16 root-speed check

![Legacy LL16 fit and ten direct W7 root-speed probes](historical-w7/ll16-w7-direct.png)

The two 0° and 4° samples at 9.649 m/s define the legacy fit. Its dashed extension is shown alongside ten independent direct probes between 0° and 24° at the 9.054 m/s fitted W7 root speed. The demand CL is 0.727. The largest direct sample is CL 0.386 and 4.79 N at 14°. Solid circles passed their pointwise section screen. Open circles retain unresolved attachment. The fit crossing has no directly supported incidence, and the largest sampled value has no independently supported bounded aircraft peak. [Complete plotted data](historical-w7/ll16-w7-direct.csv)

## Reproduce and verify the tables

From the isolated study checkout, after the case runners publish their raw records, use the stock Python environment for deterministic reductions. Add the solver environment and matplotlib to regenerate plots. The reduction reads original archived measurements along with the new evidence. It invokes no aerodynamic solver. The manifest explicitly lists the input files and output locations.

```sh
python -m tools.fw_study_1b.compare.publish --plots
python -m tools.fw_study_1b.verify --write
python -m tools.fw_study_1b.verify
```

The verifier checks both original offline evidence packages, pins the frozen Study 1 base and protocol inputs, validates Markdown references and recomputes B19, FX, S8036 and RPI summary tables. A missing raw record, mismatched hash or changed score stops verification. The optional inventory writer is for an intentionally final, reviewed acquisition.
