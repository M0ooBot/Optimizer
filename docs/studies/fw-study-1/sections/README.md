# Experiment 2 · Matched section sources

Both section sources retain the same inboard B19 diagnostic near the archived incidence when evaluated on the same local flow. The effective section angle exceeds the diagnostic peak window there, at about 2.6 N lift against 9.014 N weight. The coupled XFOIL solution moves the apparent crossing to a higher incidence with gaps in its native polar support. First section limit, global aircraft stall and W7 speed remain unresolved.

## B19 limiting region

Bare, neutral, uncut B19 used the frozen atmosphere and the original VSM settings, 32 panels per half-wing, 8 m/s and separate upward continuations. Both sources used the same 32 physical section contours, fitted once with eight Kulfan weights per side for the polar comparison. The common matrix has 109 angles and five crossflow Reynolds conditions per profile. The geometry, planform and solver settings stay fixed while the lookup source changes. This experiment's strip-centred lookup replaces the finer legacy span interpolator and uses 0.5° section sampling. Numerical equivalence of the grid is outside this result. [Frozen comparison protocol](PROTOCOL.md) · [Full section grid and signed attached Cl/Cd differences](b19-section-grid-comparison.json)

| Comparison at or near 6.25° body incidence | Result |
|---|---|
| Both sources on the same NeuralFoil flow | The provisional sampled maximum at 6.25° is at 82.5 mm for both sources. At 6°, the sampled leader is at 82.5 mm for NeuralFoil and 67.5 mm for XFOIL. The common-flow first sampled crossing is bracketed by 6.0° and 6.25°, with 2.494–2.600 N lift. |
| Local flow at the 82.5 mm strip | Re 44,643, effective section angle 24.188°, quarter-chord force direction 14.275°. NeuralFoil analysis confidence is 0.833. |
| Sampled maximum in the diagnostic and full windows | Both sources peak at an endpoint in both windows. The utilization at the critical point drops from 1.004 to 0.868 for NeuralFoil and from 1.005 to 0.828 for XFOIL when the window extends to 32°. The strongest strip with two supported lower neighbours lies near 52.5 mm and does not cross one by 7°. |
| Coupled XFOIL sensitivity with trial-filled cells | The first sampled crossing falls in the 7°–8° interval around 82.5 mm and 2.813–3.215 N. Exactly 56 and 60 of 64 strips in those states have final effective-angle raw support. The incomplete branch supplies a source sensitivity. |

Both coupled arms converge through 8°. XFOIL has complete final raw input coverage only at 0° and 1°. NeuralFoil has all 64 effective strips covered through 8° and at those states passes the separate 0.50 confidence screen. At 9° and 10°, 62 and 60 strips remain covered for NeuralFoil while the XFOIL Reynolds iteration misses its convergence criterion. The fitted section table can contain low Reynolds values below the original 35,000 floor, and the strip rows flag that case separately. None of the B19 section geometries has matching physical validation. W7 stays ineligible and W9 stays open under the uncut installation assumption. [Raw strip states and stencils](wing-strips.csv.gz) · [Coupled and common-state summaries](wing-results.json)

On 14 December 2026 the protocol clarified the actual VSM kernel usage. Polar coefficient magnitudes and the circulation loop use the effective 3/4-chord control-point angle. The quarter-chord angle sets the wind-force direction. The archived audit records the exact force-kernel effective angle and table Reynolds number. The native angle differs from the value recomputed with final circulation by at most 0.00000571° for NeuralFoil and 0.00000162° for XFOIL, without changing any strip's raw support. Adding the quarter-chord check as a conservative whole-state requirement also leaves the support and first-limit conclusions unchanged. In the near-limit XFOIL cases the trial-completion cells can still affect the continuation and the resulting flow. The whole-wing difference there is conditional on that implementation.

![B19 source comparison showing the lift envelope, two peak windows and spanwise confidence](b19-source-substitution.png)

## Attached and near-stall section comparisons

On the shared B19 flow at 4° there are 60 paired final sections. The mean XFOIL minus NeuralFoil Cd is +0.00023 with MAE 0.00030. At 6.25° there are 58 pairs, with signed Cd bias −0.00504 and MAE 0.00541. The broad disagreement includes a worst difference of 0.1514 Cd at that incidence. Treat those high-angle differences as model sensitivity. Use the attached Cd values, native failures and range limits in Study 2's profile-drag comparison. [All attempted point data, both model sources](polar-points.csv.gz) · [B19 XFOIL native polar attempts and logs](b19-xfoil-raw.tar.gz)

The physical MH45 controls compare both sources on the same smooth fit of the measured C. Fox section, at the exact Reynolds numbers of four lift and nine drag blocks. All four ascending attached blocks have five paired measurements and meet the 0.05 Cl MAE study target in both models. MAE ranges from 0.0147 to 0.0472 for NeuralFoil and 0.0123 to 0.0393 for XFOIL. Both models miss the ascending peak-angle target at Re 203,700 by 2.58° and 2.08° respectively, even though their peak lift error there is within 10%. At Re 61,400 the two return peaks overpredict measured Cl by 18.7% and 14.9%. Return lift at Re 203,700 and 304,900 has no XFOIL points paired with observations because the native return passes produced empty polars. The 0.50 NeuralFoil sensitivity screen removed six shared high-angle lift points and did not change attached cases, qualified peaks or matched drag scores. The raw values and qualification are both preserved. [MH45 physical geometry and aft sensitivity](../mh45/README.md) · [Matched observations, wake traverses and support](mh45-physical-points.csv) · [Per-block errors, directions and peak bounds](mh45-physical-scores.json) · [MH45 source and facility uncertainty](../../fw3-issue-28/sections/mh45-provenance.json)

Both models have drag lifted from a contiguous, increasing-lift branch from zero for 28 of 40 eligible measured drag rows. Their aggregate mean bias and MAE at matched Cl are −0.00108 and 0.00182 for NeuralFoil, and −0.00113 and 0.00162 for XFOIL. Only five of nine drag blocks clear the 80% common coverage requirement. In particular the 302,600 block has four of eight eligible points. Small MAE on the retained subset does not restore the missing interval. Wake-to-wake scatter, section fit uncertainty and the shared XFOIL training lineage limit the physical inference. [Native MH45 lift paths](mh45-lift-xfoil-raw.tar.gz) · [Native MH45 drag runs](mh45-drag-xfoil-raw.tar.gz)

![Common-contour MH45 lift by direction and wake-averaged drag at the shared lift samples](mh45-matched-contour.png)

## Reproduction and timing

Use the original upstream XFOIL 6.99 binary and its [build script](../../../../tools/aero29/sections/build-xfoil.sh). The replay used SHA-256 `28cb7ffa81ba30fe372d6f6a83f35a0c95df0b9ea119d4ba22d55d5f4da042bd`, ELF build ID `fd2b8c54cf9951e6a35b35f00806d6b54b14903d`, built with GCC/GFortran 16 and the original switches. WSL Python 3.12.14 used AeroSandbox 4.2.10, NeuralFoil 0.3.3, NumPy 2.4.6, SciPy 1.18.0, Numba 0.66.0 and VSM commit a2a91cb02c05cef4c0201dfe2a666eba8e941f0f. Run from the checkout root. Use fresh output paths for numerical replays. Cold and warm refer to separate launches with no cached polar load, and with previously compiled VSM kernels on the warm wing pass. Mathematical thread counts are limited to one.

```bash
export PYTHONPATH="src:.:${vsm_checkout}/src"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1 MPLBACKEND=Agg
python -m tools.fw_study_1.sections.run_polars --xfoil "$xfoil" --out "$polars" --workers 8
python -m tools.fw_study_1.sections.compare_wing "$polars" --out "$wing"
python -m tools.fw_study_1.sections.score_mh45 "$polars" --out "$results"
python -m tools.fw_study_1.sections.publish --polars "$polars" --wing "$wing" --out "$results"
python -m pytest -q -p no:cacheprovider tools/fw_study_1/sections/test_sections.py
```

The post-gate first and warm polar matrices include preparation and native archives in 110.5 and 112.3 s, with about 499 and 487 MB aggregate sampled RSS. Their point CSVs are byte-identical. Of 17,600 requested B19 points per source including the separate zero entries, XFOIL supports 16,629 and NeuralFoil returns 17,600 finite samples. The native reader recovers 232 XFOIL samples proven stored in timed-out console passes. The first coupled wing replay took 13.8 s from module start and about 396 MB RSS. The warm replay took 11.4 s and about 367 MB. The final qualified reduction repeated the matched solves and recorded 11.6 s and about 368 MB. The original section matrix run from before the geometry gate is separately recorded and was not used for this evaluation. [Polar build and setup](polar-run.json) · [Per-pass statuses and timings](polar-solves.json) · [Warm polar timing](warm-polar-run.json) · [Warm wing timing](warm-wing-timing.json) · [Pre-amendment record](PRE-AMENDMENT.md)
