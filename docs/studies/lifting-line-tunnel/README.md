# Does our lifting-line model predict pitch stability on aircraft with a tail?

**Method, committed before any comparison was computed.** The results follow in later commits. This is not a blind study: the tunnel results and the errors of AVL and flow5 were known when it was set up.

- **What runs.** `planeopt.mvp_flight.LongitudinalModel.loads`, the function behind trim and static margin for wing-and-tail candidates. It runs AeroSandbox's lifting line with NeuralFoil sections and adds `aero.fuselage_cm_alpha`, factor 0.9. Wings are built by `wingbuilder.build_wing`. Nothing in `src` is changed or rewritten.
- **Cases.** Those of the [wing and tail study](../tailed-tunnel/README.md), with its geometry, measurements, wall upwash, Mach factor of 1.05, moment points and fit interval. The code is imported from there, and must first reproduce that study's AVL numbers.
- **Headline mesh.** The evaluator's own: 4 strips between stations, core radius 1e-6 m. Check mesh: 8 strips. Meshes of 1 and 2 strips and a core of 1e-8 m are run on seven cases, and 16 strips on the four without the elliptical tail. There the narrowest strips at 16 are a micron wide, some point backwards, and the solver returns nan.
- **Stations.** Four per interval of the source geometry. With the source stations alone AeroSandbox makes the Report 678 wing up to 0.2% of chord too thin, and the read-back fails it.
- **Fin.** Left out. A candidate has a wing and one tail, so the evaluator has no place for it.
- **Turned V-tails.** `build_wing` cannot hold them exactly: the trailing edge slides along the span, by 17 to 40 mm at the root. These five are reported apart from the rest. A variant with the quarter-chord line in the right place shows how much it matters.
- **Read-back.** Every solve is checked against the source JSON from the panels that were solved. A miss stops the run. [Proof that it catches wrong aircraft](readback-proof.csv).
- Nothing is tuned after the comparison.
