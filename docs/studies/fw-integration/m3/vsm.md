# VSM native work reconciliation

B19 replayed all nine frozen 8 m/s bare-neutral angles with zero refinements. The adapter invoked VSM 17 times, including eight Reynolds updates and zero retries. All four guarded runs agreed with the archived loads, strip evidence, continuation, support flags and qualification events under the [frozen comparison](vsm-protocol.md). Operating support holds through 6° and is partial from 8° onward. The local limit, wing peak and W7 remain open.

| Work | Frozen M0 plan | M3 plan | Observed sweep |
| --- | ---: | ---: | ---: |
| Requested VSM angles | 9 | 9 | 9 |
| Additional VSM angle slots | 4 | 4 | 0 |
| Maximum VSM angle dispatches | 13 | 13 | 9 |
| Maximum VSM native invocations | 13 | 104 | 17 |
| Request-wide planned native maximum, all solvers | 163 | 254 | — |

The planner reserves one initial solve per requested angle as its nominal floor. The native allowance is eight per angle, including initial attempts, Reynolds updates and retries. The total reservation is therefore 13 × 8 = 104 native attempts. A retry of a native numerical exception reuses the Reynolds table, starts with zero circulation and consumes an attempt inside both caps. If the retry allowance or invocation budget is exhausted, the angle retains its numerical failure. Deterministic controls exercise an early retry, an exception on the eighth invocation, all 104 reserved invocations and rejection of further angles. The non-VSM planner rows compare exactly against M0.

The isolated clocks on logical CPUs 19–23 with one math thread were 7.113 s for the first sweep and 4.363, 4.238 and 4.188 s for subsequent sweeps. Their median was 4.238 s. The [M2 timings](../m2/vsm.md#cost-and-replay) are historical measurements under different resource settings. The isolated clock covers VSM preparation and solve time.

[The summary](vsm-results.json) carries both planner ledgers and the per-angle support and native counts. [The compressed run record](vsm-native.json.gz) includes full strip evidence, fixture hashes, source and dependency identities, clocks and resource settings. SHA-256: `5ae9ba33063c37bb2737a5b016905d42507daf6f13928fe6150cc2c9eba1affe`.

Replay the comparison without starting VSM or AVL. Pass a frozen input directory and the stock AVL path to reproduce the guarded native sweep.

```sh
PYTHONPATH=src:. python -m tools.fw_m3_vsm_compare
PYTHONPATH=src:. python -m tools.fw_successor_plan
PYTHONPATH=src:.:/tmp/fw-m2-vsm-deps OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 \
  taskset -c 19-23 python -m tools.fw_m3_vsm_compare \
  --inputs /tmp/fw-m0-b19/inputs --avl /tmp/fw-m2-avl-build/stock/avl \
  --archive /tmp/vsm-native.json.gz --output /tmp/vsm-results.json
```
