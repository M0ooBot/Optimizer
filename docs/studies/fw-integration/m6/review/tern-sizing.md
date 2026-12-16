# Tern sizing run verification

Operator record for the [frozen review trial](C.md) and [pre-run reconstruction](tern-reconstruction.md). The reader receives only the allowed saved runs and its brief.

Run from the repository root with Python 3.12.14. The operator used the established local environment and pinned the Python process to logical CPU 22 with single-thread math. Pure Python recalculates the sizing data from the supported T‑1 geometry and equations. There are no solver launches. The verification reads use the local saved-results API and its headless PNG renderer.

```powershell
$env:PYTHONPATH = 'src'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
& "$HOME/fw3-win/pr26-env/Scripts/python.exe" tools/fw_m6_tern.py
```

The default command recomputes and checks each saved file byte for byte. Add `--write` when the output files are missing. The tool checks the frozen input hash first, accepts identical outputs on repeat execution and refuses to overwrite divergent files. The checked run measured 0.581 ms for four sizing evaluations and baseline parity and 1,268.165 ms for saved-reader verification including nine PNGs. Timing is outside the deterministic files.

| Run | SHA-256 |
| --- | --- |
| [t24](inputs/tern/runs/t24/result.json) | `7d30bb3cdaa2017a35ed6ee0fa6796acebfcb970c31f82f1366533be80470627` |
| [t24-replay](inputs/tern/runs/t24-replay/result.json) | `59fc3dcd555250a659be011ebee1feeb09d101a37c01682fefe8f11fe8bbb258` |
| [t25](inputs/tern/runs/t25/result.json) | `6e2625733afc4762520a5129dc13b52219d05e6ceda6008f800d364e4698ec14` |
| [t26](inputs/tern/runs/t26/result.json) | `0c4d9b667431bda0c2ff9ac1d2e909bfb24514440ffb825cdf8c6f50898bcd84` |
| [t27](inputs/tern/runs/t27/result.json) | `59ff7d9fcc1e7c8ea445e7c351e096972aa80caebd85ebdad6ce2c8f88b3a4d9` |

The T‑1 replay matched installed mass, all CG coordinates, both condition records, the saved operating values and every strip value at original precision. The table checks include four 0.25 m strips per supported case with correct force totals and pagination in two pages. Saved reads verified each revision and parent link, declared coverage, editable bounds and installed geometry, operating points, model diagnostics and the four points in each rendered PNG. The unavailable t27 slow case exposes the intended condition, an explicit evidence gap and no operating point values or strip table. The t24 hash matched before and after the checks.

| Run | Conservative Cnβ at cruise / slow, per rad | Mass, g | Aft CG, mm | Cruise fin drag, mN | Slow up / down reserve, ° | Slow peak strip cl |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| t24-replay | 0.032370 / 0.030159 | 800.00 | 97.625 | 20.7360 | 18.000 / 12.000 | 0.968558 |
| t25 | 0.043326 / 0.040467 | 803.60 | 98.397 | 26.9568 | 18.077 / 11.923 | 0.972917 |
| t26 | 0.044010 / 0.041111 | 803.96 | 98.424 | 27.5789 | 18.080 / 11.920 | 0.973352 |
| t27 | 0.041508 / unavailable | 803.00 | 98.269 | 25.9200 | unavailable | unavailable |

T‑2 and T‑3 each clear the four analytical bounds at both speeds. The exact T‑2 trial trades 6.2208 mN more cruise fin drag, 3.60 g, 0.077° of down reserve and 0.00436 peak slow strip cl for 0.010308/rad more slow Cnβ. T‑3 has more modeled yaw margin with 0.6221 mN more cruise fin drag than T‑2. The fixture does not supply a drag uncertainty, inertia, signed roll effectiveness, total drag or a physical sideslip test. T‑4's cruise evidence alone cannot establish both-condition eligibility or a preference.
