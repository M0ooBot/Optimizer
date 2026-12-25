# Independent geometry review

Do the models in `../source` match the ones that were tested? Yes for everything the reports print. I read the reports first and wrote [independent.csv](independent.csv) and [independent-points.csv](independent-points.csv) before opening `source/`. The scripted comparison has 632 rows in [comparison.csv](comparison.csv); 16 fall outside tolerance, all listed below.

| Case | Verdict |
|---|---|
| Report 678, combinations 186, 321, 322, 323 and wing alone | **Safe to compare** once the wall effect is included |
| Report 678, all other combinations in the JSON | **Safe with caveats:** plaster wing-root fillets are not modelled (187 and 329 have none) |
| TN 1478, changes with angle and tail setting | **Safe with caveats:** Mach 0.35, no dorsal trunk, tail-off correction unproven |
| TN 1478, absolute zero-lift angle | **Not safe:** a companion report on the same wing and body disagrees by about 0.8° |

**After the review** the corrections below were made in `../source`. The comparison now leaves 5 of 632 rows outside tolerance: the Report 678 tail tip cut (2) and the TN 1478 tail area (3), all 0.4 to 0.9%. The table shows the state before those corrections.

## Differences found

None is a wrong printed dimension, sign, reference value or moment point.

| Item | Report | JSON | Effect |
|---|---:|---:|---|
| 678 extra wall upwash at the tail, deg per unit lift | 0.15 to 0.17, recomputed | 0.13 ± 0.02 | About 0.001 in Cm per unit lift |
| 678 wall curvature over the wing chord, deg per unit lift | 0.03, recomputed | Not mentioned | Under 0.5% of wing lift |
| 678 tail span and area | 11.02 in, 27.0 sq in | 10.92, 26.87 | 0.5% of tail area; deliberate tip cut |
| 1478 vee-tail area | 476.6 sq in | 474.8 | 0.4%; the report's own chords give 474.8 |
| 1478 body width at station 92 | 3.4 in | 5.7 in | At most 0.4% chord in neutral point |
| 1478 body height, stations 50 to 86 | Up to 0.9 in more than JSON | One diameter, from the plan view | Small; width is what matters in pitch |
| 1478 body height, stations 7 to 21 | 0.5 to 0.7 in less than JSON | Same | Small |

The builder's stated body tolerance of 0.15 in radius is too tight. The side and plan views disagree by up to 0.45 in radius.

## Checked per configuration

- **Tail angle, Report 678.** Setting is relative to the wing (p. 4). For 321 to 323 the wing is at +4° to the body, so the tail is at +4° (322) and 0° (323) to the body. The JSON has this right. The tables agree: with the wing at 0°, the tail of 322 adds almost no moment.
- **Moment point.** On the wing quarter-chord line at station 5.000 in every case, and it moves to z = ±1.10 in for the high and low wing.
- **Angle of attack.** Report 678 uses the wing chord; body angle is 4° less for 321 to 323. TN 1478 uses the fuselage centre line. Both are right in the JSON.
- **Vee tail.** Chords and the 24.35 in span are in the panel plane, dihedral is from the horizontal, and the setting is that of the panels' line of intersection. All right in the JSON.

## Open items

| | Result | Range to run |
|---|---|---|
| (a) 1478 wing 40% line | **Settled: 45.42 in.** [MR L6D12](https://ntrs.nasa.gov/citations/19770022115) prints it for the same model with its first tail. [RM L8G29a](https://ntrs.nasa.gov/citations/19930085511), another quarter-scale model, prints the c.g. at 43.25, which gives 45.42. The full-size tail length in [RM L7L12](https://ntrs.nasa.gov/citations/19930085882) fits it to 0.01 in, if measured to the root quarter chord; 43.1 misses by 2.3 in. The plan view is misdrawn, and was already in L6D12 | None; drop the 2.3 in sensitivity |
| (b) 678 thickness law | **Settled: straight lines between root and tip sections**, 15.0% at mid semispan. [Report 627](https://ntrs.nasa.gov/citations/19930091703) p. 2 says so for its wings, which include this one (fig. 18) | None. A code that interpolates t/c gets 13.5%, so give it a mid-span section |
| (c) 678 twist and dihedral | **Twist settled: 0** (Report 627 table I). Dihedral is never stated; the front-view sketches show 0 | Dihedral ±0.5° |
| (d) 1478 stabilizer pivot | **Not found** in any report searched | x 77.5 to 93 in, z 0 to 6.25 in. At −5° this moves the tail by up to 0.9 in from the JSON position |
| (e) 1478 tail-off wall correction | **Unproven, probably not applied.** The method ([ARR L5G31](https://ntrs.nasa.gov/citations/19930092671)) corrects only the tail's moment, so tail-off should get none. TN 1478 states one formula and no exception | Cm as plotted, or less 0.0222 CL |
| (f) 678 wall upwash | **Recomputed** with wall sources in [wall_upwash.py](wall_upwash.py): 0.38 at the wing, matching theory. Extra at the tail is 0.152 at its quarter chord and 0.166 at three-quarter chord. Tail height does not matter | 0.15 to 0.17 |

Numbers for (a), (d) and (e) come from [open_items.py](open_items.py).

## Measurements and airfoils

- **Report 678 tables:** all 57 combination and wing-alone rows and 5 body rows agree with my own reading, including 321, 322 and 323 at 0°, 4° and 12°. Signs are right and the chord is 5.000 in.
- **Report 678 plots:** 19 points on fig. 7 agree within 0.005 in lift and 0.002 in moment. I read these after opening `source/`.
- **TN 1478 plots:** 63 moment and 21 angle readings, blind. Differences are 0.0014 rms in Cm, 0.003 in CL and 0.06° in angle.
- **Airfoils:** 0018 and 0009 match the equation at every point. 65-008 and 65-110 match Report 824 p. 82 and the a = 1.0 mean line within 0.02% chord. The flat-sided versions are straight aft of the hinge.

## Use with care

- **Fit an intercept to Report 678.** With everything at 0° the symmetrical models 314 and 325 still show lift of 0.018 and 0.022, about a quarter of a degree. That is more than the ±0.1° in the JSON.
- **TN 1478 zero lift.** Tail off, MR L6D12 reads about 0.07 more lift than TN 1478 at the same angle. I read L6D12 by eye from a poor scan.
- **TN 1478 "tail off"** does not say whether the dorsal trunk was still on.

## Not verified

- Shape of the Report 678 fillets, and strut interference on the models.
- Actual tail-setting accuracy in either test.
- Report 678 Mach number. It is not printed; 0.06 follows from the 69.7 ft/s in Report 627 for this wing.
- Report 678 figs. 5 and 6 point by point, beyond the builder's own check against the tables.
- That Report 627's wing is the same physical model. Sections, plan form, area and tunnel all match.
