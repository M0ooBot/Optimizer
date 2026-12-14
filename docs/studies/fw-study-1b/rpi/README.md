# Swept and tapered RPI wing specimens

The five Figure 2 columns cover two rectangular and three tapered NACA 0015 wings tested at mean-chord Re 247,500. Reconstruct the wing using the 127 mm mean chord, 254 mm reflection-plane semispan, Table 1 taper and leading-edge sweep and Figure 1's edges. The 0.508 m mirrored span gives 0.064516 m² reference area. Fix the baseline geometric MAC and root quarter-chord moment datum across each geometry pair. The solver and paper both use geometric model incidence for this diagnostic. A root mirror models the reflection only. The experimental wind tunnel used a solid fence starting a boundary layer 250 mm upstream, a wing mounted at mid-height and turbulence below 0.2%. Tip finish, exact wall boundary-layer shape at the wing, local incidence setting and a manufactured airfoil coordinate survey are unavailable. [Neal et al., pp. 2–4, Figs. 1–2 and Table 1](https://arxiv.org/pdf/2308.12442)

The nominal outline uses the published taper and LE sweep. The second outline derives taper from Figure 2's LE and TE sweeps, holding mean chord and span fixed. Figure 2 prints 8.2° trailing-edge sweep on the last model and Table 1 gives 8.3°. The nominal geometry gives 8.2604° here. For the two other tapered models, the alternate drawing angles imply taper 0.267949 instead of 0.269, and change outer quarter-chord x by −0.0415 mm and outer TE x by −0.1659 mm. The 35.8° model's corresponding changes are −0.0342 and −0.1367 mm. The nominal and alternate rectangular outlines agree. The section uses a symmetric analytic NACA 0015 with an open 0.00315c trailing edge and zero twist. The measured profiles and true tip cap are unknown. The plotted fit shows the normalized NeuralFoil input using that nominal section. [Geometry stations](rpi-geometry-stations.csv) · [Case hashes, anchors and actual VSM geometry](rpi-cases.json)

![RPI nominal and angle-derived outlines, with the nominal and effective section contours](rpi-geometry.png)

## Method C numerical event

Each geometry and rounding variant used 32 rib-aligned VSM panels per half-wing and a fresh 0→22° ascending 1° sweep. There were 230 attempts, of which 222 converged, 158 passed the final operating polar screen, and 149 also had complete section-peak support. No track produced a supported, connected positive-to-nonpositive same-strip peak-angle passage. The experimental onset descriptions are retrospective. They identify oil-flow reversal topology at reported angles in 2° steps and, on some specimens, a coarse span interval. On the two swept tapered columns the first image is already reversed, leaving onset left-censored. A model section peak and the spatial observation measure different events. Without a supported model event the comparisons remain unresolved. [Raw strip and case records](rpi-C-records.jsonl.gz) · [Event outcomes](rpi-C-events.json) · [Experimental interval register](../RPI.csv)

The geometry rounding comparison paired 79 of 115 tested angles against a numerical state that passed both operating screens. The largest absolute CL change from the alternate outlines was 0.000132, on the zero-sweep taper 0.269. The alternate last tapered outline moves the supported peak screen at one or more angles without resolving a passage. This small drawing-consistency check cannot attribute differences to the as-built shape, especially in the missing spatial onset regions. [Condition comparison ranges](rpi-C-rounding-summary.json) · [Matched numerical states](rpi-C-rounding-deltas.csv)

## Reproduce

Use the exact linked source PDF and the pinned Study 1 environment. Run geometry before the experiment. The geometry command supplies the same nominal and alternate case IDs to A, B and C and verifies the PDF hash.

```powershell
$env:PYTHONPATH = 'src;tools/aero29/adapters'
& $py -m tools.fw_study_1b.rpi.geometry --paper $nealPdf --fixtures $rpiFixtures --output $out
& $py -m tools.fw_study_1b.rpi.run --fixtures $rpiFixtures --output $out
& $py -m tools.fw_study_1b.rpi.reduce $out
```
