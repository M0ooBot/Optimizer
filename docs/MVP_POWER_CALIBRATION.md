# MVP propulsion calibration

The Cobra bench rows are single-motor, static observations. The source calls 14.8 V the input voltage and computes input watts from it and the reported current. It gives no separate loaded winding voltage, ESC settings or ambient density. At the measured RPM and standard sea-level density, the uncalibrated model overpredicts thrust by 3.6%, 17.9% and 3.2% in table order. It overpredicts current by 5.4%, 11.4% and 2.3%.

The calibration reproduces these rows with an ideal bench supply at the listed 14.8 V. It maps physical input voltage to the effective voltage in the motor equation using `rpm/Kv + I·R` at the observed point and expected resistance. At the measured RPM it scales propeller torque by the ratio of measured to predicted current above no-load, and thrust by the ratio of measured to predicted thrust. The effective voltage ratio applies to that motor with any catalog propeller. The propeller corrections apply to the measured motor and propeller pair across the modeled speed range. Separate ESC efficiency and the shared pack's internal resistance apply in flight. The model charges the power implied by the calibrated external motor input voltage against the pack.

| Motor and propeller | Effective voltage V, expected [range] | Measured RPM [model range] | Measured current A [model range] | Measured thrust gf [model range] |
| --- | ---: | ---: | ---: | ---: |
| Cobra 2808/30 and APC 8x4E | 12.66 [12.28–13.04] | 11,485 [10,985–11,948] | 11.11 [9.87–12.42] | 857 [743–976] |
| Cobra 2814/16 and APC 9x6E | 12.63 [12.25–13.01] | 11,880 [11,349–12,371] | 26.63 [23.61–29.78] | 1,506 [1,303–1,718] |
| Cobra 2814/20 and APC 10x5E | 12.71 [12.33–13.09] | 9,708 [9,276–10,107] | 17.75 [15.75–19.84] | 1,353 [1,171–1,543] |

Expected-case errors round to 0.00% for all three metrics at each calibration point. The ranges span all combinations of the catalog's motor resistance and no-load current edges, ±3% effective voltage ratio and ±5% propeller correction ratios. These percentages are study assumptions. The static observations constrain the fit at those three pairings and establish no measured tolerance for forward flight.

Reproduce the comparison and the unrounded errors from the repo root.

```sh
uv run python -c 'from pathlib import Path; from pprint import pprint; from planeopt.mvp_power import catalog_parts, static_test_report; pprint(static_test_report(catalog_parts(Path("data/catalog"))))'
```

The single 4S pack for the twin installation uses 14.8 V open circuit in the expected case and 16.8 V at the full-charge study edge. Loaded terminal voltage is solved with the combined ESC and auxiliary bus loads. The source data for the Skywalker V2 ESCs give their peak amplitudes. The catalog leaves peak durations unknown, so all three use continuous current for any segment until a duration is documented. The 4S Cobra motor power limits are rounded study estimates derived from published current ratings and nominal 4S voltage.

- Cobra bench data. [2808/30](https://innov8tivedesigns.com/images/specs/Cobra_2808-30_Specs.htm), [2814/16](https://innov8tivedesigns.com/images/specs/Cobra_2814-16_Specs.htm), [2814/20](https://innov8tivedesigns.com/downloads/Cobra_2814-20_Specs.htm)
- Hobbywing model numbers and peak ratings. [Skywalker V2 catalog](https://www.hobbywing.com/products/skywalker-v2), [Skywalker V2 manual](https://www.hobbywing.com/en/uploads/file/20250930/64b726be7a56c9f415385f77683cdc46.pdf)
- CNHL stock number 300704 and the XT90 connector. [CNHL 3000 mAh 4S 70C pack](https://chinahobbyline.com/collections/jp-warehouse/products/cnhl-gplus-series-3000mah-14-8v-4s-70c-lipo-battery-with-xt90-plug)
