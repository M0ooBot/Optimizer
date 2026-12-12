# MVP propulsion calibration

The Cobra charts report single-motor, static observations and calculate input power from the 14.8 V column and the listed current. Their notes describe a suitably sized LiPo and say actual voltage can vary with the battery. They give no separate measurement of loaded voltage at the ESC, the ESC setup, or ambient density. At the measured RPM and standard sea-level density, the uncorrected prop tables overpredict thrust by 3.6%, 17.9% and 3.2% in table order. The model with raw propeller torque overpredicts current by 5.4%, 11.4% and 2.3%.

The calibration treats the listed 14.8 V as loaded voltage at the ESC input. It divides the equivalent-circuit voltage, `rpm/Kv + I·R`, by that input voltage to fit a ratio for each motor. The ratio includes any bench ESC loss and applies with any propeller. Flight uses that ratio at the solved loaded pack voltage. When the bench ESC efficiency is explicitly declared, flight multiplies the fit by the flight ESC efficiency divided by the bench ESC efficiency. Pack energy uses the same input voltage and current as the thrust calculation. Where bench ESC loss is unknown, the motor power limit uses the estimated bench-side input power.

The ±3% voltage-ratio band assumes the source's 14.8 V reached the ESC. If 14.8 V describes nominal pack voltage and the bench actually ran at about 12.7 V under load, the fitted conversion ratio would be near 1. In that case the fit can absorb bench pack sag and applying flight sag separately can count some sag twice. This ambiguity lies outside the ±3% sensitivity.

Each propeller's fit scales thrust by measured/model thrust and torque by measured/model current above no-load at the measured RPM. The correction follows the propeller across motors and through the fitted speed range. A propeller without a static fit is labelled uncalibrated. Its expected correction is 1.0 and the study samples ±20% for thrust and torque individually. This covers the size of the largest static discrepancy among the three catalog fits.

The motor equation holds the catalog no-load current constant with voltage and speed. The charts give 0.53, 0.90 and 0.70 A at 10 V, respectively, with one voltage per motor. For the 2808/30 the sources disagree on the test voltage: Cobra Motors USA's page lists the same 0.53 A at 8 V. The catalog keeps the chart's 10 V, because the static point and the fitted voltage ratio come from the same chart. Scaling the 8 V reading in proportion to speed gives 0.66 A at 10 V, the entry's high value. The no-load current range samples uncertainty in that fixed term.

| Motor and propeller | Effective voltage V, expected [range] | Measured RPM [model range] | Measured current A [model range] | Measured thrust gf [model range] |
| --- | ---: | ---: | ---: | ---: |
| Cobra 2808/30 and APC 8x4E | 12.66 [12.28–13.04] | 11,485 [10,985–11,948] | 11.11 [9.87–12.42] | 857 [743–976] |
| Cobra 2814/16 and APC 9x6E | 12.63 [12.25–13.01] | 11,880 [11,349–12,371] | 26.63 [23.61–29.78] | 1,506 [1,303–1,718] |
| Cobra 2814/20 and APC 10x5E | 12.71 [12.33–13.09] | 9,708 [9,276–10,107] | 17.75 [15.75–19.84] | 1,353 [1,171–1,543] |

Expected-case errors round to 0.00% for all three metrics at each calibration point. The ranges span all combinations of the catalog's motor resistance and no-load current edges, ±3% effective voltage ratio and ±5% propeller correction ratios. These are study assumptions. A flight-path regression also reproduces all three points with the rated hardware, pack sag and a 5 W auxiliary load. It sets the open-circuit voltage so the measured current leaves 14.8 V at the ESC inputs.

The Cobra 2808/30 and 2814/20 charts have 9×6E rows outside the fit. At the listed RPMs, the transferred thrust correction changes the predictions from 1,324 to 1,123 gf and from 1,261 to 1,069 gf, against 1,144 and 1,096 gf measured. The corresponding corrected currents are 18.89 and 15.60 A against 17.39 and 14.79 A measured. These residuals illustrate the uncertainty in moving the fit between motors. The static observations establish no measured tolerance for forward flight. [2808/30 bench chart](https://innov8tivedesigns.com/images/specs/Cobra_2808-30_Specs.htm) · [2814/20 bench chart](https://innov8tivedesigns.com/downloads/Cobra_2814-20_Specs.htm)

## T-Motor MN2806 EVO KV650: effective resistance

The maker's static table tests the P12x4 and P13x4.4, and neither is in the catalog. A `static_test` needs its propeller's table, so this motor is fitted without one. The catalog's `resistance_ohm` is the effective resistance between the ESC input and the shaft, `(V - rpm / Kv) / I` at 100% throttle.

| Maker point | V, A, rpm | Input power | Effective resistance | Speed with 0.35 Ω at the measured V and I |
| --- | ---: | ---: | ---: | ---: |
| P12x4, 100% | 15.78, 13.95, 7,131 | 220 W | 0.345 Ω | 7,083 rpm (−0.7%) |
| P13x4.4, 100% | 15.75, 15.48, 6,679 | 244 W | 0.354 Ω | 6,716 rpm (+0.5%) |

The part-throttle rows check it independently of the duty cycle. Scaling each propeller's torque with speed squared from its 100% point gives the motor current, and 0.35 Ω then predicts the listed input power within 3.2% from 40% throttle up. Those rows imply 0.31 to 0.37 Ω, and about 0.33 Ω near 160 W, so 0.35 Ω errs slightly low on thrust there. The study range is 0.30 to 0.40 Ω. The maker's listed 0.201 Ω predicts 8 to 15% too little input power on the same rows and 12 to 14% too much speed at 100% throttle. These figures use the catalog's expected no-load current, 0.495 A. The maker's 0.45 A, the low value, gives 3.0%, 0.32 to 0.39 Ω and 9 to 15%.

The fit includes the bench ESC's loss. The entry therefore sets `effective_voltage_ratio` to 1 with no bench ESC efficiency, and the model doesn't apply the flight ESC's efficiency again. The power limit acts on the ESC input power, which is what the maker's table lists. No 10 in test exists, so thrust with the 10×6 rests on the UIUC table and this motor fit, with the uncalibrated ±20% propeller range.

## Reproduce

Reproduce the comparison and the unrounded errors from the repo root.

```sh
uv run python -c 'from pathlib import Path; from pprint import pprint; from planeopt.mvp_power import catalog_parts, static_test_report; pprint(static_test_report(catalog_parts(Path("data/catalog"))))'
```

The single 4S pack for the twin installation uses 14.8 V open circuit in the expected case and 16.8 V at the full-charge study edge. Loaded terminal voltage is solved with the combined ESC and auxiliary bus loads. The source data for the Skywalker V2 ESCs give their peak amplitudes. The catalog leaves peak durations unknown, so all three use continuous current for any segment until a duration is documented. The 4S Cobra motor power limits are rounded study estimates derived from published current ratings and nominal 4S voltage.

- Cobra bench data. [2808/30](https://innov8tivedesigns.com/images/specs/Cobra_2808-30_Specs.htm), [2814/16](https://innov8tivedesigns.com/images/specs/Cobra_2814-16_Specs.htm), [2814/20](https://innov8tivedesigns.com/downloads/Cobra_2814-20_Specs.htm)
- Hobbywing model numbers and peak ratings. [Skywalker V2 catalog](https://www.hobbywing.com/products/skywalker-v2), [Skywalker V2 manual](https://www.hobbywing.com/en/uploads/file/20250930/64b726be7a56c9f415385f77683cdc46.pdf)
- CNHL's product specifications confirm stock number 300704, the XT90 connector, 3000 mAh capacity, 4S, 70C continuous discharge and 323 g ±5 g. [CNHL 3000 mAh 4S 70C pack](https://chinahobbyline.com/collections/cnhl-lipo-batteries/products/cnhl-gplus-series-3000mah-14-8v-4s-70c-lipo-battery-with-xt90-plug)
