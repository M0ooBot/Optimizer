# What `CLAF` 1 changes in our flying-wing verdicts

25 December 2026 · Issue #32 · B06 and B19 under both settings · Limits, bands, design files and recommended CGs unchanged

**No W1 to W12 verdict flips on either wing. But `CLAF` 1 makes both look about 2.3 points of chord more stable, and no CG passes W2 and W3 under both settings.** On B19's cruise CG screen, five of nine stations that were unresolved now pass. If `CLAF` 1 is wrong, that is the unsafe direction.

The evaluator now writes `CLAF` 1 on every AVL section of every aircraft. `PLANEOPT_AVL_CLAF=thickness` restores AeroSandbox's `1 + 0.77 t/c`. [Setting](../../MVP_USAGE.md#section-lift-slope-in-avl) · [Why](../fw-flow5-pitch/README.md) · [Tunnel check](../tailed-tunnel/README.md)

## Verdicts

Old is the thickness rule, new is `CLAF` 1. Each value is the evaluator's governing case, and the limits are those archived with each wing.

| | Limit | B06 old | B06 new | Verdict | B19 old | B19 new | Verdict |
|---|---|---:|---:|---|---:|---:|---|
| W2 static margin | 4 to 15%, ±3 | −12.0% | −9.7% | fails, both | +3.7% | +6.0% | open, both |
| W3 trim elevon | ±6.67°, ±2 | +13.3° | +10.9° | fails, both | +7.7° | +5.1° | open, both |
| W4 full roll command | within ±20° | 4.7° | 7.1° | passes, both | 10.3° | 12.9° | passes, both |
| W5 roll margin at helix 0.07 | ≥ 0° | −2.15° | −0.08° | fails, both | +2.82° | +5.10° | passes, both |
| W6 yaw stability Cnβ | ≥ 0.040 | 0.0124 | 0.0120 | fails, both | 0.0238 | 0.0231 | fails, both |
| W6 roll due to sideslip Clβ | < 0 | −0.155 | −0.145 | met, both | −0.162 | −0.151 | met, both |
| W12 Dutch roll damping | ≥ 0.080 | −0.002 | −0.003 | fails, both | 0.037 | 0.037 | fails, both |
| W11 endurance | ≥ 480 s | 2,630 s | 2,710 s | passes, both | 2,880 s | 3,000 s | passes, both |

- **W1, W7 to W10 do not change.** They come from geometry, the lifting line and the power model. The climb screen in W10 uses AVL and passes under both.
- **Individual cases do move.** On B19, 8 of the 16 W2 cases and 8 of the 16 W3 cases go from open to pass. On B06, 8 of the 16 W3 cases go from fail to open.
- W6 also fails under the present 0.025 minimum, on both wings and both settings.

Forward CG, 12 m/s cruise, warm day, power off:

| | B06 old | B06 new | B19 old | B19 new |
|---|---:|---:|---:|---:|
| Static margin | −8.4% | −6.1% | 5.4% | 7.7% |
| Trim elevon | +10.8° | +8.3° | +4.9° | +1.1° |
| Trim incidence | 2.3° | 3.3° | 5.9° | 7.0° |

The opt-in routine engine, which adds profile-drag moments, was run on B06 only. W2, W6 and W12 fail in every case under both settings.

## CG that passes under both settings

**With the model bands, none, on either wing.** Millimetres aft of the root leading edge, for W2 and W3 with power off, at every speed, day and mass the CG search uses:

| | B06 | B19 |
|---|---:|---:|
| Old setting | 193.2 to 199.2 | none |
| New setting | 203.2 to 205.0 | 296.7 to 302.7 |
| **Both, with bands** | **none** | **none** |
| Both, ignoring the bands | 198.3 to 206.6 | 291.7 to 299.6 |
| Where the battery can put the CG | 238.9 to 246.2 | 306.5 to 309.9 |

- The evaluator's search also requires these cases with power on, and W5. More conditions can only shrink a range, so "none" stands without them. The ranges that do exist are upper bounds.
- **With the bands, every range is forward of where the battery can put the CG.** Neither wing has an allowed CG today under either setting. Without the bands, B19's range under `CLAF` 1 alone reaches the last station solved, 306 mm, so it may overlap the battery's travel.
- The ranges miss each other because `CLAF` 1 also trims with 1.7° to 4.9° more up elevon. That moves the forward limit aft as well as the aft limit.
- "Ignoring the bands" is there to show the gap comes from the bands. It is not a recommended CG.

## How far to trust the pair

- **The old setting reproduces the archives exactly.** The B06 evaluation matches the archived one in all 180,681 saved values of its requirements and flight evidence. All 29 results and nine CG stations of B19's archived screen match. The routine matches the 24 archived B06 cruise cases. B19's deck has the archived SHA-256.
- Both settings used the same code, AVL 3.52 executable, 12-panel mesh, cases and limits.
- **`CLAF` 1 is not validated at our Reynolds numbers.** The supporting tunnel tests are at 1.5 to 3 million. On the one low-speed tunnel wing it gave no overall gain.
- **Absolute pitching moment and trim are not shown to be better.** The evidence is for the moment slope. Do not treat the new trim elevons as settled.
- **Aircraft with a tail:** static margin and trim come from the lifting-line model, so only their AVL roll and yaw checks change. Those verdicts were not rerun here.

## Not run

- **The present FW v1 design.** `designs/flying-wing-1` holds a workbook and an intent but no exported geometry, and we found none elsewhere in the repository.
- The full CG search, about 18 CPU hours per run on B06. The sweep above replaces it.
- The routine engine on B19, for time.

## Replay

Stage the inputs with `python -B -m tools.fw_successor_fixtures ARCHIVE`, and take the AVL executable from `docs/studies/fw-integration/m2/avl-evidence.tar.gz`. Put each wing's `designs` and `catalog` under `ROOTS/<wing>`. The routine needs a Python with `os.pidfd_open`.

```sh
S=docs/studies/claf-default; W=ROOTS/b19
for CLAF in 1 thickness; do
  .venv/bin/python $S/evaluate.py $CLAF $W/designs $W/catalog AVL b19 OUT/b19-evaluate-$CLAF.json
  .venv/bin/python $S/run.py $CLAF $W/designs $W/catalog AVL SCREEN.json OUT/b19-screen-$CLAF.json
done
.venv/bin/python $S/cg.py $W/designs $W/catalog AVL b19 OUT/b19-evaluate-1.json NEW.csv 285 292 299 306
.venv/bin/python $S/compare.py OUT ROOTS ARCHIVE
```

`SCREEN.json` is a `screen_design` request for `flying-wing-1`, revision `b19`. The routine uses [this request](../fw-integration/m7/workflow/requests/b06-screen.json). B06's sweep used 185, 195, 205, 225 and 246 mm. [All numbers](results.json) · CG sweeps for [B06](b06-cg.csv) and [B19](b19-cg.csv)

On a busy machine a B19 state can pass AVL's 60 s limit and stop the run. These runs raised that limit, which does not affect results.
