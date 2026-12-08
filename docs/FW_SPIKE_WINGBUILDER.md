# FW-0 item 1: WingBuilder

The WingBuilder half of [FW_SPIKE.md](FW_SPIKE.md): the result of FW-0 item 1 in the [master plan](PLAN-FLYING-WING.md) §4.

**Status: recorded 2026-12-07. The investigation is finished and reviewed; the designer's decisions below are partial, and several items are still open.**

FW-0 item 1 is specified in WingBuilder's own plan, [PLAN-FLYING-WING.md](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing-plan/docs/PLAN-FLYING-WING.md) (WingBuilder repository, private; branch `flying-wing-plan`, PR #6, not merged yet). Its §2 gives the state of WingBuilder on 2026-12-07, and this section starts from there. §4.1 asks for a gap list and §4.2 for a direct STEP spike. This section summarises both; the detail, the probes and the measurements are in the linked files on WingBuilder branch `flying-wing`.

## What was done, and by whom

- **Gap list (plan §4.1).** [GAPS.md](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/fw-gap-list/GAPS.md), commit `115d330`. An investigator agent read and ran WingBuilder at `origin/main` `fd7243b` with probes on the section laws and the cap preview. Nothing in `src/` was changed, no STEP was built (apart from three small lofts for the spar check), and no SolidWorks was called. A fresh agent reviewed it twice ([review/](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/fw-gap-list/review/)). The first review re-ran the probes with no differences and found that the fins had been judged on four of the winglet report's nine pass/fail flags. The second review found gaps in the trailing-edge sweep scan, and the largest passing fins were then found again on a 1° grid. Every fin figure below is judged on all nine flags and the 0.4 mm leading-edge radius rule.
- **Direct STEP spike (plan §4.2).** [README.md](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/direct-step-spike/README.md), commit `d418bae`. A builder agent lofted two cases that had already been built through the SolidWorks Boundary, with OCCT, and closed them with the approved morph cap code, run unchanged. No SolidWorks was called. A fresh agent reviewed it independently. The review itself stayed in local scratch; its mesh-free zebra renders and curvature trace are copied to [review/](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/direct-step-spike/review/).

The probes ran on a stand-in parent, not a design: the FW-0 item 2 fixture as a WingBuilder wing (550 mm half-span, chords 300 to 150 mm, 25° leading-edge sweep, 3° washout, MH 45 with a 0.6 mm trailing edge, NACA 0010 fin target).

## Answers to the plan's §4.1 checks

**Does the winglet law take a fin's height and chord at the cants it builds?** Height and chord, yes: no input check limits either. Sweep, not on a swept tip.

- **The sweep floor.** The law continues the wing's edges and lets them bend aft only, so the fin's leading edge cannot be swept less than about atan(tan Λ / cos cant), with Λ the wing's leading-edge sweep. For a 25° tip that floor is 33° at 45° cant, 43° at 60° and 61° at 75°. The fin comes out raked 58° to 73° from vertical in side view.
- **Fin size on a 25° tip.** The largest fin found that passes all checks has 9 158 mm² of side area at 75° cant, 11 387 mm² at 70°, 12 368 mm² at 65°, 12 926 mm² at 60° and 13 027 mm² at 45°, each at a 150 mm rise (1° grid of the trailing-edge sweep, rises of 90, 120 and 150 mm). These are the largest found, not proven limits.
- **Against the Optimizer probe's fin.** Its hand-made fin has 12 210 mm² and was already 25 % short of the Cn_β floor. The law reaches that area only at 45° to 65° cant with a 150 mm rise, 239 to 365 mm outboard of the attachment.
- **Larger fins** build, but waisted or wider at the tip than at the root, and fail the "chord decreases throughout" flag. One degree more trailing-edge sweep than each maximum fails that flag in all 15 grid cases, by 0.7 mm of regrowth or less.
- **Wing B and an unswept tip.** On Wing B, 60 and 90 mm rises at 75° cant pass all; a 120 mm rise with a 50 mm tip fails the chord flag by 0.005 mm. The approved 75° request on an unswept 160 mm tip fails only the chord flag, by 0.2 to 0.6 mm in the last 5 % of the fin.

**Does the combined winglet-and-cap path run on a parent that is not Wing B?** Yes. `solve_tip` solved 9 of 12 winglet requests on the stand-in parent at 0° and 25° sweep; two pass all, seven fail the chord flag. It does not run on the flared wing: the winglet law needs a `full_span` parent with parallel sections and stops at its first statement (`phase0_winglet.py:631`). The cap alone solves on the flared wing. The plan's §2 understated this row: the combined solve had already run on 49 cases on 2026-12-02 (350 rows, 73 healthy, 153 flagged, 124 refused, no crash), though it has been built to STEP only on Wing B.

**Can the profile vary between stations?** Yes, wherever the code takes a `ProfileFamily`: the winglet law, the cap and the Converter export take the section by chord, so a tapered panel can change section along its span. A thick root fading to MH 45 at the tip built through the sections, the winglet law and the cap. The Phase 0 curve and hinge code and the MCP tools still assume the single SD7037 seed. A panel of constant chord cannot vary its section this way.

**Can the bundle supply Plane-Slicer's station inputs?** The station curves, yes: Plane-Slicer's reader accepted `Wing_sNN.sldcrv` files written from the law, matching span positions exactly. But Plane-Slicer ignores the curves when a STEP is given, and no Plane-Slicer code reads `*.airfoils.json` or `intent.json`, so beside the designer's `segment.step` the station files are a record, not an input. Recommended: write the curves and a plain station manifest; the Converter sidecar question goes to the designer with Plane-Slicer's SPEC-v0.

**Spar check.** Its search is general, its input handling is Wing B's. It passed unchanged on a swept tapered loft of the SD7037 seed (2.6 s, 5.32 mm least wall), and refused an MH 45 loft with a blunt trailing edge (two skin faces) and a loft whose root face is off X = 0.

## Gap table, condensed

Sizes are the investigator's estimates of new or changed Python lines, without tests. Full rows, citations and dependencies are in [GAPS.md §3](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/fw-gap-list/GAPS.md#3-gap-table).

| # | Gap | Smallest change | Size |
|---|---|---|---|
| G1 | No entry point creates a candidate from parameters; `phase0_shape` edits a named parent | A candidate module (definition record, JSON, sampler, one MCP tool), promoting the flared wing's `SurfaceWing` adapter | 300 to 400 |
| G2 | Profile per station: Phase 0 code reads the SD7037 seed | The sampler builds a `ProfileFamily` from the station profiles; Phase 0 code unchanged | 80 to 120, in G1 |
| G3 | Centre section: one `SurfaceDefinition` is one linear panel | A list of panels sharing their joint section; the outer panel is the winglet parent | 60 to 100, in G1 |
| G4 | Hinges have no ID, side, sign or travel | A control record with mirrored-pair expansion to `elevon_left` / `elevon_right` | 120 to 150 |
| G5 | On a swept tip the law gives a raked fin only (above) | A designer decision; six choices in GAPS.md §4.4 | none to large |
| G6 | No entry point sizes a fin at a given attachment and caps it; the law builds flagged shapes and only the report says so | Both entry forms in the candidate module, dense families, and a gate: all nine flags, the radius rule, cap tier not `fail` | 150 to 200 |
| G7 | Cap tier ranges were reviewed on Wing B; two fins with 127 and 134 mm tips get tier `fail` | No code change known; not understood yet (under investigation) | none known |
| G8 | Spar check hard-codes Wing B (radius, one skin face, root on X = 0, two planar ends) | Feed the search from the candidate law between a named root plane and the fin joint; parameters for stock, bore and wall; name the worst station | about 200 |
| G9 | No envelope or clearance check | A new module: boxes inside the section outline per station, and solids against the STEP for the record | 200 to 250 |
| G10 | No fin, centre-section or elevon solid | Slab cuts of the whole-half solid at the joint planes; elevon cut by a prism | about 200 |
| G11 | Station files only for seed-profile sections | Write `Wing_sNN.sldcrv` from the sampler, with a manifest | 40 to 60 |
| G12 | No bundle exporter | An exporter and MCP tool in the FW-0 item 4 schema | about 250 |
| G13 | No closed STEP without SolidWorks | The direct STEP spike (below) | not sized |
| G14 | Creation "for both configurations" (SAE MVP-5) | A tail panel in the same record; an installation rotation for a V-tail | 120 to 200 |
| G15 | Nothing mirrors the half or writes the whole-aircraft STEP | Mirror, join at the centre plane, check, write with checksums | 80 to 120 |
| G16 | The winglet's span counts from its parent's root, which is the panel joint, not the centreline W1 uses | Offset the lock and report from the centreline | 10 to 20, in G6 |
| G17 | One trailing-edge thickness in mm holds over wing, fin and cap; under the 0.6 % rule, 110 to 146 mm fin tips need 0.66 to 0.88 mm | No code change; a designer item | none |
| G18 | The Optimizer's `spar_verdict` needs `through_all_joints` and `print_height`, which WingBuilder cannot state without the panel cuts | A schema decision in FW-0 item 4 | none here |
| G19 | No check that fin and centre-section pieces fit the 256 mm build volume; the three longest fins need a 253 to 257 mm cube, inside the model's error | Box, farthest pair and smallest cube on each piece's solid | 40 to 60 |

G1 to G12 add up to 1 460 to 1 710 lines, and G14 to G19 about 250 to 400 more. That leaves out the STEP route (G13, probably the largest item), tests, whatever the G5 decision brings, and the Optimizer and schema work.

## Direct STEP spike: verdict

**Both cases built one valid closed solid, closer to the law than the SolidWorks Boundary, with every cap seam gate passing.** The investigator recommends that FW-1 write its STEP directly, with the Boundary route kept as the fallback, on four conditions (below).

| | Flared r1b (wing and cap, 0.6 mm trailing edge) | wb-blunt-343 (Wing B, winglet and cap, 0.4 mm trailing edge) |
|---|---|---|
| Solid | 1, valid, no free edges; 7 faces (Boundary: 3) | same |
| Law to STEP, random samples between the law's nodes | about 2e-4 mm (Boundary 7e-4 to 9e-4 mm) | about 2e-4 mm (Boundary 0.0063 to 0.0069 mm) |
| Direct STEP to Boundary STEP, both ways | about 0.001 mm | at most 0.0084 to 0.0099 mm, at the wing trailing edge, where the Boundary is 0.0086 mm off the law |
| Cap seam zebra direction change (bar 0.5°) | 0.0033° (Boundary 0.020°) | 0.054° (Boundary 0.042°) |
| Wall time | 211 s, against about 432 s for the Converter bundle plus SolidWorks | 552 s, against 334 s in SolidWorks alone (bundle time not recorded) |
| STEP size | 12.5 MB (Boundary 6.5 MB) | 25.4 MB (Boundary 9.5 MB) |

Both rebuilds were byte-identical after the header. Every distance is inside the 0.012 mm gate and inside 0.01 mm. Points to know:

- **Not like for like.** The direct loft used 127 and 370 law sections, where the Boundary had 34 and 71 written sections and guides.
- **Patch layout.** The skin is split at the nose and the cap is a separate patch, so SolidWorks will show an edge along the whole leading edge and round the cap seam. Across those seams the normals agree to 3e-7° or better.
- **Zebra.** At the published zoom the stripes match the Boundary's. The dotted hairline at the cap seam in the viewer images is a meshing artefact; mesh-free renders show no line. At close zoom on wb the stripes turn more sharply at the seam than the Boundary's: the direct STEP follows the approved morph law's curvature onset, which the Boundary smooths.
- **A bug found on the way.** The cap fit fails on a skin whose profile parameter stalls at a blunt trailing edge (`span_knots` in `phase0_cap_morph_fit.py`; reproduced by the review). The spike avoids it with a chord-length loft parameter, which moves the surface by about 2e-4 mm. It was not fixed, because the fix edits the morph cap module.
- **SolidWorks import.** On December 7, the coordinator ran the two authorized imports on SolidWorks 2024 SP5. Each exact archived STEP imported as one seven-face solid. The API found zero body faults, face faults, edge faults and diagnostic gaps. All four 2 mm native cuts produced two solids. The first imports took 5.42 and 5.79 seconds. The SolidWorks volume readings differed from the OCCT references by +97.44 and +17.44 mm³, outside the 1 mm³ criterion. Measuring the untouched SolidWorks re-exports with the original OCCT integration reproduced each volume within 0.000022 mm³. Plane-Slicer load time and FW-1 candidate geometry remain open. [Measurement record](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/direct-step-spike/README.md#solidworks-import-check)

The four conditions for switching FW-1 to the direct route:

1. The SolidWorks import check passes: each STEP opens as one solid of 7 faces with a clean Check and no healing, the volume is within 1 mm³, and both cut tests leave two bodies.
2. The designer accepts the patch layout (edge along the leading edge, separate cap patch) and the zebra at close zoom.
3. The `span_knots` decision: keep the chord-length workaround as FW-1's lofting rule, or approve a fix to `phase0_cap_morph_fit.py`.
4. Build time (3.5 to 9 minutes, almost all in the cap code) and file size (about twice the Boundary's) are acceptable, or are reduced.

## Designer decisions, 2026-12-07

1. **Fin shape (G5): raked fins are accepted.** The designer accepted the raked fin the winglet law gives on a swept tip, after a picture comparing it with an upright fin. Fin size comes from cant, rise and the trailing-edge sweep inside the law's checks; the chord flag tolerance (decision 2) moves those figures.
2. **Chord flag: may get a tolerance.** The strict "chord decreases throughout" winglet flag may be given a tolerance; the value is to be proposed. For scale: the grid maxima fail by 0.7 mm or less one degree further, the approved request on an unswept tip by 0.2 to 0.6 mm, and Wing B at a 120 mm rise by 0.005 mm.
3. **Cap tier `fail` on the 127 and 134 mm fin tips (G7): being investigated.**
4. **Printed blunt trailing edges stay at or under about 0.65 mm.** Whether the 0.6 % rule holds (it comes from a SolidWorks Boundary refusal) is being checked, including whether the direct route has any such limit. Under the 0.6 % rule, 0.65 mm covers cap-start chords up to about 108 mm, so the 110 to 146 mm fin tips of the combined solve would be outside it; the spike built only 0.6 and 0.4 mm edges and does not show a lower limit for the direct route either way.
5. **`span_knots`, fix or workaround: not decided yet** (direct route condition 3).
6. **Direct STEP route accepted for FW-1,** conditional on the designer's SolidWorks import check (condition 1) and on the geometry being fine for CFD. The decision as given does not mention conditions 2 and 4.
7. **A leading-edge kink at the centre-section joint is acceptable (G3).** The three schema questions go to the Optimizer side, FW-0 item 4: the spar check keys `print_height` and `through_all_joints` (G18), the span's origin (G16), and the frame of the envelope boxes (G9).
8. **This write-up lives in both repositories,** here and in WingBuilder.
9. **The FW-1 implementation specification was approved on December 7.** Aircraft selection and changes to the approved geometry rules remain separate designer decisions.

## Open items and investigations in progress

- **Fin shape (G5): decided, raked fins accepted.** The six choices considered are in [GAPS.md §4.4](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/fw-gap-list/GAPS.md#44-what-this-means-and-the-choices): accept raked fins inside the flags, lower the cant, take the sweep out of the tip panel (about 8° or less), lower the whole wing's sweep (no WingBuilder change), change the law's edge rule, or use a different fin law. The last two change or replace an approved law. Whether any law-built fin meets W6 and W12 needs AVL on the exported shapes: 145 fins' sections, 73 of them passing all, are indexed in WingBuilder for FW-0 item 2.
- **Why the winglet law refuses a 90° cant** (investigation at the designer's request). Known so far: `WingletDefinition` refuses any cant not strictly between 0° and 90° (`phase0_winglet.py:530`), and the build refuses a parent edge that meets the fin's span direction at more than 85° in the front view (`:869-874`). On Wing B, 85° built with a raised leading edge and failed the chord flag; 88° was refused (with Stage 1's families; GAPS.md does not record the reason).
- **The chord flag tolerance value** (decision 2). It moves every fin-size figure above.
- **The cap tier `fail`** on 127 and 134 mm tips (decision 3). Those two shapes are blocked until it is understood. No cap was built or drawn in the probes, so whether caps on 58 to 146 mm tips look right is also open.
- **The trailing-edge rule** for the Boundary and the direct route (decision 4).
- **`span_knots`** (decision 5).
- **Direct STEP acceptance** (decision 6). The SolidWorks volume criterion failed on both cases. The route decision and CFD fitness remain open.
- **Printer fit of raked fins (G19)**: unresolved for the three longest fins, and whether such a fin can print standing on a corner was not examined.
- **The three schema questions** go to FW-0 item 4 (decision 7).
- **Not examined:** fins on a B-rep (no fin, cap, panel or elevon solid of the flying wing was made), a separate low-sweep tip panel, wing sweeps above 25°, cambered fin targets, toe outside −5° to +10°, and the spar check with a fin joint or capped end. The full list is in [GAPS.md §10](https://github.com/M0ooBot/Wing-Builder/blob/flying-wing/runs/fw-gap-list/GAPS.md#10-not-settled).

**Gate:** the designer approves FW-1's scope and its STEP route with the rest of FW-0 (master §4).
