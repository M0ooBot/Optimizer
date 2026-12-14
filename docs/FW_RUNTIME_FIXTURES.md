# Reproducing the flying-wing timing workloads

The audit and rebalanced workloads use the same Wing-Builder candidate, `fw1-003-centre-long-nose-widest-tail15`, and the same archived catalog. The source commit was `6d367ce326871555962af2914f50992905efa218`. The audit's manifest adds the 12 m/s cruise and 18 m/s fast study conditions. The archive includes the original parts, section data, complete CAD, and an isolated copy of the historical catalog in which the power system could run. The current production catalog records approvals separately. [Candidate A's geometry investigation](FW_CENTRE_SAMPLING.md)

| Frozen input | SHA-256 |
| --- | --- |
| Audit candidate.json | `ad755106e9f09c13b58b296f51993fa046174b3ca7301c82236b05ca42e11caa` |
| Audit and rebalanced sections.json | `7d7ec54ec6207945d97b6a1c07bc4e0583eb804e2691eb60f9ad6c3988b75629` |
| Audit workbook.xlsx | `fb1f8ce07fef98f71497c892cb844f6507131e0829bfe563f9d0fab30e2bb7d2` |
| Audit intent.yaml | `1521d0759f02dbe5d7bed4785800226100541966b0d469f74f22729146aa79ad` |
| Rebalanced workload workbook.xlsx | `e2a7cfc0316a62c7017dd2089eb6e434c1586f36094be1907b1b1dbd821f6caf` |
| Rebalanced workload intent.yaml | `d90842adfbd93b114326572345cf0b84cbcf73f9cd40ba967861f2fef45dfdd7` |
| Evaluation catalog fingerprint | `28dbd225a8d97f9b605de5e93224285e1a9fabf893e410bac32e3cdf44fb87a6` |

### Candidate A

Start from the `inputs` directory of the audit evaluation `evaluation-9f805149ce4f4a37b3ad96f59d100640`. It contains `designs/flying-wing-1` and `catalog`. The compressed copy retained on the solve device is `FW1-A-audit-inputs.tar.gz` (SHA-256 `75914676c0456e829ce2dbaf44ca4658032a06c9ebc5b4ca4f71d57d44968599`). Tests of the corrected 84-station centre export are separate. Replacing A's geometry between the baseline and optimized runs would change the workload.

### Rebalanced workload

The [controlled workbook](../tools/data/fw3-runtime/rebalanced-workbook.xlsx) changes mass placement and uncertainty so the solver can exercise the CG scan. Catalog and fixed masses use a benchmark x station of −5 mm. The pack goes to x = 93 and 116 mm in its two cases. Its mass and other catalog component masses use the historical expected values as fixture inputs. Fixed mass and construction-rate ranges extend ±0.5% around their expected values. The spar uses its measured centre at (224.760, 0, 4.366) mm. These coordinates are in workbook axes. The expected total is 0.605913 kg with forward/aft CG x = 106.909/112.584 mm. The complete low-to-high mass ranges overlap over x = 107.424–112.228 mm.

The fixture keeps the original intent values, both flight days, model-error bands and installed stops. W8 and W9 detect the changed workbook and cannot confirm the physical installation from the old export. The equipment arrangement and synthetic mass measurements exercise software. A buildable installation needs a separate design and export.

This rebalancing trial found conflicting physical limits. At low mass on the warm day, launch speed was 7.973 m/s. At x = 107.50 mm the powered launch needed −5.056° of pitch. W3 permits a nominal magnitude of 4.667° once its ±2° band is included. At x = 107.75 mm the powered launch still needed −4.949°, while powered fast flight already had only 6.996% MAC static margin against the 7% robust lower limit. Local slopes put the W2 and W3 crossings about 0.67 mm apart. These are solver feasibility probes. The original placement remains a reference case even when it does not provide a passing CG interval.

In a fresh copy of the audit inputs, create the second design alongside the first. Run these commands from the Optimizer worktree, in a shell with the locked project environment available. Set `audit` to the absolute path of that fresh inputs directory.

```sh
audit=/path/to/audit/inputs
fixture="$audit/designs/fw3-bounded-fixture"
mkdir "$fixture"
cp -R "$audit/designs/flying-wing-1/geometry" "$fixture/geometry"
cp tools/data/fw3-runtime/rebalanced-workbook.xlsx "$fixture/workbook.xlsx"
uv run --locked python - "$audit/designs/flying-wing-1/intent.yaml" "$fixture/intent.yaml" <<'PY'
from pathlib import Path
import sys
import yaml

source, target = map(Path, sys.argv[1:])
target.write_bytes(yaml.safe_dump(yaml.safe_load(source.read_bytes()), sort_keys=False).encode())
PY

revision=fw1-003-centre-long-nose-widest-tail15
uv run --locked --extra mcp --extra cad python tools/benchmark_mvp.py \
  "$audit/designs" "$audit/catalog" flying-wing-1 "$revision" A.jsonl --require-flight-workload
uv run --locked --extra mcp --extra cad python tools/benchmark_mvp.py \
  "$audit/designs" "$audit/catalog" fw3-bounded-fixture "$revision" rebalanced.jsonl --require-flight-workload
```

The benchmark saves the input hashes, per-case outputs, CG evidence and timings. Each call uses a new result ID and fresh solver state. Elapsed times include the complete MCP round trip.

Audit saved JSONL trials or a full `result.json` without rerunning the solver. The audit checks the exact launch, cruise and fast case roster, the full 8- and 16-strip comparisons, the bare-wing comparison, and the six labelled W7 solves. A recorded unresolved mesh with a reason counts as covered. A missing mesh does not. A cross-check that the run's own `pitch_cross_check` setting skipped is counted under `not run`. Benchmark with `--pitch-cross-check on` or `off` to fix it, and audit a run with it against one without it by adding `--allow-cross-check-difference`.

```sh
python tools/benchmark_mvp.py audit full.jsonl
python tools/benchmark_mvp.py audit custom.jsonl serial.jsonl replay/result.json \
  --compare-to full.jsonl --require-bounded-cg
```

The second command compares each supplied run to the first full-compute trial for the same fixture and source revision. Use the bounded-CG flag for a fixture intended to return a verified interval. The audit reports differences in hashes, solver versions, evidence labels, verdicts and numerical results. `--numeric-atol` sets the absolute numerical comparison tolerance, which defaults to 2 × 10⁻⁵ alongside a relative tolerance of 10⁻⁸.

New flying-wing runs record the SHA-256 of the resolved AVL command in provenance and comparison conditions. A symbolic link resolves to its target before hashing. With a launcher script, the digest identifies the launcher. For build comparisons, invoke the solver binary directly or archive the launched binary's digest separately. The audit displays both recorded digests. For a deliberate comparison between different builds, supply `--allow-avl-build-difference` with `--compare-to`. Both runs must contain identified digests. The hash of every input, the solver versions and all numerical and verdict checks still apply. Archived records without digests retain their original comparison conditions.

### Compact flight and CG workload

The [compact input directory](../tools/data/fw3-runtime/compact) contains a separate illustrative geometry derived from `docs/fw-bundle/fw-example`. Its elevon hinge moves 32 mm forward. The aft portion of each main-wing section receives a smooth profile displacement with maximum magnitude 0.006 chord, and the open fin starts with the matching tip profile. The input preserves the 12 and 18 m/s study speeds and the same flight requirements as the two A cases. It places the pack at x = 139 and 150 mm and the thrust point at z = 4 mm.

The solver uses the compact model's actual sections, mass, power, flight cases, diagnostics and CG search. This fixture supplies no manufacturing STEP bodies or installation-clearance results. Its timing covers the aerodynamic workload; A supplies the production CAD and hash-reading workload. The compact manifest SHA-256 is `b6db3d4541bcc8e87758f5350043d98b55bdc8727bea582e2e2a7a95b9a70f24` and the workbook SHA-256 is `f4854db82e78084c85cb2b638fbeb6005420da952a168bdfc7d6dcb6a6e3bcbd`.

```sh
cp -R tools/data/fw3-runtime/compact "$audit/designs/fw3-compact-fixture"
uv run --locked --extra cad --extra mcp python tools/benchmark_mvp.py \
  "$audit/designs" "$audit/catalog" fw3-compact-fixture fw-runtime-compact compact.jsonl --require-bounded-cg
```

### Aerodynamically limited CG ends

The [aerodynamic CG-end input directory](../tools/data/fw3-runtime/compact-aero-cg) is the compact fixture with the pack at x = 90 and 156 mm in its two mass cases. The geometry, intent and every other workbook cell are the compact inputs. The installed CG domain common to all mass levels widens from 132.7–134.4 mm to 120.8–135.9 mm aft of the root leading edge, which contains the whole range that W2, W3 and W5 allow. W3 launch trim sets the forward end of the recommended range and the W2 static-margin floor in fast powered flight sets the aft end, so `cg_interval` bisects both ends. The scan checks each station at the low, expected and high levels, and the low level launches at the lowest W7 stall estimate, so it needs the most trim. The requirement rows check the workbook pack cases at expected mass. The forward pack case lies outside the recommended range and leaves W2 open at 12.65% MAC power-off launch static margin. The workbook SHA-256 is `a5e21807b323e11ec667749db47e74c4197b29f8280d17852f67149a598f2419`. The candidate, sections, definition and intent files are identical to the compact fixture's.

```sh
cp -R tools/data/fw3-runtime/compact-aero-cg "$audit/designs/fw3-compact-aero-cg"
uv run --locked --extra cad --extra mcp python tools/benchmark_mvp.py \
  "$audit/designs" "$audit/catalog" fw3-compact-aero-cg fw-runtime-compact aero-cg.jsonl --require-aerodynamic-cg-ends
```

`--require-aerodynamic-cg-ends` includes the bounded-CG gate and also fails a run in which a physical limit sets either end of the range. The run's coverage records both end governors.

### Standalone CG and development screens

Use the locked environment with the `cad` and `mcp` extras, stock AVL 3.52, and an otherwise idle host. Keep the code and both input archives fixed during each run. Set `inputs` to the input directory containing the compact designs and their historical `catalog`. Set `b06` to the B06 input directory containing `designs/fw1-b/flying-wing-1` and its historical `data/catalog`. Use fresh output paths. The 18-CPU setting repeats the historical ceiling and allows a lower effective count when the host imposes one.

```sh
python tools/benchmark_fw_screen.py mcp "$b06/designs/fw1-b" "$b06/data/catalog" \
  flying-wing-1 b06 b06-cg.jsonl --suite b06 --cpu-limit 18
python tools/benchmark_fw_screen.py audit-b06 b06-cg.jsonl b06-cg-audit.json \
  --expected-avl-sha256 fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a
```

The driver runs three cold and three guarded requests by default. Each trial measures the stdio round trip after MCP initialization and preserves the reply and full saved record. It checks the 17 W2/W3 failure pairs in each request, guard behavior, exact input bindings across trials, native trim count and fresh W7 coverage. It reports AVL attempts beyond the 17 trim tasks, including retries, separately. Use `--expected-avl-sha256 fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` to check the historical Linux build. The benchmark reports a performance miss when work is incomplete or the round trip exceeds 60 seconds. An otherwise correct trial can exceed the timing goal.

The offline audit reads the original trials, independently checks their inputs, solver identity, publication and evidence, and writes a separate report with the source file digest. Use the executable digest of the stock build that produced the records. [Recorded outcomes](FW_SCREEN_RESULTS.md).

The archived compact and aerodynamic-end fixtures use full-format manifests. Run their guarded screen through the shared numerical core after a fresh full evaluation with automatic pitch cross-check. The verification uses all workbook cases and captures every original station's raw returned states in production search order, including returns from the serial fallback and supplementary work to complete the capture. The per-station report matches exact state identities and uses absolute tolerance `1e-12` and relative tolerance `1e-8` for the raw numerical evidence.

```sh
python tools/benchmark_fw_screen.py control "$inputs/designs" "$inputs/catalog" \
  compact fw-runtime-compact compact --cpu-limit 18
python tools/benchmark_fw_screen.py control "$inputs/designs" "$inputs/catalog" \
  compact-aero-cg fw-runtime-compact aero --cpu-limit 18
python tools/benchmark_mvp.py audit compact-verification.jsonl --compare-to compact-before.jsonl \
  --numeric-atol 1e-12 --allow-model-change --require-bounded-cg
python tools/benchmark_mvp.py audit aero-verification.jsonl --compare-to aero-before.jsonl \
  --numeric-atol 1e-12 --allow-model-change --require-aerodynamic-cg-ends
```

Use one historical evaluation per baseline file. The audit lists both model digests and requires identical AVL, cross-check and inputs. The `-stations.json` file retains the raw evidence. Grid indices in `-parity.json` refer to the original equally spaced stations. For example, the compact grid has five stations. Its evaluation can report more than five verified stations because the evaluator also checks the rounded CG endpoints and midpoint. Boundary refinements and rounded stations outside the original grid have a null grid index in the capture. The report counts original full-pass stations, false discards, unresolved points, extra candidates, and the top choice's full outcome. A full-pass station requires every production W2/W3/W5 row to pass. An original full-pass station may lie outside an endpoint rounded inward for reporting.

Generate the public positive control from the pinned compact geometry, workbook, intent and catalog. The synthetic light input preserves the compact aerodynamic geometry and spar length and centre used by its workbook. Its light spar and print-fit records are software test evidence, and its Converter files are checksum placeholders. CAD-dependent checks stay open.

```sh
python tools/build_fw_screen_light_fixture.py "$inputs/designs/compact" "$inputs/catalog" \
  "$inputs/designs/compact-light"
python tools/benchmark_fw_screen.py mcp "$inputs/designs" "$inputs/catalog" \
  compact-light fw-runtime-compact-light-fixture light-screen.jsonl --suite positive --repeats 1 --cpu-limit 18
python tools/benchmark_fw_screen.py control "$inputs/designs" "$inputs/catalog" \
  compact-light fw-runtime-compact-light-fixture light --public-screen light-screen.jsonl --cpu-limit 18
python tools/benchmark_fw_screen.py parity light-screen.jsonl light-verification.jsonl \
  light-stations.json light-parity-replay.json
```

The light verification recomputes W7, all trim cases, the full CG scan and the other flight-study requirements. A parity run accepts shared states only when the records use the same bound revision, solver and inputs. Add `--expect grid_blocked` to `control` or `parity` for a blocked fixture. A cold replay can produce diagnostic comparisons while its guarded match count stays zero.

For a development replay, the example selection obtains the warm forward powered cruise checks and the three warm W7 cases. The warm expected prerequisite is shared inside that follow-up. The driver times the initial request, listing, reads and selected investigation independently and retains their respective records.

```sh
python tools/benchmark_fw_screen.py mcp "$inputs/designs" "$inputs/catalog" \
  compact-light fw-runtime-compact-light-fixture development.jsonl --suite development --repeats 1 --cpu-limit 18 \
  --investigate tools/data/fw3-runtime/development-cruise-investigation.json
```
