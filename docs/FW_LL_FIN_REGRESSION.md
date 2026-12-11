# Tip-fin lifting-line regression

[Optimizer issue #15](https://github.com/M0ooBot/Optimizer/issues/15) concerns the independent LL pitch diagnostic. Full-geometry AVL remains the pitch authority on finned candidates.

## Cause and correction

AeroSandbox 4.2.10 inserts cosine-spaced sections and rebuilds each section's chord frame from its neighboring leading-edge stations. The frame at an original blend station uses both original intervals. An inserted station next to it uses the direction of just one interval. The resulting jump at the original station produces a folded quadrilateral when the refined strip is narrow and its chord has finite twist. The local panel normal and bound leg then produce a backward projection of freestream onto the local chordwise direction. AeroSandbox multiplies the section Reynolds number by that signed projection and passes it to NeuralFoil before constructing the influence matrix. NeuralFoil's logarithmic Reynolds input yields NaN, which contaminates circulation and all three longitudinal coefficients.

The full-geometry flying-wing LL diagnostic now refines the original thin surface by interpolating its leading and trailing edges with the same cosine spacing. Original section edges remain fixed. AeroSandbox still handles airfoil blending, control inheritance, reflection, the vortex solve and the viscous model. The aircraft geometry, AVL lattice, reference dimensions and installed stops retain their original inputs. The bare-wing control calculation continues to use AeroSandbox's stock LL mesher.

The synthetic reproducer is a mirrored, constant-chord wing with a short blend into each canted fin, a NACA 0012 section and −2° twist. Its stock 16-strip mesh yields nonpositive Reynolds numbers while its corrected 8- and 16-strip meshes have positive projections. The fin-off control remains finite. The machine-readable report includes a lower-cant trial, both default and legacy vortex cores, and the nearest wake distance at the first invalid strip.

## Reproduction

Run in the locked project environment with AVL 3.52 on `PATH`. Supply the original Wing-Builder export directory `fw1-003-centre-long-nose-widest-tail15` for FW-1 candidate A. The script checks the section hash against its candidate manifest and records hashes for both inputs. It balances the same 0.700 kg, power-off load in all three models with the candidate's actual travel. This reference mass isolates the aerodynamic difference from equipment placement and installation loads.

```sh
uv run python -m tools.fw_ll_fin_regression /path/to/fw1-003-centre-long-nose-widest-tail15 \
  --output tools/data/fw_ll_fin_regression.json
```

The report uses one warm flight condition at 12 m/s. Each solver uses the bare main-wing reference area and MAC, with the full finned geometry for the primary comparison. The physical root leading edge is offset from the bundle datum by −35.191 mm in x. CG values 106 and 203 mm in this comparison are measured from the physical root leading edge. AVL's raw `Xnp` and the LL `neutral_point_x_m` are in bundle coordinates. The report also provides neutral points explicitly measured from the physical root leading edge.
