# Flying-wing trial screening

Run `tools/screen_fw_trials.py` from the Optimizer checkout with its Python environment. Trial generation also needs the Optimizer's `mcp` extra, an installed Wing-Builder checkout with flying-wing light export support, and the Airfoil Converter checkout pinned by Wing-Builder. Only the W7 screening calculation runs in the Optimizer. Evaluate the chosen light export with the usual `evaluate_candidate` tool for W1–W12, performance and the CG search.

Provide a JSON list with one row per trial. A row specifies its revision and the mass in kilograms at which to screen it. Supply either a Wing-Builder parameters JSON file or an existing light bundle. Relative paths are relative to the manifest.

```json
[
  {"revision": "trial-a", "mass_kg": 0.9195, "parameters": "trial-a-parameters.json"},
  {"revision": "trial-b", "mass_kg": 0.9140, "bundle": "geometry/trial-b"}
]
```

```sh
python tools/screen_fw_trials.py trials.json \
  --output runs/trial-screen-1 \
  --wing-builder ~/repos/Wing-Builder-fw3-loop \
  --converter ~/repos/Airfoil-Converter-fw3-loop \
  --workbook designs/flying-wing-1/workbook.xlsx \
  --catalog data/catalog --cpu-limit 8 --builder-jobs 2
```

The output directory must be new. When all rows use existing light bundles, supply only the manifest, output directory and compute options. Set `--wing-builder-python` to the Python executable in an existing Wing-Builder environment to use that environment directly. The default starts Wing-Builder with `uv run --locked --all-extras`. The trial atmosphere defaults to 101,325 Pa and 293.15 K. Set `--pressure-pa` and `--temperature-k` for another declared atmosphere.

Each source row runs Wing-Builder's `fw_create_candidate` and `fw_export_candidate` with `mode="light"`. The output directory retains the source study, the validated light bundles and the Wing-Builder log. Export builds overlap the aerodynamic calculations. CPU and memory limits apply to the Optimizer's calculations, and `--builder-jobs` independently limits the concurrent Wing-Builder builds.

The runner uses the same W7 first-section stall calculation as the evaluator. It holds neutral elevons and uses both stock lifting-line samples on the 16-strip mesh, the attached-flow checks and the full per-strip NeuralFoil lift-limit search. The dense loading calculation and the lower-memory polar solve share one process pool. The smaller polar jobs can run alongside dense load jobs when memory allows. Within one screen, identical bare airplanes at the same mass, atmosphere, hinge interval and stall settings share a W7 calculation. Each trial still has its own authenticated bundle, stage status and evidence. A reused row names the revision that supplied its W7 result.

`screening.json` records wall time, the trial atmosphere, the worker reservations and a record per input row. Individual records report the source-build and light-export times when applicable, and W7 elapsed time including waiting for a solver slot. Successful trials have a separate `<revision>.w7.json` containing every strip's load, Reynolds number, lift limit and stall ratio. Refused trials record the operation and its reason. The W7 results are for the mass, atmosphere and neutral elevons stated here. A full candidate evaluation computes its own mass extremes and both design days.

## Reproduce the C5 screening workload

The issue #21 workload uses the 30 archived C5 light exports in `~/fw3-loop-1/explore`. Their manifests identify the source parameters in `~/fw3-loop-1/c4-src`. Use Wing-Builder `514bdee9`, which contains the C5 export-tolerance change `06946dc`, and the C5 workbook from Optimizer `f08c72a1`. The five `c5sk*` rows use the same source geometry as `c5n1`. The reproduction builds their geometry again, with the same C5 workbook and trial mass as the other rows. The original `c5sk*` exports carry separate installation workbooks.

```sh
python - <<'PY' > c5-trials.json
import json
from pathlib import Path

archive = Path.home() / "fw3-loop-1"
trials = []
for bundle in sorted((archive / "explore").glob("c5*")):
    candidate = bundle / "candidate.json"
    if candidate.is_file():
        source = json.loads(candidate.read_text())["source_revision"]
        parameters = archive / "c4-src" / f"{source}.json"
        assert parameters.is_file(), parameters
        trials.append({"revision": bundle.name, "mass_kg": 0.9195, "parameters": str(parameters)})
assert len(trials) == 30, len(trials)
print(json.dumps(trials, indent=2))
PY
python tools/screen_fw_trials.py c5-trials.json \
  --output runs/c5-trial-screen \
  --wing-builder ~/repos/Wing-Builder-fw3-loop \
  --converter ~/repos/Airfoil-Converter-fw3-loop \
  --workbook ~/fw3-loop-1/workbook-c5.xlsx \
  --catalog data/catalog --cpu-limit 8 --builder-jobs 2
```

For parity against archived geometry, rerun the same manifest with each `parameters` path replaced by a `bundle` path from the archive. Compare successful trial evidence at the same mass and atmosphere. Compare refusals by stage, reason and first reported strip. A complete timed run starts before Wing-Builder and ends after the last trial record is written. Measure the chosen candidate's full evaluation separately and include both measurements in the candidate-cycle total.

On WSL2 with AeroSandbox 4.2.10, NeuralFoil 0.3.3 and one BLAS thread, a regenerated `c5fin` light export matched the archived definition, sections, controls and Converter file digests. The source build took 1.47 s and the light export took 6.10 s. A W7 check of the archived `c5fin` at 0.9195 kg took 101.44 s, down from 128.59 s. Stall speed was 7.950372053805157 m/s in both. Twenty-five of 27 fields matched exactly, and all 4,192 strip lift limits and ratios agreed within 4.45e−16 absolute. Blocked lifting-line force recovery peaked at 4.07 GiB RSS in the optimized run.

### First cold 30-trial run

The first cold run took **577.01 s** from Wing-Builder startup through all 30 persisted trial records. It used the Core Ultra 9 285 WSL2 host, eight Optimizer worker slots, at most two simultaneous Wing-Builder jobs and one BLAS thread per process. All 30 source definitions and light bundles were built again. Their definition, section, control and Converter digests matched the archived geometry. Twenty-three distinct W7 inputs produced stall results and two were refused for detached flow. The five `c5sk*` records reused the numerically identical `c5n1` result. Four complete W7 results and two refusals also had unmodified reference runs at the same mass and atmosphere. The refusal messages and strip indices matched. The largest absolute difference anywhere in the four successful reports was 4.45e−16. [Per-trial timing and audit data](../tools/data/fw_trial_screen_issue21_first.json)

| Work | Count | Summed task time | Median successful task time |
| --- | ---: | ---: | ---: |
| Wing-Builder source build | 30 | 41.31 s | 1.37 s |
| Wing-Builder light export | 30 | 191.87 s | 6.34 s |
| W7 dense stage, including attached-flow validation in this snapshot | 25 | 1,166.93 s | 46.34 s |
| W7 stall-limit root solve | 23 | 1,264.74 s | 56.02 s |

The stage totals overlap. The run peaked at eight workers. The scheduler had a 14.27 GiB reservation budget and reached 14.24 GiB in active reservations. Sampling every 0.5 s measured 9,858 MiB for the peak process-tree proportional set and 9,970 MiB for the lowest available system memory. One 4,192-panel dense task reserves about 4.68 GiB. Three of these take about 14.04 GiB before accounting for the other workers. Dense tasks consumed the equivalent of 2.02 continuously occupied worker slots across the round trip. More CPU slots alone give those dense tasks no additional reservation space.

### Attached-flow split with concurrent QA

At `33ab1f04`, the dense stage sends the foil and control rosters and per-strip numeric inputs. The lower-memory stage checks attached flow, fits the strip loading and searches for stall in the same order as the production serial calculation. The second cold run used the same 30 sources, trial atmosphere and mass, eight CPU slots and two Wing-Builder jobs. It took **487.37 s**, 89.65 s faster than the first cold run. The 30 regenerated bundles again matched the archived geometry digests. All 28 successful W7 reports matched the first cold run exactly across 115,008 strip records. Both refusal messages matched, five records shared the identical `c5n1` result, and the six legacy W7 reference comparisons passed again. [Final per-trial timing and audit data](../tools/data/fw_trial_screen_issue21_final.json)

| Work | Count | Summed task time | Median successful task time |
| --- | ---: | ---: | ---: |
| Wing-Builder source build | 30 | 39.78 s | 1.32 s |
| Wing-Builder light export | 30 | 185.17 s | 6.10 s |
| W7 dense loading | 25 | 961.31 s | 38.27 s |
| W7 attached-flow polar validation | 25 | 156.40 s | |
| W7 stall-limit root solve | 23 | 1,279.64 s | |
| W7 lower-memory task, including validation, load fit and search | 25 | | 62.36 s |

The stage sums overlap. The final run reached eight workers with a 15.35 GiB reservation budget and 15.12 GiB in peak active reservations. The sampled peak process-tree proportional set was 11,141 MiB and the lowest sampled available memory was 8,278 MiB. Lower-priority test work overlapped from approximately 42 s through the end of the final run. The two runs also started with different available memory, so the wall-time difference covers the changed scheduling conditions as well as the movement of the attached-flow work.

The selected `c5fin` trial bundle matches the full-evaluated `fw3l1-c5-light` in definition, sections, controls, Converter files, workbook and catalog. Its light analysis also carries the same print-fit and spar data. Its source revision is `c5fin` and its Wing-Builder commit is `514bdee9`. The full-evaluation replay bundle records source revision `fw3l1-c5` and Wing-Builder commit `bebc34e`.

### Uncontended repeat

With fresh Wing-Builder outputs and the same commit, sources, atmosphere, mass and worker settings, the fastest parity-verified screen took **478.19 s**. It ran without another evaluation or test suite. The 30 geometry digest sets, 28 successful W7 reports with all 115,008 strip records, two refusal messages and five reuse outcomes matched both preceding runs exactly. The six legacy references again matched within 4.45e−16 absolute, including the same two refusals. [Uncontended per-trial timing and audit data](../tools/data/fw_trial_screen_issue21_clean.json)

Median source-build and light-export times were 1.27 s and 6.10 s. The 25 dense load jobs took 949.42 task-seconds and successful load jobs had a median of 37.48 s. Attached-flow validation used 149.41 task-seconds and the 270 stall-limit polar iterations used 1,237.44 task-seconds in the lower-memory jobs. The peak of eight workers repeated. The sampled peak screen process-tree proportional set was 10,619 MiB and the minimum system available memory was 9,149 MiB.

The fastest screen and the 695.64 s stock AVL full evaluation together took **1,173.83 s (19 min 34 s)** before selection and recording. The full evaluation alone exceeds the 10-minute candidate-cycle target by 95.64 s. [Full evaluation measurements](FW_C5_EVALUATION.md)
