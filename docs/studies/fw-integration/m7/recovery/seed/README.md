# A-SEED-01 B06 focused seed recovery

The two B06 initial LEVEL cases reached stock AVL in both v2 arms that use powered prediction. Every arm retained a conditional W3 failure at design-high and an unresolved W3 assessment at warm-high. All 30 AVL starts were reaped. Independent readback verified all 30 retained attempts for these four focused roles across the five arms. [Public case and comparison data](results.json) · [Verified readback](verified.json) · [Registered procedure](../focused/README.md)

## Scope and execution

On 17 December 2026, the plan-only preflight closed at 05:16:09 UTC. The authenticated B06 plan covered `design-high.launch.initial.level`, `warm-high.launch.initial.level` and their corresponding initial OFF prerequisites, all at 8 m/s. The five arms used fresh inputs and settled their own OFF cases. The execution marker was recorded at 05:16:28 UTC and the result projection closed at 05:24:18 UTC, an interval of 7 min 50 s. Each arm used one case worker and one math thread with CPU affinity 0–7. The cgroup limit was 6,144 MiB, the sampled cgroup peak was 1,019.3 MiB and the largest conservative sum of coordinator and worker-group peaks was 1,368.7 MiB. Cleanup confirmed no survivors among 48 observed process identities and five worker groups. [Public measurements](results.json)

| Arm | Case-window time (s) | AVL starts / reaps | Start cap | Warm-high LEVEL W3 | Design-high LEVEL W3 |
| --- | ---: | ---: | ---: | --- | --- |
| `stock-direct-v1` | 85.13 | 6 / 6 | 48 | Unresolved | Conditional fail |
| `stock-direct-v2` | 90.13 | 6 / 6 | 48 | Unresolved | Conditional fail |
| `stock-powered-v2` | 105.34 | 6 / 6 | 30 | Unresolved | Conditional fail |
| `stock-roll-v2` | 92.64 | 6 / 6 | 48 | Unresolved | Conditional fail |
| `stock-reduced-v2` | 91.56 | 6 / 6 | 30 | Unresolved | Conditional fail |

Per arm, the two OFF cases used one AVL start each, warm-high LEVEL used one and design-high LEVEL used three. All 20 logical cases were accounted for across the five arms. Native retries, Flow5 starts, VSM calls and signed-roll probes were all zero. The displayed case windows sum to 464.80 s. These are elapsed measurements for the focused seed scope. [Public measurements](results.json)

## Recovered observations and comparisons

Both OFF prerequisites reported native solutions outside the attached-flow angle or combined command bounds. The powered and combined v2 arms recorded bounded direct recovery for both LEVEL cases, with two electrical lookups and zero local prediction iterations per case. Each arm used five direct evaluations for the two LEVEL cases and started AVL four times. The second warm-high evaluation stopped at the command bounds before AVL dispatch. The historical combined reduced configuration stopped before AVL on both LEVEL cases. [Public case data](results.json) · [Historical B06 seed evidence](../REPLAY.md)

| Initial LEVEL role | Last α (°) | Last symmetric elevon (°) | Normal residual (N) | Pitch residual (N·m) | Powered state | W3 |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `warm-high.launch.initial.level` | 10.00000 | +5.00000 | −1.6640172482885305 | +0.15385988012422358 | Unresolved at attached-flow angle or combined command bounds | Unresolved |
| `design-high.launch.initial.level` | 7.42256 | +19.77053 | +2.0013272285623884 × 10⁻⁵ | −7.354596149783399 × 10⁻⁶ | Unresolved with incomplete matched strip profile drag | Conditional fail, worst margin −15.103863333333335° |

Design-high satisfies the 0.003 N normal and 0.0003 N·m pitch equilibrium limits. Its modeled pitch demand exceeds the W3 allowance even at the favorable edge of the pitch band. The missing strip drag leaves axial closure and released level electrical demand unresolved. Warm-high retains a measured trial with residuals outside both limits. The powered states and W3 observations in the table recur in all five arms. [Public case data](results.json) · [Registered independent readback](../focused/VERIFY-SEED.md)

### Exact `stock-direct-v1` to `stock-direct-v2` changes

| Role | Explicit requested setpoint (N), v1 → v2 | Saved applied scalar (N), v1 → v2 |
| --- | --- | --- |
| `design-high.launch.initial.level` | Absent → `0.8` | `0.8` → `0.8000000000000005` |
| `warm-high.launch.initial.level` | Absent → `0.8` | `0.8` → `0.8000000000000006` |
| `design-high.launch.initial.off` | Absent in both | Unavailable in both |
| `warm-high.launch.initial.off` | Absent in both | Unavailable in both |

The two `classification_change_roles` entries in the v1-to-v2 comparison mark the requested-setpoint label becoming explicit in the two LEVEL rows. The same fields account for both availability changes. Per-role support, execution, aerodynamic status and W3 assessments agree across the comparison. The greatest applied-thrust scalar delta was `5.551115123125783e-16` N at warm-high. V2's two applied scalars equal the catalog's delivered scalars already recorded by v1. Every other comparable scalar and vector component matched exactly, including installed thrust and moment vectors, axis and application point. The two OFF roles lacked comparable pitch residuals. With pitch counted once across its duplicate body-Y field, there were zero nonzero crossings and zero exact-zero transitions in the comparable LEVEL residuals. V2 direct versus each of the other three v2 arms had zero comparable scalar or vector delta, zero availability changes and zero support or decision changes in the projection. Aggregate W3 and W5 remained unresolved in this partial mission and no governing cases were assigned. [Exact paired results](results.json)

## Pins and independent readback

| Binding | Revision or SHA-256 |
| --- | --- |
| Recovery source | `8a795b22a04e0728ea89ebef56c839b43b492f2c` |
| Recovery wheel | `6cee0a6d229fa53dd622e8ee1a36fa5712d4512880e1517378c4f7f307859522` |
| Installed modeling package | `45db869c8666cc55272638b849597e649f94cb7026b3851e24674ae1b7e7cdb4` |
| Stock AVL 3.52 | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |
| Focused harness | `ee7b7b1ab3a58e520d9daf88d75379e8dd3c44d2` |
| Resolved B06 mission | `ec05201e9ce440b1cd2f4525fd6eabb0383b3660c717fb61240beb74dc41bf99` |
| Plan-only compact projection | `e94be9b8ce145d581aebfb09d6c75a097d895f06b7d0d90474bd3a45df3e3677` |
| Native-run compact projection | `71369370a1f4f704de1e2b41ff27b5debd330039ec3c085c2f123eadc1fda832` |
| Successful independent reader | `c3b94c256628f3375e5d14290465f7703e4d044c` |
| Independent verification projection | `988e3262d9f4eade47dea6537c677380a3a76f477195a14533b3796418f2c212` |

Preflight checked the installed wheel and package in isolated CPython 3.12.14, the stock executable and the approved Flow5 worker and three library hashes. The loader resolved the reviewed library copies. The four Flow5 digests and all five arm fingerprints are available in the linked evidence. The uncut installation and open W9 remain the model basis. [Build and model pins](../build/README.md) · [Flow5 provenance](../FLOW5.md) · [Arm fingerprints](results.json)

The first independent reader at `4fcec0ec7a44170c6c752a601220ca94321fe849` exited 2 with a `KeyError` for `motor_operating_points` during the attempt snapshot audit. B06 uses the production single-motor record with current and thrust at the top level. The original run and all 30 attempts were preserved. The execution-time status in `results.json` records this first readback. The corrected reader reconstructs channel electrical power from the recorded duty fraction, pack voltage and motor current, and checks that reconstructed channel power plus the recorded auxiliary load equals pack terminal power. A separately reported channel wattage is unavailable in this record shape. [Original projection](results.json) · [Corrected reader](../focused/verify_seed_evidence.py)

A-READ-01 completed at 05:30 UTC on 17 December 2026 under the verified shared reservation. It used one logical CPU, CPU 6, and one math thread. The cgroup capped memory at 6,144 MiB with swap disabled. The reader exited 0 and all eight observed process identities, the reader/writer and seven Git children, were gone at cleanup. The readback started zero solver processes.

The reader matched all 30 native starts and reaps to their retained AVL commands and lattices, verified 895 content-addressed objects by byte length and digest, and found zero unindexed objects. Each arm accounted for six native attempts and 179 objects. The ten OFF attempts retained raw AVL evidence with no accepted state. The twenty LEVEL attempts retained 25 state snapshots and ten selected case states. The reader checked the selected dense cases, raw reference and trim angles, and the reconstructed loads, propulsion and W3. All five arms verified the conditional design-high W3 failure and unresolved warm-high W3. The allowlisted projection passed a path and credential scan and a typed schema check. [Verified readback](verified.json)

Run the pinned reader from the worktree root at `c3b94c25` under the same reservation and resource limits. Set `FOCUSED_RUN` to the approved private seed run, `PRIVATE_RUNS` to a private directory outside the worktree, and `GIT` to the executable that can read the sealed inputs. [Readback procedure](../focused/VERIFY-SEED.md)

```sh
(
  set -eu
  umask 077
  readback=$(mktemp -d "$PRIVATE_RUNS/a-read-01.XXXXXXXX")
  report="$readback/verified.json"
  taskset -c 6 python3 -B docs/studies/fw-integration/m7/recovery/focused/verify_seed_evidence.py \
    "$FOCUSED_RUN" --git "$GIT" > "$report"
  printf '%s  %s\n' '988e3262d9f4eade47dea6537c677380a3a76f477195a14533b3796418f2c212' "$report" |
    sha256sum -c -
)
```

The digest covers the LF bytes emitted on a successful readback. The archived projection is available in the evidence publication revision. [Archived projection](verified.json)

The audited evidence supports the focused seed recovery finding. The signed-roll, historical sign-control, full-mission parity, delivery timing and qualification decisions require their registered comparisons. [Scope and prior sign evidence](../REPLAY.md)
