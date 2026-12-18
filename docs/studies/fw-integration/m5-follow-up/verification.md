# Reproduction and verification

The host observer ran from 03:25:04 to 06:14:17 UTC on 16 December 2026. The 16 timed requests spanned 03:25:06 to 06:13:55 UTC from first submission to last receipt. The Linux checkout at `4b82da0111121c573bc40477b3a13f21ed8573a7` was detached, clean and LF-only on WSL2 6.18.33.2 with Python 3.12.14. The [protocol](campaign-protocol.md) and the [isolated native gate](native/protocol.md) predate timing. The raw campaign inventory SHA-256 is `78a938692dafc768404f65700dc13d77560174cf712120190654b80a11eef6d6`. The sealed M5 inventory at `6d179cbd` has SHA-256 `de31b6b7e0cbafe89f450361f88b9c808f17523e1545ce4972997478e9495dad`.

## Environment and source binding

The numerical environment used the verified B19 inputs, project dependencies and VSM dependencies from the preceding integration campaigns. Use the original frozen [B19 fixture instructions](../../../FW_SOLVER_IMPLEMENTATION.md#m0--establish-the-baseline-and-workload), the [private build record](native/velocity.md) and the executable checksums in the released provenance. The installed stock AVL SHA-256 was `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a`. The exact approved candidate is bound to the protocol revision and isolated evidence archive below. A rebuilt executable with a different digest requires its own screening.

The following command runs solvers. It requires absolute paths to the inputs, executables and a new output directory. Use a dedicated Linux scratch directory outside the evidence tree and a fresh environment with the project and VSM dependencies available. The timing source and the analysis source are separate checkouts.

```sh
export PYTHONPATH="src:.:$VSM_DEPS"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 BLIS_NUM_THREADS=1
export QT_QPA_PLATFORM=offscreen
CANDIDATE=d447a86d1cfeda671a76523477fd2034b241d58393d36061deacf54ff455ebba
ISOLATED=b66a7d4c110a3bc1ec9188969444cce4b11a6f225096aa31d2455ca535b5b33e
python -u -B -m tools.fw_m5_benchmark compare --m5-follow-up \
  --inputs "$INPUTS" --avl "$STOCK_AVL" --flow5-worker "$FLOW5" \
  --flow5-sha256 81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75 \
  --cpus 0,1,2,3,4,5,6,7 --workers 5 --memory-mib 12288 \
  --git-root "$PWD" --output "$CAMPAIGN" --native-avl "$PRIVATE_AVL" \
  --native-avl-sha256 "$CANDIDATE" \
  --native-avl-approval "M5FU-271ec2d8-$ISOLATED-$CANDIDATE"
```

An independent Linux observer started before the comparison and watched the launcher PID across its exec into the benchmark. It used `tools.fw_m5_host_telemetry monitor` with `--cpus 0-7`, a fresh output and ready file, a 10-second cadence and pidfd termination. [Telemetry](host/telemetry.jsonl) contains 1,015 samples with zero sampling errors. The [receipt-window rollup](host/rollup.json) was reproduced using monotonic submission and receipt bounds for all 16 requests.

The M6 session used other CPUs for native captures, service tests and a [two-worker constrained run](https://github.com/M0ooBot/Optimizer/blob/6a1d23640708ce025df9379da898966926fcf893/docs/studies/fw-integration/m6/performance/README.md). The constrained run used CPUs 14–17 and 4,096 MiB from 03:53:22 to 04:22:30 UTC. The minimum available WSL memory during timing was 7.53 GiB. Swap was nearly full at entry. No sampled competing native job had affinity overlapping CPUs 0–7. The last two warm rounds had no sampled competing native work. The private solver saved 55.87% and 54.14% respectively in those rounds. Short jobs between samples, shared hardware effects and Windows processes remain outside the overlap check. The private effect is large in every round. Neither stock intervention earns a speed promotion from these small receipt differences.

## Offline checks

The timed checkout ran `tools.fw_m5_benchmark analyze`, `seal` and `verify-archive` on the raw campaign. Analysis at `75072319` used the same captured data to extend the exact parity check to both stock interventions, apply qualification after reproducing the original audits, and evaluate held-out cases, flow5, CFD compatibility and W12 in all rounds. These commands use the private campaign and write into a fresh evidence location.

```sh
python -m tools.fw_m5_report "$CAMPAIGN" "$OUT/results.json" --markdown "$OUT/results.md"
python -m tools.fw_m5_host_telemetry rollup "$LOG" --samples "$CAMPAIGN/samples.json" > "$OUT/rollup.json"
```

A fresh checkout can use the [portable replay instructions](manifest.md) without private paths, installed solvers or new numerical work. The separate [isolated trial](native/velocity.md) and [bare B19 archive](cfd/bare.md) have their own verification steps. Use a checkout with historical Git objects for the archived CFD replay.

## Portable release

[Release index](release/release.json) SHA-256 `ffdbb153846739cc2ee0a46aaf8c759a104304810558ecffb4cce3f24fe6647c` binds 34 ZIP chunks. Publication included all 16 scheduled requests, with no replacement or conditioning requests. Original-byte verification matched all 16 private samples and complete solver-free replay passed for all 16. The original sealed M5 inventory passed before and after this campaign with 105 files.

The first sibling inventory attempt failed on the comparison object. The checker hashed its gzip envelope. The public index addresses the original decompressed bytes. The corrected reader at `23e5e19e` joins the indexed fragments, decompresses them and verifies the payload hash before decoding the comparison. The 13 focused inventory tests on Windows include a split stream and a wrong-payload control. The release bytes and timing evidence were unchanged.

## Test runs

Counts are per run. The suites overlap. The native regression runs took place outside the timed campaign.

| Source | Environment and scope | Outcome |
| --- | --- | --- |
| `4b82da01` | WSL preflight, all M5 tests plus M4 public and benchmark tests and successor mission | 130 passed, 2 warnings |
| `75072319` | WSL, `tests/test_fw_m[345]*.py` and `tests/test_fw_successor*.py` with authenticated B19 | 437 passed, 2 Windows-only skips, 33 warnings |
| `75072319` plus bare capture data | Windows Python 3.12.14, M5, M4 public, successor native, store and VSM tests | 123 passed, 26 Linux-only skips, 2 native B19 tests deselected |

The WSL regression used `FW_SUCCESSOR_TEST_INPUTS` set to the authenticated input directory and `PLANEOPT_M1_B19_DESIGN` to its `designs/flying-wing-1` subdirectory. Windows used the project environment and `-k 'not native_b19'`. See the [recovery matrix](recovery/README.md) for specific faults, the mounted-filesystem caveat and untested environments. The process-tree claim is confined to the tested Linux environment.
