# FW-3 bought-part CAD evidence

The small regular-PLA first flyer needs a bought motor with a usable detailed CAD model for the exact product and variant. Verify original geometry before recommending the motor. Other bought parts may be approved without a STEP if their entry says so, and W9 stays open for them (designer, 2026-12-12). Keep the small build and the larger D3548 900 KV, 4S 4000 mAh, 10 mm tube design on separate parts lists and workbooks.

## Small regular-PLA first flyer

| Item | Exact product | What remains open |
| --- | --- | --- |
| Motor, designer's choice (2026-12-12) | T-Motor Antigravity MN2806 EVO KV650, the only FW-1 motor, held to 160 W | Maker STEP downloaded and imported, with the source and measured data bound in the catalog. The supplied mount has an M6 stud, and the 42 mm yoke's 8 mm bore needs a sleeve. The stud's length against the yoke is unconfirmed. Extend the 50 mm enamelled leads and keep the open motor's vents clear. No 10 in bench test exists. [Product and STEP listing](https://uav-en.tmotor.com/2025/Antigravity_0108/1268.html) |
| Motor chosen earlier on 2026-12-12, replaced the same day | KDE Direct KDE2315XF-965 | Its entry and measured maker STEP stay in the catalog for other designs. [Product and STEP listing](https://www.kdedirect.com/products/kde2315xf-965) |
| Receiver, designer's choice (2026-12-12) | ModalAI M0184 Rev A, `MDK-M0184-1-01` | The four PWM outputs are 3.3 V solder pads. Requires a compatible 900 MHz ExpressLRS transmitter module with matching firmware major version. Verify compatibility with the actual ESC and servo signals, harness and connectors. The source lacks external antennas and leads. [Manufacturer specification and CAD listing](https://docs.modalai.com/M0184/) · [Exact buyable kit](https://www.modalai.com/products/m0184) |
| 2.4 GHz receiver alternative, not chosen | RadioMaster ER4, `HP0157.RX-ER4` | Four PWM channels for throttle and both elevons and a 2.4 GHz ExpressLRS transmitter. The maker gives a 30 × 15 × 5 mm body and 3 g nominal mass. Exact CAD is missing. [Manufacturer specification](https://radiomasterrc.com/collections/er-series-receivers/products/er4-2-4ghz-elrs-pwm-receiver) |
| ESC, baseline since 2026-12-12 (designer) | Hobbywing Skywalker 20A V2 Mini, `30205201` (`skywalker-20-mini`, 20 A, 15 g) | No matching detailed STEP located. Its 20 A rating covers the MN2806 EVO's 16 A. The Skywalker 30A V2 Mini was the baseline while the KDE's 26 A rating needed it. The larger Skywalker V2 models are different parts. Validate the power train with the selected folding propeller. [Manufacturer SKU list](https://www.hobbywingdirect.com/collections/storewide/products/skywalker-esc) |
| Battery carried from FW-2 | Tattu FunFly 1300 mAh 4S 100C XT60, `TA-FF13004SP` | No matching detailed STEP located for the pack with its plugs and leads. [Manufacturer specification](https://www.grepow.com/fpv/5-inch-fpv-drone.html) |
| Folding propeller, baseline since 2026-12-12 (designer) | aero-naut CAMcarbon Z 10×6 blade pair, `723928` | No matching detailed STEP located for the blades and the installed 42 mm yoke, sleeve and mount. The disc is estimated about 30 mm aft of the motor's mounting face. [Maker catalog](https://aero-naut.de/downloads/kataloge/Antriebssysteme-Flugmodelle.pdf) |
| Folding propeller carried from FW-2, replaced 2026-12-12 | aero-naut CAMcarbon 8×4 blade pair, `723413` | No matching detailed STEP located. The APC aerodynamic surrogate cannot establish installation fit. [Exact blade identification](https://www.modellbau-berlinski.de/rc-planes-and-accessories/accessories/propellers/electric-folding-propellers/cam-carbon-blades-8x4---folding-airscrew) |
| Elevon servos | Tower Pro SG90, `SG90` | Designer-supplied original STEP and regenerated dimensions. The 9 g installed mass is the designer's value. The output horn and the cable beyond the case exit require separate installation checks. [Catalog record](../data/catalog/sg90.json) |

The maker's `tmotor-mn2806evo-motor-3d-model.step` is linked from the exact MN2806 EVO product page, which lists only the 650 KV winding. The ISO AP214 file identifies SolidWorks 2020 as its authoring application and names its product `2806EVO`. CadQuery imported one valid solid with 551 faces. It measures 26.0 × 33.5 × 33.5 mm including the shaft and the stub below the base, and matches the maker's drawing: a 4 mm shaft standing 5.5 mm, 4 × M3 on 12 mm at the propeller side, and 2 × M3 on 19 mm and 2 × M3 on 25 mm at the base. The output axis is −x in the file. The file's origin lies inside the motor, 13.7 mm from the mounting face, and the rotor's propeller face is 18.4 mm from the mounting face. The STEP omits the leads, the supplied propeller mount and the hub. Place the original at `data/catalog/sources/tmotor-mn2806-evo-650/tmotor-mn2806evo-motor-3d-model.step` for offline validation. The product page reads "Copyright © 2003-2026 T-motor, All rights reserved" and gives no licence for the CAD, and T-Motor's store terms forbid reproducing any part of the store service without written permission. Neither mentions the CAD file itself. The repository therefore records only the source and digests, and `.gitignore` keeps the local copy out. [Store terms](https://store.tmotor.com/terms-conditions.html) · [Original manufacturer download](https://cn.tmotor.com/uploadfile/downloads/tmotor-mn2806evo-motor-3d-model.step) · [Maker drawing](https://cn.tmotor.com/uploadfile/downloads/tmotor-mn2806evo-motor-2d-drawings.pdf) · [Numeric record and source digest](../data/catalog/tmotor-mn2806-evo-650.json) · [Bench fit](MVP_POWER_CALIBRATION.md#t-motor-mn2806-evo-kv650-effective-resistance)

The official KDE archive contains `KDE2315XF-SERIES.STEP`. The maker links the same mechanical model on the exact 965 KV product page. The ISO AP214 file identifies SolidWorks 2016 as its authoring application. CadQuery imported eight valid solids and 971 faces. The case measures 28.3 mm in diameter and 28.5 mm in length. The full assembly envelope including the shaft measures 28.30 × 28.30 × 35.25 mm and the output axis is +z in the file, with a measured shaft diameter of 4.0 mm. The STEP omits the external leads, bullets and prop adapter. [Original manufacturer download](https://cdn.shopify.com/s/files/1/0496/8205/files/KDE2315XF-SERIES-STEP.rar?2869962491249612108=) · [Numeric record and source digest](../data/catalog/kde2315xf-965.json)

Keep the original archive and extracted STEP unmodified. For offline validation place the extracted original at `data/catalog/sources/kde2315xf-965/KDE2315XF-SERIES.STEP`. Use the manufacturer's download to obtain the bytes. The public repository records the source and digest because the maker's site reserves redistribution rights. [Maker terms](https://www.kdedirect.com/pages/terms-of-service)

The T-Motor AT2308 Long Shaft CAD listing was also checked. Its download returned bytes headed `%TSD-Header-###%` and could not serve as an ISO 10303 STEP original. [Manufacturer listing](https://uav-en.tmotor.com/2019/Motors_0226/210.html)

The official ModalAI download is `M0184_RevA.step`. It imported as 475 valid solids and has a populated-board envelope of 33.00 × 23.00 × 3.69 mm. The designer selected it on 2026-12-12. Verify the transmitter frequency, firmware and protocol before the build. A 2.4 GHz-only transmitter cannot bind to this variant. For offline verification, place the maker's original at `data/catalog/sources/modalai-m0184/M0184_RevA.step`. [Original manufacturer download](https://storage.googleapis.com/modalai_public/modal_drawings/M0184_RevA.step) · [Numeric record and source digest](../data/catalog/modalai-m0184.json)

### Cobra motors (search 2026-12-11)

No detailed STEP or SolidWorks model of the Cobra C-2808/30, C-2814/16 or C-2814/20 was located, so none of the three entries has catalog geometry. The maker pages at Cobra Motors USA and Innov8tive Designs publish a specification table and a photograph of the supplied 28 mm cross mount with its dimensions. They offer no motor drawing, STEP or SolidWorks download. Innov8tive does publish STEP files for its BadAss and Tempest motors, which are different products. [C-2808/30](https://www.cobramotorsusa.com/motors-2808-30.html) · [C-2814/16](https://www.cobramotorsusa.com/motors-2814-16.html) · [C-2814/20](https://www.cobramotorsusa.com/motors-2814-20.html)

| Maker figure | C-2808/30 | C-2814/16 | C-2814/20 |
| --- | --- | --- | --- |
| Outside diameter | 35.0 mm | 35.0 mm | 35.0 mm |
| Body length | 28.1 mm | 34.1 mm (Innov8tive: 34.4 mm) | 34.1 mm (Innov8tive: 34.4 mm) |
| Shaft diameter and overall shaft length | 5.00 mm, 48.0 mm | 5.00 mm, 54.0 mm | 5.00 mm, 54.0 mm |
| Mass | 80.5 g | 109 g (Innov8tive: 107 g) | 109 g (Innov8tive: 107 g) |

The cross-mount photograph dimensions the mount, not the motor. It shows four 3.3 mm outer holes on a 42 mm diagonal, 29.7 mm apart, a 12 mm centre bore and two 25 mm dimensions on the inner hole pattern. It does not give the motor's rear-face thread pattern or the bell and shaft profile.

GrabCAD holds one community model, `Cobra C-2814 Brushless Motor`, published by Seth Schaffer on 2020-11-23. It contains a STEP and a SolidWorks assembly. Its author modelled the C-2814/8 from the maker's photographs and mount and prop-adapter drawings and states that the stator and bearings are cylindrical placeholders and the angles are guesses. It does not establish exact detail for the C-2814/16 or C-2814/20. Its files need a GrabCAD login and were not downloaded. Nothing community-made was found for the C-2808/30. [GrabCAD model](https://grabcad.com/library/cobra-c-2814-brushless-motor-1)

Options for the designer:

1. Ask Innov8tive Designs for the Cobra 28 mm series CAD or drawings.
2. Download the GrabCAD model with a designer login as a visual reference and compare it with a motor in hand. It remains unsuitable as exact evidence on its own.
3. Measure a purchased motor and build a CadQuery STEP labelled as derived from measurement and the maker's table.
4. Use the KDE2315XF-965, which already has a maker STEP.

The designer chose option 4 on 2026-12-12, then replaced the KDE2315XF-965 with the T-Motor MN2806 EVO KV650 the same day. The KDE and Cobra entries stay in the catalog for other designs.

### Folding propellers (2026-12-12)

The flying wing may use folding propellers only. The intent's `folding_propellers_only` makes the evaluator refuse a power set whose propeller entry lacks `folding: true`. The APC fixed-blade entries remain for other designs. The designer approved all six folding entries for FW-1 on 2026-12-12. The 10×6 is the workbook's starting propeller, FW-3 chooses among the six on the evidence, and the designer makes the final pick before buying. None of them has a STEP.

| Entry | Order number | Max rpm | Performance table |
| --- | --- | --- | --- |
| `aero-naut-camcarbon-8x4-folding` | 7234/13 | 16,000 | APC 8×4E stand-in. No measured 8×4 folding table exists. |
| `aero-naut-camcarbon-z-9x5-folding` | 7239/19 | 16,000 | UIUC `ancf_9x5`, measured on the predecessor CAM carbon blade |
| `aero-naut-camcarbon-9x6-folding` | 7234/01 | 16,000 | UIUC `ancf_9x6` |
| `aero-naut-camcarbon-z-10x6-folding` | 7239/28 | 16,000 | UIUC `ancf_10x6`, measured on the predecessor CAM carbon blade |
| `aero-naut-camcarbon-10x8-folding` | 7234/32 | 16,000 | UIUC `ancf_10x8` |
| `aero-naut-camcarbon-11x6-folding` | 7234/39 | 13,000 | UIUC `ancf_11x6` |

Order numbers, maximum rpm and the 8 mm blade roots come from the maker's catalog. Sizes assume aero-naut's 42 mm yoke, which UIUC also used. aero-naut sells the 9×5 and 10×6 only as CAMcarbon Z blades, whose root profile was revised for closer folding. [Maker catalog](https://aero-naut.de/downloads/kataloge/Antriebssysteme-Flugmodelle.pdf) · [UIUC volume 3](https://m-selig.ae.illinois.edu/props/volume-3/propDB-volume-3.html)

Each UIUC table joins two sets of runs. The static runs reach 7,453 to 7,540 rpm. The wind-tunnel runs, at advance ratios above about 0.1, cover only about 3,030 to 6,015–6,044 rpm. In forward flight a table therefore follows its fit past the measurements above those runs' Reynolds numbers, near 6,040 rpm in standard air, although its overall range continues to about 7,500 rpm. Each table's `measured_ranges` gives both sets' RPM and Reynolds limits, taken from the UIUC source files by `tools/ingest_uiuc.py`.

By default the evaluator refuses points outside a table's overall RPM, J or Reynolds range. Designer option (a), 2026-12-12: FW-1's intent sets `propeller_table_above_range: hold_top_re`. Above the overall RPM or Reynolds range, Ct and Cp are then held at the table's top Reynolds number. The static runs set that top, so the held values in forward flight are themselves read from the fit past the wind-tunnel runs. Holding at the wind-tunnel runs' top instead would lower Ct by 1.9 to 5.4 % and change Cp by less than 2 % for the KDE's 9 m/s points below. The hold keeps the table's top because it accepts the same points the default does and stays continuous with them.

Under this policy every operating point carries a `propeller_table` label, judged against the static runs at J = 0 and the wind-tunnel runs in forward flight:

| Status | Meaning |
| --- | --- |
| `measured` | Inside the advance ratios and Reynolds numbers of the runs for its condition |
| `extrapolated` | Inside the table's overall range but outside those runs, so Ct and Cp follow the fit. This includes slow forward flight below the wind-tunnel runs' lowest advance ratio, between them and the static runs |
| `held` | Above the overall range, with Ct and Cp held at its top |
| `computed` | Inside an APC table, which is simulation output, not measurement |

Ct and Cp depend only on advance ratio and Reynolds number, so those two decide the label. Extrapolated and held labels give the signed distance past those runs in both and in rpm. A held label also gives the held coefficients' RPM and Reynolds number. Each check that read an extrapolated or held point, directly or through a powered trim, lists it under `propeller_table_held`. The run lists those checks, and the CG scan when its powered trims are affected, in `tracked.propeller_table_hold` and `not_checked`. The J range stays strict, and other designs keep the default refusal.

Full-throttle runs on 2026-12-12 with the Tattu 1300 mAh 4S pack at 14.8 V open circuit, 2 W of avionics, 0 °C and 20 °C at 150 m, static and at 9 m/s:

- **Without the hold.** On the KDE2315XF-965 with its proposed Skywalker 30A V2 Mini, every UIUC entry passes its table's range before full throttle or the motor's 26 A limit, so static thrust and the launch point are refused on both days. On the Cobras, only the C-2808/30 keeps any UIUC point inside a table, because its 20 A limit binds first: the 10×8 and 11×6 at 20 °C, and the 11×6 at 9 m/s at 0 °C. The colder, denser air raises the Reynolds number at the same rpm and pushes the other 0 °C points past it. Every UIUC entry is refused at full throttle on the C-2814/16 and C-2814/20.
- **8×4.** The APC stand-in's table covers these speeds, so the 8×4 is never held or refused.
- **Cruise.** 1.5 N at 12 m/s lies inside every table on every motor. It also lies inside the wind-tunnel runs, except on the 9×5 at 0 °C, which passes their Reynolds numbers by 5 %. At 20 °C the 9×5 turns 1 % faster than the fastest run but stays 5 % below its Reynolds number, so it counts as measured.

With the hold, the KDE's full-throttle points become assessable. The percentage is how far the point lies above the fastest run measured at its condition: a static run for the static columns and a wind-tunnel run for the 9 m/s columns. `26 A limit` marks a point set by the motor's current rating rather than full throttle.

| Propeller on the KDE | Static, 0 °C | Static, 20 °C | 9 m/s, 0 °C | 9 m/s, 20 °C |
| --- | --- | --- | --- | --- |
| 8×4 | 9.8 N, 11,949 rpm | 9.2 N, 12,039 rpm | 7.5 N, 11,980 rpm | 7.1 N, 12,067 rpm |
| 9×5 Z | 13.6 N, 11,143 rpm, +48 % | 12.9 N, 11,255 rpm, +49 % | 11.0 N, 11,034 rpm, +83 % | 10.4 N, 11,154 rpm, +85 % |
| 9×6 | 12.9 N, 10,766 rpm, +44 % | 12.3 N, 10,893 rpm, +46 % | 11.3 N, 10,679 rpm, +77 % | 10.8 N, 10,821 rpm, +79 % |
| 10×6 Z | 17.6 N, 10,189 rpm, +37 % | 16.8 N, 10,326 rpm, +39 % | 15.1 N, 9,959 rpm, 26 A limit, +65 % | 14.6 N, 10,167 rpm, +69 % |
| 10×8 | 12.6 N, 8,307 rpm, 26 A limit, +11 % | 12.7 N, 8,621 rpm, 26 A limit, +15 % | 12.1 N, 8,147 rpm, 26 A limit, +35 % | 12.1 N, 8,458 rpm, 26 A limit, +41 % |
| 11×6 | 16.3 N, 8,086 rpm, 26 A limit, +8 % | 16.2 N, 8,376 rpm, 26 A limit, +12 % | 13.1 N, 7,822 rpm, 26 A limit, +30 % | 13.1 N, 8,106 rpm, 26 A limit, +34 % |

In forward flight every held point lies 30 to 85 % above the wind-tunnel rpm. The static points lie 8 to 49 % above the static rpm. The held coefficients are uncalibrated there. The 26 A limit is the maker's 180 s rating, not a continuous one. Blade CAD is not recorded for these entries.

**Climb.** Every one of these propellers gives the KDE more thrust at launch speed than a steady 15° climb needs, the limit of the climb model, so W10 reports the climb at 15° as a lower bound. The table uses candidate A (the archived `fw1-003` geometry) at spec 1's expected mass, 0.847 to 0.853 kg, launched at 1.2 × stall (9.7 m/s at 20 °C, 9.3 m/s at 0 °C). Surplus is the thrust left after drag and weight in the 15° trim. These figures put the CG at x 108 mm, where A trims. At the workbook's present stations the CG is near x 197 mm, A is unstable, and the 15° trim needs +21 to +27° of elevon, past the 20° stop. W10 then leaves the climb open and names that deflection.

| Propeller on the KDE | Static T/W, 0 / 20 °C | Climb at 15°, 0 °C | Climb at 15°, 20 °C | Surplus, 0 / 20 °C |
| --- | --- | --- | --- | --- |
| 8×4 | 1.18 / 1.11 | at least 2.41 m/s | at least 2.50 m/s | 4.7 / 4.1 N |
| 9×5 Z | 1.64 / 1.54 | at least 2.42 m/s | at least 2.51 m/s | 8.1 / 7.4 N |
| 9×6 | 1.55 / 1.47 | at least 2.42 m/s | at least 2.51 m/s | 8.5 / 7.9 N |
| 10×6 Z | 2.11 / 2.01 | at least 2.42 m/s | at least 2.51 m/s | 12.1 / 11.5 N |
| 10×8 | 1.51 / 1.52 | at least 2.42 m/s | at least 2.51 m/s | 9.2 / 9.1 N |
| 11×6 | 1.95 / 1.94 | at least 2.42 m/s | at least 2.51 m/s | 10.1 / 10.0 N |

The bound depends only on the launch speed and the angle limit, so it does not rank the propellers. The surplus and the static thrust do.

**MN2806 EVO KV650 (2026-12-12).** The same runs with FW-1's current motor, the Skywalker 20A V2 Mini and 0.35 Ω effective resistance, at 14.8 V open circuit and 20 °C. `160 W` marks a point held by the power limit.

| Propeller on the MN2806 EVO | Static | 9 m/s |
| --- | --- | --- |
| 8×4 | 4.6 N, 8,523 rpm, computed | 2.9 N, 8,598 rpm, computed |
| 9×5 Z | 6.55 N, 8,036 rpm, held | 4.7 N, 7,980 rpm, held |
| 9×6 | 6.3 N, 7,803 rpm, held | 5.0 N, 7,767 rpm, held |
| 10×6 Z | 8.7 N, 7,433 rpm, measured | 6.8 N, 7,311 rpm, extrapolated |
| 10×8 | 7.9 N, 6,810 rpm, 160 W, measured | 7.05 N, 6,700 rpm, 160 W, measured |
| 11×6 | 10.1 N, 6,642 rpm, 160 W, measured | 7.5 N, 6,512 rpm, 160 W, measured |

On a fresh pack the 10×6 also reaches 160 W before full throttle, at 10.1 N static, so reaching 160 W does not by itself rule out the 10×8 or 11×6. [Candidate A with this power set](../designs/flying-wing-1/DESIGN_RECORD.md#motor-t-motor-mn2806-evo-kv650-2026-12-12)

## Larger 10 mm tube wing

Record the exact manufacturer and model of the D3548 900 KV motor before matching CAD. DongYang `D3548-05` is one manufacturer model with those headline numbers. The same general designation also appears on other products. Record the ESC, propeller and receiver separately once chosen. [DongYang product reference](https://www.dys.hk/product/D3548.html)

## Validate before approval and export

`approval` and CAD evidence are separate facts. `approved` means the designer accepts the part for study and purchase.

- An approved motor needs a recorded STEP source, SHA-256 and regenerated geometry.
- Any other approved part may lack a STEP. Its `approval_gaps` must then include an item starting `No matching detailed STEP`, and it carries no `geometry_mm`. A STEP file in `sources/<catalog-id>/` that the entry does not record fails validation.
- A recorded STEP is checked in full whenever the file is present: SHA-256, part number and regenerated geometry.
- `geometry_source.redistributable: false` marks a maker file we may not commit. Its folder under `sources/` is ignored by git. Without a local copy its tests skip and name the file, and the validator prints `NOT VERIFIED` and exits with an error. Any other missing source fails.
- W9 is unchanged. It needs an approved part with STEP-derived geometry in every role.

1. Match the manufacturer's part number and variant to the model. Preserve the original STEP under `sources/<catalog-id>/`, record its SHA-256, source and exact-match basis, and document what the source omits. A motor remains proposed while its identity, source or geometry is unresolved. Other parts need at least a settled identity. A simple envelope box does not establish exact model detail.
2. Derive geometry from the installed part model using the CAD extra. `--derive` emits the STEP-frame dimensions, tight envelope and, for motors and propellers, the reviewed cylindrical shaft or hub feature. Add a text `frame` to explain how the workbook places the part. The SG90 keeps its dedicated feature derivation.
3. Validate the numeric entry against the original STEP, if it records one, and obtain the designer's approval before changing `approval`. The default command checks every approved catalog entry. Repeat `--part` to check proposed entries against the approval rules first. The tests check every entry's record and every STEP present, and also regenerate geometry when the CAD extra is installed.

```sh
uv run --extra cad python -m tools.validate_catalog_geometry --derive tmotor-mn2806-evo-650
uv run --extra cad python -m tools.validate_catalog_geometry --part tmotor-mn2806-evo-650 --part kde2315xf-965 --part modalai-m0184 --part sg90
uv run --extra cad python -m tools.validate_catalog_geometry
```

The mass model places a catalog part's mass at the centre of its geometry envelope, turned and moved with its workbook row. Add `centre_of_mass_mm` in the part's own frame, beside `geometry_mm`, when a measured or maker value exists. Parts without geometry keep their mass at the workbook station.

Evaluation and replay use the numeric catalog records and preserve older catalog inputs. When approving a part or changing its numeric record, refresh the WingBuilder export and use the corresponding catalog digest for W9. Changing the workbook also requires fresh W8 and W9 evidence.

W9 requires approved parts with STEP-derived envelopes for the pack, ESC, receiver and both servos. Place each envelope from its native part-frame origin using the workbook station and rotation. Enter the motor and propeller rotations so the installed STEP shaft and hub axes align with the workbook thrust axis. For a propeller's W9 evidence, use a matching STEP of the installed hub and blades in their deployed flight position and record `geometry_source.deployed_assembly: true`. The validator regenerates a conservative swept diameter and outward-rounded axial limits along the signed STEP hub axis. WingBuilder transforms both endpoints into workbook coordinates and measures clearance around the cylinder containing the deployed sweep. A sufficient lower bound confirms clearance. A smaller lower bound leaves W9 open pending a more precise check of the deployed sweep. A physically failing installation measurement remains a failure with matching input hashes. A favorable measurement made with provisional or older geometry leaves W9 open.
