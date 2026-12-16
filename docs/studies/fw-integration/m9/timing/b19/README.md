# B19 candidate measurements

**Neither arm met the 90 s complete CG or 300 s delivery targets.** On the nominated wheel all eight B19 requests completed, and all four pairs failed exact pitch-sign agreement. The resource observer could not establish continuous claim-adjusted headroom. The following client observations are descriptive. The registered audit counts zero qualifying warm pairs. Keep D independent and R experimental.

[Candidate registration](../../candidate/README.md) · [Audit results and exact signed fields](report.json) · [Detailed case and inventory records](details.jsonl.gz) · [Disk samples](disk.jsonl.gz) · [Observer close](tree-end.json)

## Client receipts

Times in seconds from submission, in actual request order. Geometry and initial aerodynamic receipts met the 10 s and 60 s targets in every run. No run established a supported low-speed milestone. The provisional CG was later retracted. The complete milestone required the grid and the cruise evidence. Final includes the structured response after committed progress.

| Pair | Arm | Geometry | Aero | Launch | Provisional CG | Complete CG | Commit | Final |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Cold | D | 8.14 | 46.46 | 82.68 | 52.08 | 1,617.74 | 4,014.92 | 4,021.67 |
| Cold | R | 9.49 | 46.31 | 46.40 | 52.91 | 1,126.31 | 2,709.22 | 2,713.18 |
| Warm 1 | R | 6.85 | 45.78 | 45.78 | 54.09 | 1,130.47 | 2,701.83 | 2,705.93 |
| Warm 1 | D | 9.77 | 47.32 | 81.69 | 53.58 | 1,652.90 | 4,021.50 | 4,026.40 |
| Warm 2 | D | 8.14 | 45.70 | 80.02 | 52.29 | 1,660.14 | 3,983.23 | 3,988.05 |
| Warm 2 | R | 9.85 | 48.59 | 48.66 | 54.33 | 1,122.85 | 2,704.47 | 2,709.49 |
| Warm 3 | R | 7.36 | 44.29 | 44.38 | 49.89 | 1,109.51 | 2,733.46 | 2,738.75 |
| Warm 3 | D | 9.44 | 47.43 | 81.74 | 53.62 | 1,646.73 | 3,933.32 | 3,938.94 |

Warm median CG missed by 1,562.90 s for D and 1,032.85 s for R. Median receipt missed by 3,688.05 s and 2,409.49 s respectively. The median of within-pair changes was −32.36% for CG and −32.06% for delivery. Both magnitudes require explicit review. The elapsed comparison includes the registered public 9p/exFAT publication path and changes to computational work. These percentages cannot be transferred to another filesystem, a different binary or a single reduction switch.

## Work and decisions

Each arm accounted for all 151 logical entries. D used 275 AVL and four flow5 processes, R used 178 and four. Both used 17 VSM library calls. The 97-start difference was outside signed roll. Every provisional R estimate was retracted. The cold and first warm R receipts each contained 180 estimates, compared with 168 on each later R request. All four ended with direct roll probes and zero terminal estimates. The 12 additional estimates and matching retractions account for the 24-event difference.

Each pair matched 147 physical cases. All 821 comparisons with declared magnitude tolerances were within bounds, and 1,095 other values were compared without a declared tolerance. **16 nonzero pitch residuals changed sign in each pair**, with the same changes recorded in body-axis Y moment. Their absolute changes ranged from 1.57294998003 × 10⁻⁶ to 1.89032971024 × 10⁻⁴ N·m. The duplicated fields count as 32 reported sign changes. No magnitude result waives the sign check. The report retains both unrounded values, axes, references, original JSON pointers and object hashes under `pairs[].saved_comparison.signed_pitch_load_changes`.

## Limits and replay

Static priority, five workers, eight CPU slots and one math thread on both arms. The observer closed after all tracked processes disappeared. Peak sampled tree RSS was 10,695.36 MiB, leaving 1,592.64 MiB against the 12,288 MiB ceiling before unused claims. Whole-tree unused claims are unknown between admission events. No six-worker inference. Allocated bytes peaked at 8,024,498,176 in one combined disk scan, including 30 s sampling uncertainty. All eight published records occupied 7,146,569,728 allocated bytes. The disk scan excludes its own stream and the observer file.

The [replay](../README.md) verified the full originals after both servers closed. The detailed JSONL has SHA-256 `5d0a67f03918562e3637e76a364088ac85ded267b6bc373bc3f21e3b8ff5f774` after decompression. The original resource stream has digest `6934ba71dc712e14d3ec8ffd4305e7ca1a029ae7ec85762cb8d42263093d10b7`. Keep original path-bearing client and saved-run records on the operator host.
