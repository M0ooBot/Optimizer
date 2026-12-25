# Geometry audit and AVL runs for the B19 pitch offset

B19, neutral elevons, 12 m/s, moments about the archived CG. Cm is on the MAC, nose up positive. "At matched lift" means CL 0.306, the archived flow5 neutral point, where AVL gives Cm +0.0284 and flow5 gave −0.0008.

**The flow5 deck is a faithful translation. The largest single cause found is in the AVL deck: the `CLAF` cards.** AeroSandbox writes `CLAF = 1 + 0.77 t/c` on every section. Setting them to 1 moves AVL's Cm by −0.0153 at matched lift, about half of the −0.0292 offset, and moves its static margin from 5.3% to 7.5%. flow5 gives 7.4%.

## Pitch budget at matched lift

| Case | Zero-lift incidence | Cm at zero lift | Incidence | Cm | dCm/dCL | Change in Cm |
|---|---:|---:|---:|---:|---:|---:|
| AVL as archived | 2.63° | +0.0438 | 5.95° | +0.0284 | −0.053 | 0 |
| AVL, `CLAF` 1 | 2.47° | +0.0356 | 6.01° | +0.0131 | −0.075 | −0.0153 |
| AVL, sections moved to their inviscid thick values | 2.40° | +0.0373 | 5.72° | +0.0130 | −0.082 | −0.0154 |
| AVL, sections moved to 8 + 8 uniform-panel values | 2.11° | +0.0259 | 5.42° | +0.0065 | −0.066 | −0.0219 |
| AVL, sections moved to 24 + 24 uniform-panel values | 2.19° | +0.0315 | 5.50° | +0.0093 | −0.075 | −0.0191 |
| AVL on the surface flow5 builds | 2.62° | +0.0427 | 5.93° | +0.0273 | −0.053 | −0.0010 |
| flow5 thick 48 × 8 | 1.77° | +0.0223 | 5.21° | −0.0008 | −0.074 | −0.0292 |
| flow5 thick 48 × 24 | 2.01° | +0.0280 | 5.33° | +0.0034 | −0.079 | −0.0250 |

The "sections moved" rows replace AVL's section values, they do not add to the `CLAF` row. The flow5 rows are from the [flow5 runs](../flow5/README.md). Adding the as-built surface to the matching uniform-panel row leaves **−0.0063 unexplained at 48 × 8 and −0.0049 at 48 × 24**, with about 0.2° of incidence. [All rows](../avl/budget.csv)

## Why CLAF matters here

AVL applies `CLAF` by moving each control point aft. With one chordwise panel that only raises the lift slope. With several it also moves the section's aerodynamic centre forward and reads the camber slope further aft, where this section is reflexed. In two dimensions, at station 108:

| Method | Zero-lift incidence | Cm0 | Lift slope | dCm/dCL about quarter chord |
|---|---:|---:|---:|---:|
| Lattice, `CLAF` 1, 12 panels | −0.337° | +0.0069 | 6.28 | 0 |
| Lattice, `CLAF` 1.10, 12 panels | −0.181° | +0.0139 | 6.92 | +0.025 |
| Lattice, `CLAF` 1.10, 384 panels | −0.182° | +0.0138 | 6.92 | +0.025 |
| Vortex panels on the real contour | −0.420° | +0.0068 | 6.92 | −0.010 |

The lift slope is right and the moment is not, and more panels do not change that. [Lattice series](claf.csv)

## Translation audit

- [Rebuilding](flow5_surface.py) the deck by flow5's own rules reproduces its 48 exported trailing-edge midpoints to better than 0.001 µm. That export covers the trailing edge only. The contour rules come from reading the source.
- The twist pivot, the trailing-edge realignment and its sign are right. At the 30 sampled stations incidence is within 0.002° and chord within 0.15 mm. A 4.77° elevon moves the trailing edge down 6.4 to 7.1 mm, matched within 0.01 mm vertically and 0.5 mm laterally.
- Repanelling to 151 points moves the contour by at most 0.00007 chord. It changes zero-lift incidence by 0.003° and Cm0 by 0.0001.
- Between sampled stations the worst errors are 0.10° of incidence on the wing (station 137) and 0.21° on the fin (station 181).
- The quarter-chord height correction is applied along z. On the canted fin it should follow the section normal, which misplaces the fin by up to 2.3 mm. Incidence is unaffected.
- flow5 adds contour heights along the *untwisted* panel normal, so a twisted section is sheared. At the 5.9° washout of station 142 this adds 0.0014 chord of apparent camber, −0.0024 in section Cm0 and −0.014° in zero-lift incidence. This is flow5's behaviour, not a deck error.

Solving the whole as-built surface in AVL gives the combined effect: −0.0010 in Cm at matched lift. [Per station](geometry.csv)

## What AVL sees

The writer puts all 191 stations in the deck, each with its own 99-point `AFILE`. All 382 section files and every numerical line match the archived M2 deck. AVL fits a spline, takes 50 mean-line points, resamples the slope at 50 even stations and reads it at the control points. Against the true mean line the slope is within 0.15° aft of 5% chord, including the reflex. It is about 14° too steep at 1% chord, where it carries almost no weight. The camber input is sound. [Slopes](camber-slope.csv)

## Section table

| Station | y (m) | AVL camber, thin | AVL lattice as run | True mean line, thin | Panels, source contour | Panels, flow5 contour | Uniform panels, 8 + 8 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0 | −0.33° / +0.0055 | −0.20° / +0.0130 | −0.34° / +0.0068 | −0.43° / +0.0065 | −0.43° / +0.0064 | −0.69° / −0.0054 |
| 55 | 0.050 | −0.33° / +0.0054 | −0.20° / +0.0129 | −0.33° / +0.0069 | −0.43° / +0.0066 | −0.43° / +0.0065 | −0.69° / −0.0054 |
| 108 | 0.123 | −0.33° / +0.0055 | −0.19° / +0.0134 | −0.34° / +0.0068 | −0.42° / +0.0068 | −0.42° / +0.0067 | −0.70° / −0.0053 |
| 131 | 0.239 | −0.33° / +0.0054 | −0.20° / +0.0131 | −0.33° / +0.0068 | −0.41° / +0.0069 | −0.42° / +0.0068 | −0.69° / −0.0054 |
| 142 | 0.474 | −0.33° / +0.0055 | −0.20° / +0.0128 | −0.33° / +0.0068 | −0.40° / +0.0070 | −0.41° / +0.0070 | −0.68° / −0.0056 |
| 166 | 0.587 | −0.17° / +0.0027 | −0.11° / +0.0059 | −0.17° / +0.0034 | −0.19° / +0.0037 | −0.19° / +0.0037 | −0.33° / −0.0031 |
| 184 | 0.634 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

Each cell is zero-lift incidence and quarter-chord Cm0. The [panel code](panel2d.py) matches an exact Karman–Trefftz section to 0.0001 in CL and Cm. [All routes](sections.csv)

The last column is a two-dimensional stand-in for flow5's element type, **not** flow5's scheme. It loses this section's nose-up Cm0 at 8 panels per side. It never recovers the right value while the blunt trailing edge is closed over the last panel, as flow5 does: Cm0 settles at +0.0021 instead of +0.0068. Spreading that closure along the chord restores convergence. That is worth testing in flow5 itself. [Series](trailing-edge.csv)

## Checks and limits

- The archived M2 trim is reproduced to every printed digit with the pinned executable from `avl-evidence.tar.gz`. The installed `~/.local/bin/avl` is a different build and is **not** used: it is 0.0003 low in CL on the same deck and slightly asymmetric.
- Six chordwise panels change Cm by 0.00105, just over the 0.001 gate, so every AVL result uses 12. AVL crashed at 24 panels, which exceeds its 5,000-vortex limit.
- AVL keeps its lattice flat and puts twist only in the normals. A [separate lattice](../avl/true_twist.py) with the chords really turned changes Cm by only +0.0004, so that is not the missing part.
- Part of the remainder is probably three-dimensional thickness and fin interference. With no camber or twist, flow5 thick still has a zero-lift Cm of −0.003, where a thin lattice gives 0. This was not isolated.
- The "sections moved" rows are strip estimates. They carry two-dimensional differences into AVL and ignore sweep and thickness interaction.

## Replay

Each script states its command and inputs. Order: `export_source.py` (only to rebuild `b19-source.npz`), `../variants.py`, `../avl/run_avl.py`, `geometry.py`, `panel2d.py`, `sections.py`, `claf.py`, `trailing_edge.py`, `../avl/run_adjusted.py`, `../avl/true_twist.py`, `../avl/budget.py`.
