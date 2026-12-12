# FW1 outer panel: regular-PLA slice against LW-PLA (2026-12-11)

Evidence for the spec-1 outer-panel rate (`fw1-regular-pla-outer-panel-v1`, see [DESIGN_RECORD spec 1](../../../designs/flying-wing-1/DESIGN_RECORD.md#spec-1-regular-pla-throughout-span-cap-13-m-2026-12-11)). The masses are Plane-Slicer G-code filament estimates, not weighed prints.

## What was sliced

- **Part:** candidate A's left outer panel from the fw1-005 export, `outer_panel_left.step`, sha256 `1f0e436ac78225d13e7c8dc7afe14fec4e21cc6e0eb1ab18e0bc2741356e5bc8` (9.5 MB, not kept here). It has no spar bore.
- **Slicer:** Plane-Slicer `2653488` (origin/main on 2026-12-11), run from a scratch worktree.
- **Segments:** two, tip down (span axis −x, up axis +y, 0.2 mm layers, 814 layers each): tip x 312.75–475.5 mm and root x 150–312.75 mm, each 162.75 mm. The segment split is for this estimate only; it is not the designer's CAD cut.
- **LW-PLA settings** (`*/lw.wingjob.json`): the UT27 v2.7 Section 1 job. PLA Aero template `p1s-pla-aero-textured` (density 1.21 g/cm³), `flow_ratio` 0.45, `solid_flow` 1.3333, hole and contour compensation 0.15 / 0.1, lattice pitch 20, skin overlap 0.25, 4 cap, 4 base, 2 roof and 2 floor layers, nose web 8 with the nose doubler (hairpin).
- **Regular-PLA settings** (`*/pla.wingjob.json`): the same geometry and lattice settings on Plane-Slicer's PLA Basic template `p1s-pla-basic-textured`. No `flow_ratio` in the job, so the template's 0.98 applies; `solid_flow` 1, compensations 0, the template's 220 °C nozzle temperatures and 1.26 g/cm³ density. The table also scales the result to 1.24 g/cm³.
- **One change to both:** `max_layer_change` 30 → 120 mm. The tip segment's LW-PLA build has a 50.44 mm dry layer change at the elevon notch (layer 263), which the default refuses; the other three builds stay under 30 mm (longest 0.43, 14.26 and 26.11 mm). The setting only permits the travel and has no mass effect.

## Results

Masses include the template's prime line.

| Segment | Projected area (m²) | LW-PLA (g) | LW-PLA (kg/m²) | Regular PLA (g) | Regular PLA (kg/m²) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tip, x 312.75–475.5 | 0.024551 | 18.05 | 0.735 | 39.24 | 1.598 |
| Root, x 150–312.75 | 0.029424 | 26.45 | 0.899 | 56.55 | 1.922 |
| Whole panel | 0.053975 | 44.50 | **0.824** | 95.79 | **1.775** (1.747 at 1.24 g/cm³) |

Regular PLA is 2.15 × LW-PLA. Almost all of the ratio is flow (0.98 against 0.45); the bead lengths match within 1 % (tip 441.7 / 444.1 m, root 637.6 / 640.1 m).

**Area basis.** `area.py` meshes the STEP (OCCT linear deflection 0.25 mm), projects every triangle onto the chord–span plane (XZ) and takes the union, clipped to each segment's x range ([area.json](area.json)). The elevon notch is not part of the panel solid, so it is excluded. This is the same basis as the UTAT LW-PLA preset ([UTAT_LWPLA_OUTER_PANEL.md](../../UTAT_LWPLA_OUTER_PANEL.md)), and the LW-PLA result (0.824) sits inside that preset's 0.72–1.02 band near its 0.85 expected value.

**Missing spar bore.** The STEP has no bore for the 6 mm tube. In the regular-PLA run a bead weighs about 0.088 g/m, so one wall loop round a ~6.2 mm bore through all 1628 layers is about 2.8 g a panel; about 3 g a panel is the allowance.

**Skin floor.** With `solid_flow` 1 every regular-PLA bead has the same flow, so each kind's share of bead length splits the mass. The skin is about 0.93 kg/m² on the tip segment (258.0 of 444.1 m) and 0.95 on the root (317.9 of 640.1 m). The lattice, caps, doubler and spurs add about 0.97 kg/m² on the 33–48 mm deep root segment and about 0.67 on the thinner tip.

## Retune before this rate is trusted

The regular-PLA job is the LW-PLA job with the filament swapped, not a tuned regular-PLA job:
- `solid_flow` 1 and compensations 0 are set; confirm them for a PLA Basic job rather than keep LW-PLA's foaming corrections.
- PLA temperatures: the template's 220 °C is used as is.
- A wider lattice pitch or narrower lattice lines, since regular PLA does not need LW-PLA's density; this is the main way down from the expected rate.
- About 17 % of the top-cap line length is over air ("airborne" in the summaries); check bridging in regular PLA.
- The 50 mm dry layer change at the notch needs a ruling for LW-PLA prints, where long dry moves string (Plane-Slicer D2, D40).
- Speed settings were copied from the Aero job (speed 50).
- Compare the G-code estimate against a weighed print.

## Preset

`fw1-regular-pla-outer-panel-v1` in `src/planeopt/mvp_inputs.py` (`SURFACE_MASS_PRESETS`) carries the spec-1 rate, **1.5 / 1.8 / 2.15 kg/m²** low / expected / high, provisional: expected is the slice at 1.24 g/cm³ (1.747) plus the bore walls (about 0.056), rounded to 1.8; at the template's 1.26 g/cm³ it would be about 1.83, low allows for the retune opening the lattice, high is about +20 %, as the LW-PLA preset's band ([DESIGN_RECORD spec 1](../../../designs/flying-wing-1/DESIGN_RECORD.md#spec-1-regular-pla-throughout-span-cap-13-m-2026-12-11)). The flying-wing workbook's `outer_panel` row was stamped with it by

```sh
uv run --locked planeopt apply-surface-mass-preset designs/flying-wing-1/workbook.xlsx outer_panel fw1-regular-pla-outer-panel-v1
```

The UTAT LW-PLA preset (`utat-lwpla-outer-panel-v1`) stays available for LW-PLA panels.

## Files

- `tip/`, `root/`: the four jobs (`lw.wingjob.json`, `pla.wingjob.json`), each build's output (`*.out.txt`: build log, layer warnings, `SUMMARY` and `WEIGHT` lines) and the root cut log. The section caches (`*.sections.json.gz`, ~0.7 MB each) and the STEP copies are not kept.
- `cutdrv.py`: builds a segment's section cache (`python cutdrv.py <step> <job> <workers>`).
- `run.py`: validates and builds a job, prints the summary and the G-code weight (`python run.py <job>`).
- `area.py`: the projected-area calculation (`python area.py <step> xz '[[lo,hi],...]'`).

## Re-running

The scripts are kept as run. `cutdrv.py` and `run.py` import Plane-Slicer from `/home/m0obot/repos/Plane-Slicer-pla`, a worktree since removed. To re-run: create a Plane-Slicer worktree at `2653488` at that path (or edit the `sys.path` line), put a copy of the STEP with the sha256 above beside each job (the jobs name it `outer_panel_left.step`), run `cutdrv.py` for each segment and then `run.py` for each job, using Plane-Slicer's Python environment. `area.py` needs OCP and shapely; Plane-Slicer's environment has both. Heavy steps one at a time.
