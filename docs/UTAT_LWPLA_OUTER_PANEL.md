# UTAT LW-PLA outer-panel mass preset

Use `utat-lwpla-outer-panel-v1` for comparable lattice-and-skin LW-PLA wing panels. The low, expected and high rates are **0.72, 0.85 and 1.02 kg/m²** of projected planform area in the panel's own chord–span plane. Use the area of all panels represented by the component row. Model separate items such as spars, elevons and hardware using their own mass inputs.

## Source estimates

| UT27 panel | Matching STEP export | Slicer mass (g) | Projected area (m²) | Estimated kg/m² |
| --- | --- | ---: | ---: | ---: |
| v2.7 Section 1 | `Export/v2.7/v2.7 Wing Section 1.STEP` | 24.24 | 0.03002 | 0.807 |
| v2.7 Section 2 | `Export/v2.7/v2.7 Wing Section 2.STEP` | 14.44 | 0.01609 | 0.898 |
| v3.0 Section 1 | `Export/v3.0/v3.0 Section 1.STEP` | 26.50 | 0.03002 | 0.883 |
| v3.0 Section 2 | `Export/v3.0/v3.0 Section 2.STEP` | 13.42 | 0.01582 | 0.848 |

The source records are `UT27 v2.7 weight breakdown.md` in UTAT UT27's `v2 Custom Slicer Wing` and `UT27 v3.0 weight breakdown.md` in `v3 Custom Slicer Wing`. The masses are Plane Slicer filament estimates from exported `.gcode.3mf` files. Calibration against weighed prints is still open.

The panel profile uses PLA Aero, tip-down orientation, the slicer's “0.75” flow preset (`flow_ratio` 0.45, `solid_flow` 1.3333), lattice pitch 20 and skin overlap 0.25. The v2.7 result used Plane Slicer `4f14741` on November 1, 2026. The v3.0 result used `a25509a` for Section 1 and `86c83c3` for Section 2 on November 13, 2026. The v2.7 Section 2 mass includes a 1.44 g PLA Basic tab. Its v3.0 counterpart uses PLA Aero. The v3.0 Section 1 export incorporates a custom servo bay. The table covers the body sections and their tabs. The separately printed ailerons, their brims and the carbon rods have separate estimates in the source records.

The areas are the union of tessellated STEP triangles projected onto the CAD chord–span plane (XZ). Refining the OCCT linear deflection from 0.25 mm to 0.08 mm changed each area by less than 0.01%. The expected rate rounds 78.60 g divided by 0.09195 m² to 0.85 kg/m². The low and high rates extend the observed 0.807–0.898 kg/m² range to allow for differences in panel geometry, print settings and segmentation. The interval is an engineering estimate.

## Apply it to a study

Set the intended row in the workbook's `Parts` sheet to `mass_model` = `surface`, `rate_unit` = `kg/m^2`, and the design's appropriate `geometry_key`. Then apply the preset using that row's `component_id`. The example below applies it to the flying-wing outer panels; since spec 1 (2026-12-11) that design's panels are regular PLA and its workbook uses `fw1-regular-pla-outer-panel-v1` instead.

```sh
uv run --locked planeopt apply-surface-mass-preset designs/flying-wing-1/workbook.xlsx outer_panel utat-lwpla-outer-panel-v1
```

The command updates the selected row of the `.xlsx` in place. Pass a copy of the workbook if you want to retain its current estimate. Runs archive the three literal rates and the versioned source with the results. For flying-wing checks that use workbook-bound spar or installation evidence, supply WingBuilder evidence tied to the edited workbook. To use design-specific estimates, edit the rate cells and source in that workbook. When a measured mass and measurement source are present, the measurement takes precedence. Use a separate estimate for regular PLA and for parts with a substantially different construction. For regular-PLA panels like the flying wing's, `fw1-regular-pla-outer-panel-v1` (1.5, 1.8 and 2.15 kg/m², provisional) is the [FW1 slice estimate](evidence/fw1-regular-pla-slice/README.md).
