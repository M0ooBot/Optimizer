# Study 1 figures | How slowly can a flying wing fly?

Sixteen figures from the B19 low-speed study, 14 December 2026. Each image links a question to a test. The calculation at 8 m/s did not establish a safe flight speed. For a shorter article, start with figures 01, 02, 04, 05 and 07.

[Study report](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1) · [Reproduction scripts](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/tools/fw_study_1) · [Measurement sources and limitations](https://github.com/M0ooBot/Optimizer/blob/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/HOLDOUTS.md)

## 01 · Why did the warning arrive so early?

![B19 wing lift versus incidence at six speeds from 7 to 11.5 m/s](replay/b19-lift-vs-incidence.png)

In the 8 m/s panel the model raised its first local warning with only about 2.56–2.58 N of lift against a weight of 9.01 N. The warning marks a section calculation. It cannot tell us where the entire wing reaches maximum lift.

[B19 replay and data](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/replay)

## 02 · Where on the wing did it happen?

![Spanwise section utilization and confidence](replay/b19-span-utilization-confidence.png)

The most heavily used modeled section was roughly 80 mm from the centerline. The section angle reached the end of the 24° search window. The longer lookup was still rising. Model confidence and proximity to a physical stall are separate questions.

[Profiles, angles and confidence](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/replay)

## 03 · Does changing the airfoil model settle it?

![Common-flow and coupled NeuralFoil and XFOIL comparisons](sections/b19-source-substitution.png)

At the same local flow, NeuralFoil and XFOIL both produce the early warning with the shorter window. Letting XFOIL change the flow shifts the warning, but some section values are missing. NeuralFoil was trained on XFOIL results, so their agreement is not an independent physical check.

[Section calculations and unavailable points](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/sections)

## 04 · What did a real wing do?

![Measured FX 63-137 lift and model predictions by Reynolds number and direction](fx/replay/fx-replay.png)

On this rectangular wing, VSM met the proposed attached-lift error target at Reynolds number 100,000 and missed it at 80,000. Its apparent maxima lacked valid neighboring points on both sides. Preserve the measured up and down sweeps when reproducing this chart.

[Data and scoring](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/fx) · [Ananda, Sukumar and Selig, tunnel measurements](https://m-selig.ae.illinois.edu/pubs/AnandaSukumarSelig-2012-AIAA-2012-3026.pdf)

## 05 · Does the result carry over to tapered wings?

![Five S8036 taper ratios compared with independent wind-tunnel lift measurements](taper/s8036-lift.png)

Across five planforms and two Reynolds numbers, six of ten conditions met the proposed attached-lift target. Missing high-angle support limits what the curves can say about maximum lift. The tunnel points come from Figure 7 of the cited paper.

[Independent comparison](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/taper) · [Traub et al., Effect of Taper Ratio at Low Reynolds Number](https://doi.org/10.2514/1.C032559)

## 06 · How does pitch response change with speed?

![B19 symmetric elevon pitch response at matched initial circulation](replay/b19-symmetric-pitch-vs-speed.png)

Small positive and negative symmetric commands reveal how the computed pitch moment changes with speed and resolution. This local response cannot establish how much travel remains when the aircraft is trimmed.

[Numerical sensitivity study](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/replay)

## 07 · Can the airplane hold altitude and still maneuver?

![B19 vertical residual and finite pitch and roll changes across speed](controls/run/speed-diagnostics.png)

At 8 m/s the powered calculation comes close to vertical balance but still leaves a pitch imbalance and goes outside the aerodynamic data. The finite commands reveal what the model does. They do not establish recovery capability or a minimum controllable speed.

[Trim residuals, mixer limits and control evidence](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/controls)

## 08 · Which part of the planform is hardest to represent?

![B19 planform overlays against the frozen wing export](geometry/b19-planform.png)

Sharp changes in chord and sweep near the center and the curved fin cap make station placement important. Refining the mesh reduces geometric errors. It does not remove the large weight shortfall at the early warning.

[B19 geometry audit](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/geometry)

## 09 · How closely do the solver sections match the export?

![B19 section profiles and solver representations](geometry/b19-contours.png)

Solvers can use a thin surface for the flow calculation and a fitted section for local lift and drag. The two representations answer different questions. The reference here is the frozen design, with no measured B19 specimen.

[Section overlays and station differences](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/geometry)

## 10 · What does an elevon command move?

![Deflected B19 section shapes and hinge conventions](controls/b19-elevon-contours.png)

Rotating a surface about the exported three-dimensional hinge, deflecting a two-dimensional profile and shifting its effective angle produce different representations. The resulting moment depends on the chosen model.

[Deflection conventions](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/controls)

## 11 · What changes when a measured section is fitted?

![Measured MH45 contour, nominal profile, fitted shape and panel representations](mh45/contour-overlays.png)

The Charles Fox specimen has measured coordinates at midspan. Replacing just the aft portion with a smooth fit accounts for nearly all the modeled change in attached lift bias. The fitted section is a numerical variant of the measured surface.

[Geometry sensitivity](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/mh45) · [UIUC Low-Speed Airfoil Data, Volume 1, Appendix A](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf#page=287)

## 12 · Does agreement in lift imply agreement in drag?

![Common-contour MH45 predictions and measurements of lift and drag](sections/mh45-matched-contour.png)

This illustration shows one lift block and one drag block. Across the nine drag blocks, only 28 of 40 eligible observations had support from both models at matched lift. Keep missing points and wake scatter visible when interpreting the average error.

[Matched section scores](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/sections) · [UIUC Low-Speed Airfoil Data, Volume 1](https://m-selig.ae.illinois.edu/uiuc_lsat/Low-Speed-Airfoil-Data-V1.pdf)

## 13 · What do we know about the FX tunnel model?

![FX 63-137 specified contour and solver geometry](fx_geometry/audit/fx-geometry.png)

The 69 published section coordinates match the archived input. Fitting the section for the solver widens its vertical trailing-edge gap from 0.48 mm to about 0.59 mm. The actual printed wing was not surveyed at those points in the available records.

[Geometry audit](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/fx_geometry) · [Ananda thesis, Appendix A](https://hdl.handle.net/2142/42319)

## 14 · Could manufacturing variation account for the lift error?

![FX lift residuals across conditional geometry variants](fx_geometry/sensitivity/geom-residuals.png)

Changing thickness and camber within a displacement budget based on the quoted printing tolerance does not explain the full lift error at Reynolds number 80,000. The shaded range represents the shapes tested. It is not a statistical confidence interval.

[Variant definitions and residuals](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/fx_geometry) · [Tunnel article description](https://hdl.handle.net/2142/42319)

## 15 · How were the independent tapered wings reconstructed?

![Nominal S8036 planforms, reported drawing and solver geometry](taper/s8036-geometry.png)

The wing family shares an unswept quarter-chord line. The dimensioned mean chord and span set the nominal model. The printed outlines provide a consistency check, with limited precision and no measured surface survey.

[Reconstruction](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/taper) · [Traub et al., Figure 2](https://doi.org/10.2514/1.C032559) · [UIUC S8036 coordinates](https://m-selig.web.engr.illinois.edu/ads/coord/s8036.dat)

## 16 · How much does the swept-wing reference matter?

![NACA TN 2284 swept planforms and oblique section reconstructions](naca/geometry-overlays.png)

On the 45° swept wing, correcting the location about which pitch moment was reported mattered more than the tested tip and section refinements. This higher-Reynolds-number comparison concerns loading and pitching moment only.

[Reconstruction and loading comparisons](https://github.com/M0ooBot/Optimizer/tree/45e2e5f974d95fd80f646d36cf0b65e9deba1666/docs/studies/fw-study-1/naca) · [Hopkins, NACA TN 2284, Figure 2](https://ntrs.nasa.gov/api/citations/19930082940/downloads/19930082940.pdf#page=14)
