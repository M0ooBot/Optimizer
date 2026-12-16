# B06 washout withdrawal replay

**Withdraw the preference for the +1° washout proposal.** In the matched stock-direct model, the edit shifted load inward in the published regional summaries, increased the governing absolute pitch command, and worsened high-pitch travel in both roll directions. Five supported W3 settings crossed from marginal to fail. These results withdraw preference for this edit under its advance rules. Physical aircraft preference, CAD, stall, release and flight decisions remain open.

## Matched evidence

The [independent raw strip replay](strips.md) reproduced all four regional changes below using the eight stock cruise points. It checks the original signed loads, fixed span boundaries and native attempt identities separately from the compact comparison.

The proposal froze a symmetric outer-panel washout change from 2.5° to 3.5° with the original 452 mm panel half-span, 239/148 mm chords and 200 mm sweep. The public export definitions preserve the pinned Wing Builder version, fixed inboard incidence, profiles, hinge limits, fin parameters and installation inputs. The sampled main-wing section at the actual moving fin joint shifts from 466.092 to 465.189 mm and its incidence from −1.74829° to −2.44062°. That section is at the coupled fin joint. The proposal's separate reconstruction receipt records the prescribed −1° change at the nominal panel tip. Recomputed expected mass is 0.81464151 → 0.81356092 kg. Forward and aft CG x shift 0.23824580 → 0.23800523 m and 0.24650403 → 0.24627444 m at the fixed battery stations.

Each receipt has 159 case entries, with 136 direct, 18 excluded and five unresolved. The reconstructed mission covers the 8 and 10 m/s launch roles, 12 m/s cruise, 16 m/s fast cases, signed roll and the diagnostic declarations. Of 155 mission roles, 138 have the same battery station, mode, speed, atmosphere and condition role. The 17 rebuilt CG grid stations move and are withheld from numerical pairing. Four high-mass launch settings remain unresolved in both arms. The 8 m/s VSM diagnostic has seven of nine supported samples and an unresolved peak. Both full-plane Flow5 diagnostics are excluded for unqualified geometry.

| Fixed condition | Absolute trim pitch, before → after | Reported outer share change |
| --- | ---: | ---: |
| Warm expected forward cruise OFF | 10.84749° → 11.50114° | −0.51963 percentage points |
| Warm expected forward cruise LEVEL | 10.57213° → 11.21933° | −0.52397 percentage points |
| Warm expected aft cruise OFF | 13.27933° → 13.93246° | −0.53613 percentage points |
| Warm expected aft cruise LEVEL | 12.96496° → 13.61080° | −0.54043 percentage points |

The published load fractions use the same physical main-wing outer region on each side, 0.279114–0.465189 m from the centreline, with fins excluded. The compact replay checks the matched supported roles, common span boundary and the reported ratios and deltas. The two client archives omit raw strip arrays. This replay therefore establishes the reported modeled direction and arithmetic, with separate raw strip verification and physical uncertainty outside its scope. The two OFF numbers above are from the exact client and regional JSON. M7 corrected the two transcription errors in its narrative table in commit `574816e4221269270cd0eb2a197f419d67c89dce`.

## Controlling results

- **Pitch.** Warm expected 8 m/s initial launch OFF governs supported W3 in both arms and worsens from 18.28510° to 18.84085°. The 0.55575° change exceeds the registered M8 numerical comparison ceiling of 0.25°. The ±2° modeled pitch band still applies. The design-high initial LEVEL row is unresolved in both arms and cannot displace the supported governor.
- **W3 verdicts.** The allowable trim is one third of 20°, with the ±2° model band, so the fail boundary is above 8.66667°. The five fixed roles below are supported in both arms and cross that model boundary. The separately unresolved design-high initial LEVEL row loses its prior conditional W3 assessment, which is recorded as a coverage change.
- **Common travel.** Qualified W4 common travel is unresolved in both arms. The independently rebuilt diagnostic cap is 0° both times. At the same governing warm 8 m/s initial OFF case, the local pre-differential travel margin worsens from −0.28510° to −0.84085°.
- **Signed travel.** At both speeds and both signs, the same low-pitch OFF settings govern overall. Equivalent deficits remain approximately −6.97° at 8 m/s and −6.87° at 10 m/s. Improvements of 0.00610° and 0.00788° are below the 0.25° numerical ceiling. At the **8 m/s high-pitch OFF** edge, both signed intervals were already empty and their widths worsen from −0.57020° to −1.68170°. Both high-edge LEVEL intervals become empty and lose native probes, so the interval width has a different meaning from the former failed-bracket margin. Among the surviving native high-edge probe rows, the governor changes in each sign from initial LEVEL to initial STEADY.
- **Other tradeoffs.** The largest compact matched power rise is 2.465% at warm high-mass fast LEVEL. The largest adverse compact stability movements are below the registered public M8 numerical comparison ceilings. W6 and W12 still fail with the same controlling case IDs. Neither stock-direct model provides calibrated physical significance for the power or stability deltas.
- **Installation.** Both model receipts preserve an uncut centreline installation with motor x = 368.7 mm and thrust point and disc x = 401 mm. The same modeled motor interference and cutout requirement apply. W9 stays open pending actual motor and disc cutouts and CAD clearance, including 15 mm at the disc.

| Supported W3 role | Before → after |
| --- | ---: |
| `warm-expected.launch.established.full` | 8.36193° → 9.04590° |
| `warm-low.fast.level` | 8.51429° → 9.19449° |
| `design-expected.launch.initial.full` | 8.32574° → 9.01051° |
| `design-low.fast.off` | 8.39099° → 9.07822° |
| `design-low.fast.level` | 8.24531° → 8.92753° |

The signed high-pitch deterioration and supported W3 verdict crossings independently meet the proposal's withdrawal conditions. Had the captures only lacked admissible evidence for a material improvement, the result would have been inconclusive and preference would have been withheld.

## Reproduce

Run these commands from the Optimizer worktree with Windows Python, PyYAML and pytest available.

```powershell
python -B docs/studies/fw-integration/m8/edit/replay.py
python -B -m pytest --noconftest -q docs/studies/fw-integration/m8/edit/test_replay.py
```

The replay reads the Git objects directly and verifies the archives and embedded receipt digests. It has no service, solver, or private inputs. The pin list in [replay.py](replay.py) contains the proposal at `eb60101e60a0ce74956dbdd58384872d18658292`, the B06 client at `520b0b207083d9a58d11a3d367a76e414faa0ad7`, the B06m7 client at `7c749c45889b8b9ba6078636abdf5b85cf735f79`, the edited geometry and reconstruction at `2ec5d6f5888b60f55eaadbdcb139613d09432fd6`, and the reported regional data at `22420cd2311bcda69c463e0ed33a4ccd640bd5e7`. This is a public development check under the predeclared M7 edit rules and has no bearing on blind qualification.
