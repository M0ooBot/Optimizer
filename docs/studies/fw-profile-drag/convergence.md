# B06 cruise comparison

24 cases (full roster), 12 chordwise panels. See [per-case results](cases.csv).

W6 requires Cnb ≥ 0.04/rad and Clb < 0, with a ±25% band. W12 requires Dutch roll damping ≥ 0.08, a stable roll root and spiral doubling time ≥ 20 s if unstable. The W12 band is ±25%.

- Fixture revision `0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae`
- Baseline revision `37fd7dceab75f22e316408363d03e052ad3a37ad`
- Corrected revision `cb991e2d00c26ea68041271f53f4303f1ab46c76`
- AVL 3.52 executable SHA-256 `46e9f0a6a0ded42279f15b3fa662b645966032e0768fc90e3047bc0972bf24c6`
- Model `fw-profile-stability-v1` uses AVL ST + fixed-trim profile load differences.

## Verdict changes

Each pair is nominal/worst under the same limits. Conditional observations cannot establish a pass.

No W6 or W12 verdict changed across models or step sizes.

## Support gaps

All trims and perturbations were supported.

## Step convergence

- Production uses β ±0.25°, p′b/(2V) ±0.005 and r′b/(2V) ±0.005.
- Interior uses β ±0.375°, p′b/(2V) ±0.0075 and r′b/(2V) ±0.0075.
- Large uses β ±0.5°, p′b/(2V) ±0.01 and r′b/(2V) ±0.01.

The range covers all available signed profile increments across cases and step sizes. The spread is the largest absolute difference between two step sizes on one case. Sign changes count cases with both positive and negative increments. The last column compares finite differences of the native AVL loads to the ST derivatives.

| Term | Increment range | Cases with ≥2 steps | Max spread | Sign changes | Max absolute AVL FD − ST |
|---|---:|---:|---:|---:|---:|
| CYb | -0.023507587 to -0.016619556 | 24 | 5.18807e-07 | 0 | 0.00112371 |
| CYp | -2.1845626e-05 to -8.1371454e-06 | 24 | 2.5704e-08 | 0 | 0.000994 |
| CYr | -0.00039214306 to -6.8295193e-05 | 24 | 3.29446e-08 | 0 | 0.000891 |
| Clb | -1.0918944e-05 to -4.0637144e-06 | 24 | 1.40589e-08 | 0 | 0.00113316 |
| Clp | -0.0035930246 to -0.0025880527 | 24 | 1.33853e-06 | 0 | 0.000957163 |
| Clr | 1.0112627e-05 to 1.5666283e-05 | 24 | 1.28516e-09 | 0 | 0.000923536 |
| Cnb | -0.0011905934 to -0.00021861598 | 24 | 9.11627e-06 | 0 | 0.00107075 |
| Cnp | -0.0041337991 to -0.00087077552 | 24 | 6.4327e-05 | 0 | 0.000997767 |
| Cnr | -0.0052079512 to -0.0036358613 | 24 | 1.62787e-06 | 0 | 0.00100385 |

| Mode | Range across all steps | Cases with ≥2 steps | Max spread |
|---|---:|---:|---:|
| Dutch roll damping | -0.014175832 to 0.049110235 | 24 | 3.35772e-05 |
| Roll root (1/s) | -18.695042 to -12.360575 | 24 | 0.000258822 |
| Spiral root (1/s) | -0.077470477 to -0.028904399 | 24 | 9.07239e-05 |
| Spiral doubling time (s) | — | 0 | — |

Doubling time applies only to an unstable spiral root. Empty ranges indicate unavailable data.

## Runtime

| Run | Native calls | Process starts | Native seconds | Summed worker seconds | Wall seconds | Workers |
|---|---:|---:|---:|---:|---:|
| Baseline | 59 | 59 | 876.43 | 924.25 | 160.99 | 6 |
| Corrected | 203 | 203 | 4385.36 | 4838.20 | — | 12 |
| Corrected including step study | 491 | 491 | 10505.12 | 11695.70 | 993.38 | 12 |

The corrected run shares each trim between the raw and combined checks. The CSV charges both to the combined row. Wall time was measured for the complete runs only.
