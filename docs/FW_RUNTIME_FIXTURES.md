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
