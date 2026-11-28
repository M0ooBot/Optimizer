# MVP-0 WingBuilder geometry

WingBuilder can generate a parameterized wing and a single straight hinge from its SD7037 seed. The current study workflow cannot author an arbitrary aircraft from scratch or supply the two physical ruddervators and candidate-linked spar evidence required by the trial. The adapter builds a continuous AeroSandbox wing from the checked-in Wing B blend and also runs a plain taper derived from WingBuilder's baseline.

## Capability at the inspected revision

| Capability | What the committed code provides | Smallest change for the trial |
|---|---|---|
| Wing from planform parameters with ailerons | `SurfaceDefinition` accepts chord, span, sweep, rake, rise, twist, station fractions and one straight hinge. `phase0_shape` edits a named parent, locks its wing root placement, root chord and projected span, locks the tail root placement and chord, and seeds the study with a fixed SD7037 profile. It writes the outlines, hinge and guide curves. The tapered test changed only tip chord and checked the hinge's physical fit. The schema stores one mirrored hinge without side, control sign, travel or mixing. | Add a candidate creation entry point that accepts explicit root placement, span, chords and a stock airfoil reference for each surface. Keep the current edit operation. Export the generated section placements and hinge geometry with the candidate revision, and give the two physical ailerons stable IDs and recorded travel/sign. |
| V-tail and ruddervators | Fully linear rise on a `parallel` section surface can place the leading edge on a straight V, but the source section planes stay spanwise-parallel. `front_normal` with nonzero linear rise is rejected to protect the locked root plane. A single `tail.hinge` cannot describe independent physical sides or their commands. | Add an explicit installation rotation about the aircraft longitudinal axis for each tail half, applied to the section frames and the hinge. Allow mirrored design dimensions with separately identified port and starboard ruddervators, each with a hinge, positive direction, travel and mixing. |
| Straight carbon-tube check | `phase0_spar` takes a supplied STEP and searches a straight round channel. Its Wing B solver expects one solid with two constant-X end faces including a root at X = 0, and its section sampler expects one spanwise BSpline skin. The normal workflow uses a 6.4 mm diameter channel and a 1.0 mm exterior wall threshold. The committed longest-spar evidence for the **unblended** Wing B parent gives a 6.0 mm stock diameter, 6.4 mm bore, verified axis and 430.4405 mm length. Its recorded input checksum matches the committed parent STEP. | Bind an approved carbon tube stock and installed axis to the candidate and make the bore allowance and wall requirements explicit. Let the verifier consume closed candidate geometry with named root and joints, without the Wing B face assumptions. Verify one straight tube from the root across every print joint into the tip piece. Record installed stock, axis and length, minimum full-diameter tip engagement, each piece's build height, channel-wall margin, pass/fail and the input checksum. The saved parent audit and open-shell adapter probe provide no R8 result for a future candidate. |
| Continuous blended winglet | The separate blended-winglet generator continues Wing B's placement, twist, section orientation and profile beyond the join. The checked-in open STEP contains the resulting main skin, winglet skin and blunt trailing-edge strip. The rounded closure is outside this fixture. Its generator and loft are separate from `ShapeDefinition`. | Make the winglet part of the same versioned candidate export as the wing, with the open analysis span and manufactured tip closure identified. |

Sources at WingBuilder commit `24c3f95405426ee9f28f1cef9e611313841f9d1c`. [Phase 0 geometry](https://github.com/M0ooBot/Wing-Builder/blob/24c3f95405426ee9f28f1cef9e611313841f9d1c/src/planeopt/phase0_geometry.py), [MCP operations](https://github.com/M0ooBot/Wing-Builder/blob/24c3f95405426ee9f28f1cef9e611313841f9d1c/tools/phase0_mcp.py), [spar solver](https://github.com/M0ooBot/Wing-Builder/blob/24c3f95405426ee9f28f1cef9e611313841f9d1c/src/planeopt/spar.py), [verified parent spar](https://github.com/M0ooBot/Wing-Builder/blob/24c3f95405426ee9f28f1cef9e611313841f9d1c/runs/wing-b-spar/longest-spar/boundary-verified/result.json).

## Fixtures and adapter

- **Wing B** uses the redistributed Wing B definition and the approved 60 mm rise, 75° cant, 2° toe-out blended recipe. Its sampled airfoil varies from blunt SD7037 to a symmetric 10%-thick tip, retaining a 0.4 mm trailing edge. The checked-in `open-skins.step` has SHA-256 `4506474a9c15d59e3ac828935916056e8169960c70e3696a70aa39ab218ae10a`. The 600 mm projected half-span used to design the winglet includes a 12 mm allowance along the tip tangent for a future cap. The analysis ends at the last physical skin section in the STEP. [Wing B blended baseline](https://github.com/M0ooBot/Wing-Builder/tree/24c3f95405426ee9f28f1cef9e611313841f9d1c/runs/winglet-b/stage1/tuning/baseline), [open-shell readback and STEP](https://github.com/M0ooBot/Wing-Builder/tree/24c3f95405426ee9f28f1cef9e611313841f9d1c/runs/winglet-stress/parent-change).
- **Plain taper** uses WingBuilder's checked-in straight layout as the parent. The sole change is a 125 mm tip chord. The result has a 200 mm root chord, 600 mm half-span, zero sweep, rise and twist, and the seed SD7037 profile. The script lofts the derivative with WingBuilder's offline OCCT fallback. Both aircraft use the same conventional horizontal Phase 0 tail, with its own fallback loft. [Phase 0 baseline](https://github.com/M0ooBot/Wing-Builder/blob/24c3f95405426ee9f28f1cef9e611313841f9d1c/aircraft/phase0_shape_study/baseline.json), [OCCT fallback](https://github.com/M0ooBot/Wing-Builder/blob/24c3f95405426ee9f28f1cef9e611313841f9d1c/src/planeopt/phase0_evidence.py).

The [spike runner](../tools/mvp_geometry_spike.py) archives the two source revisions into a temporary directory and samples geometry in a subprocess so the two repositories' `planeopt` packages stay separate. Airfoil Converter is pinned to `d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105`. The [adapter](../src/planeopt/wingbuilder.py) maps the legacy coordinates to AeroSandbox metres as `(-Z, -X, +Y) / 1000`. Each plane has one symmetric wing and one symmetric tail. Wing B's blend is part of the same wing object as the parent, with one shared station at the join. The adapter retains the section leading edges, chord lengths and individual airfoil coordinates. It fits section twist by projecting each source chord direction into AeroSandbox's native frame. AeroSandbox sets that frame from neighbouring leading edges, which can differ from the source section plane even at a sampled station.

The runner samples at most 25 mm apart along the parent projected leading-edge guide and at most 5 mm apart along the winglet leading-edge arc in front view. Source rib, bend-law, hinge and join boundaries are inserted explicitly. Each panel whose inboard station lies in the half-open hinge interval carries that station's projected straight-hinge fraction. The outboard boundary is an explicit section with no active control, so the solver stops at the physical hinge endpoint. The plain wing has 12 controlled intervals and Wing B has 16, all within 270–510 mm of the parent guide. The tail has 10 controlled intervals within 28.20–204.45 mm. WingBuilder's sharp-profile hinge clearances for the plain wing and tail are 3.276 mm and 2.696 mm. AeroSandbox 4.2.10 lifting line uses the inboard section's control on each panel. AVL's writer can repeat control cards at shared stations. An AVL authority run on this representation needs a separate export fix or validated mapping. The neutral AVL probe clears control cards on a copy of each airplane and uses one spanwise panel per station interval and four chordwise panels. The wrapper's default of 12 spanwise panels per surface failed on the dense mesh.

## Measured geometry

The sampled distance goes **from the AeroSandbox outer skin to the nearest point on the STEP skin**, in millimetres. It samples both reconstructed airfoil skins using 21 cosine-distributed points per side, at every analysis section and halfway between each pair. The comparison includes section thickness on both sides. Root and tip face interiors and control-cut side walls are outside the measurement. The extrema are sampled maxima. The corresponding rib placement error compares the same profile coordinates in the two frames at analysis stations. That metric isolates section placement without the spanwise interpolation or STEP fitting errors.

| Surface | Analysis sections per half | STEP distance samples | Maximum distance to STEP skin (mm) | Maximum corresponding rib placement error (mm) |
| --- | ---: | ---: | ---: | ---: |
| Plain tapered wing | 28 | 2,255 | 2.23 × 10⁻⁷ | 2.84 × 10⁻¹⁴ |
| Wing B with blended winglet | 58 | 4,715 | 1.016 | 3.239 |
| Horizontal tail | 15 | 1,189 | 1.17 × 10⁻⁷ | 1.14 × 10⁻¹³ |

Wing B joins its blend 526.202 mm outboard. The largest nearest-skin distance is at the root, where the native AeroSandbox root plane follows the first panel's dihedral and the source plane is spanwise-parallel. The STEP starts at the root of the physical half-wing. The corresponding-rib result measures a different quantity and captures section-frame displacement along the surface as well as across it. The winglet fit should be considered when setting an analysis-geometry error allowance or selecting a representation for subsequent candidate work.

At 12 m/s and 4° angle of attack with zero deflection, all three solvers returned finite, positive lift. These are untrimmed geometry smoke checks using AeroSandbox's default geometry reference dimensions. The VLM and AVL used four chordwise panels, and each solver used one spanwise panel per adapter interval. See the separate [AVL control and matched-lift evidence](MVP_SPIKE_AVL.md).

| Aircraft | VLM CL | Lifting line CL | AVL CL |
| --- | ---: | ---: | ---: |
| Plain tapered wing and horizontal tail | 0.60949 | 0.72677 | 0.67981 |
| Wing B with blended winglet and horizontal tail | 0.75281 | 0.81581 | 0.88108 |

## Reproduce in WSL

From `~/repos/Optimizer-mvp`, with both pinned commits present in the sibling clones. The verified run used AeroSandbox 4.2.10 and CadQuery 2.8.0.

```sh
uv sync --locked --all-extras
.venv/bin/python -m pytest -q tests/test_wingbuilder.py tests/test_geometry_export.py
OPENBLAS_NUM_THREADS=1 .venv/bin/python tools/mvp_geometry_spike.py \
  --wingbuilder ~/repos/Wing-Builder --converter ~/repos/Airfoil-Converter \
  --avl-executable ~/.local/bin/avl --workers 8
```

The archives are read from Git objects and leave the source checkouts untouched. The AVL option is only needed to repeat the neutral AVL probe. STEP projection defaults to four worker processes. The eight-worker run above took roughly seven minutes in WSL, with about 0.6–0.9 GiB resident per worker observed during the projection. Lower the count on a memory-constrained host.
