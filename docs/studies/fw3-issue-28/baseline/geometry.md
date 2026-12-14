# B19 centre geometry and loading

The LL centre trough appears when the curved centre planform is restored. With the outer wing held fixed, changing from a constant-chord centre continuation to the exported chord and sweep reduced LL's share within ±150 mm from 43.67% to 23.46% at 4°. The AVL share moved from 52.70% to 51.77%. At common CL 0.20 the corresponding changes were 44.10% to 19.41% in LL and 47.21% to 46.01% in AVL. The planform change also increases area from 0.22338 to 0.25577 m². The centre planform probe couples chord, area and sweep. [Scorecard](p06-scorecard.json) · [Matched neutral CL](b19-neutral-matched-cl.json)

![Neutral geometry and span-loading comparison](b19-neutral-geometry-loads.png)

| Cumulative geometry | LL within ±150 mm at 4° | AVL within ±150 mm at 4° | LL within ±150 mm at CL 0.20 | AVL within ±150 mm at CL 0.20 |
|---|---:|---:|---:|---:|
| Constant chord and sweep inboard continuation | 43.67% | 52.70% | 44.10% | 47.21% |
| Exported centre chord and sweep | 23.46% | 51.77% | 19.41% | 46.01% |
| Exported centre airfoil sections | 23.49% | 51.79% | 19.38% | 46.03% |
| Exported bare wing with incidence restored | 25.20% | 52.96% | 20.58% | 47.82% |
| Exported full wing with blends and fins | 23.36% | 55.37% | 17.97% | 44.78% |

All 100 planned LL/AVL states solved at 0°, 2°, 4°, 6° and 8°, with neutral controls and with the saved +4.86756° symmetric command. Angle, speed and flow were fixed at the issue conditions, with moment reported at the saved forward CG. Each bare geometry kept the same outer section stations and profiles. The constant centre extends the panel-joint chord, chordwise position, incidence and profile back to the centreline. The next shape restores the centre planform while keeping joint-equal incidence and profiles. Restoring the exact exported airfoils changes centre thickness and camber together. The last bare step restores the exported incidence field. The fins extend the geometry and contribute to whole-aircraft force while the reference area and MAC stay those of the main wing. The variants are aerodynamic probes. The archived model remains uncut and mass is excluded from these force-coefficient sweeps. [Raw geometry and strip forces](p06-raw.tar.gz)

At the cruise command and matched CL 0.20, the same centre planform change moves LL's ±150 mm share from 34.18% to 15.66%, with AVL at 37.55% and 37.47%. Restoring the profiles contributes less than 0.04 percentage points to either solver's neutral central share at 4°. Changing the incidence or adding the fins modifies loading and trim moments and leaves the main centre-load discrepancy in place. The stronger sensitivity to the central planform in LL persists across controls and both comparison bases. The solver comparison leaves the physical source of that sensitivity open. [Matched CL with cruise elevon command](b19-cruise-command-matched-cl.json)

![Geometry series with saved elevon command](b19-cruise-command-geometry-loads.png)

At matched CL 0.20, the constant-chord continuation carries 2.460 N and the restored centre planform carries 2.817 N because the reference areas differ. A second comparison interpolates each sweep to the same **2.75 N total lift**. In the neutral case, restoring the centre planform reduces LL's ±150 mm share from 42.95% to 19.51%, while AVL gives 46.21% for both. At the saved elevon command, the same change gives 34.24% to 15.66% for LL and 37.57% to 37.46% for AVL. All ten sweeps per command bracket 2.75 N. Their CL values are 0.224 for the smaller constant-chord planform and 0.195 for the restored planform. [Neutral matched force](b19-neutral-matched-force.json) · [Matched force with cruise elevon command](b19-cruise-command-matched-force.json)

Each figure includes the secant strip-force slope versus aircraft CL across the five angles, along with raw 4° strips the normalized distributions at matched CL 0.20, and dimensional strips at matched force 2.75 N. The interpolation uses neighboring monotonic states and divides by the corresponding total. These sweeps use LL4 and 6 AVL chordwise panels with the production span allocation. The [baseline](README.md) gives the separate LL8/16 and AVL12 audit. Full-geometry AVL strip integration uses FSB vectors so the output closes to the total in global wind axes. Reported W7 and mesh refinement cover separate experiments.

At neutral 4°, AVL’s lift changes from 1.85296 to 1.87759 N when increasing chordwise panels from 6 to 12 at 154 strips per half. Its ±150 mm share changes from 52.96% to 52.80%. Increasing span strips from 154 to 179 per half at 12 chordwise panels gives 1.88589 N and 52.81%. The LL8/16 and vortex-core sweeps are in the [baseline](README.md). A +1° symmetric command at 4° raises aircraft CL from 0.11249 to 0.12562 with LL4 and from 0.13156 to 0.14697 with AVL6. The nose-up Cm decreases by 0.00251 and 0.00375 respectively about the same CG. The opposite halves agree to numerical precision. [Mesh and sign summary](mesh-and-sign-summary.json) · [Raw checks](p06-refinement-raw.tar.gz)

Run from the checkout root using the [pinned environment](README.md).

```bash
python -m tools.aero29.baseline.geometry_sweep --avl /path/to/avl --out /path/to/new-p06
python -m tools.aero29.baseline.refine --avl /path/to/avl --p06 /path/to/new-p06 \
  --bundle /path/to/new-p06/frozen/inputs/designs/flying-wing-1/geometry/b19 \
  --out /path/to/new-refinements
```

To regenerate both comparisons from the archived P06 outputs, unpack `p06-raw.tar.gz`, then pass that directory as `--reduce-existing` in place of `--avl`. The reduction uses the frozen candidate and saved strips.
