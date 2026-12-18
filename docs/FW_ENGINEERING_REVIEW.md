# Review a saved aircraft

Use this procedure when asked what works, what limits the aircraft, and what to change first. Keep the review separate from the saved verdict and the optimizer score. Review only the runs named in the brief. Never launch a solver, edit the aircraft or change a source record during review.

## Start from the aircraft

State the mission, priorities and constraints you used. Mark any assumed objective. Identify the design, saved revision, run IDs, solver methods and available coverage. Record the exact reads you make, including case, series, fields and pages. Cite the tables you inspected. Only claim to have seen an image if you opened it.

1. Call `list_results` for each run. Read every decision-relevant warning and follow its source links. Check failed, unrequested and unsupported cases as well as successful ones. Distinguish the status of the samples from the way a reported estimate was derived.
2. Call `get_design_geometry` for the saved revision. Locate planform breaks, sections, installed masses, CG, control edges and editable parameters. Check units, axes, bounds and coupled limits. Treat a missing parameter map as a limitation on what you can propose to edit.
3. Read `get_operating_point` and `get_solver_diagnostics` for the conditions that could change the recommendation. Check trim, residuals, travel and reserve in both directions, stability, inertia, power and installation. Identify the governing case and any missing prerequisite. Distinguish numerical closure, model support and physical validation.
4. Inspect the full-resolution loading and section utilization using `get_spanwise_data`. Continue to the last page. Check signs, strip widths, left and right commands, total force and coverage. Relate local peaks and changes to chord, twist, control edges, mesh and section limits. Inspect trends across speed, incidence, CG and commands even when the summary is clean. Use `get_plot` for orientation or cite the underlying tables if a plot is unavailable.
5. Before using `compare_distributions` or making a numerical comparison, check geometry, reference, axes, units, trim, controls, surface inclusion, atmosphere, initialization and the intended difference. State what is held fixed. Compare force over common physical span. Keep fins separate. Do not equate a section coefficient with force. Withhold a preference when missing support, unmatched conditions or uncertainty could reverse it.

## Give the designer a decision

Lead with strengths, the binding limitation and the first action. For each material concern, give the numerical evidence with units, location and source identifiers. Classify it as a confirmed error, suspicious observation, explained feature or insufficient evidence. Explain a plausible physical cause and a competing numerical explanation. Identify the smallest check that would distinguish them. Resolve a suspect calculation before designing around it. Keep unrelated advice available.

Prioritize one trial and give an alternative. Name the side, component, station, reference axis, parameter, baseline and proposed value or range, transition and fixed dimensions. Explain the mechanism, confidence, likely tradeoffs and why this experiment comes first. Consider coupled mass, CG, trim, stability, control reserve, drag, power and installation. Label a shape outside the editable model as a concept. Dimension it, name the missing capability and say how to test it. Never invent an input or predict a gain from a trial size.

For FW1 B retain the uncut aerodynamic and mass models. Record motor, thrust and disc stations, interference and the required relief. Overlap alone does not eliminate a candidate. W9 remains open for CAD and 15 mm post-cut disc clearance.

## Freeze the experiment and revisit the advice

Specify a baseline, isolated variants, matched conditions, inputs to recompute, metrics, governing cases and tolerances. State the success, regression and withdrawal criteria **before** looking at new results. A compatible investigation can add evidence about the same shape. A shape change requires a separate revision and evaluation. Keep that compute outside the review.

For each returned run verify parentage and the actual dimensions changed. Compare matching cases with before, after, signed delta, units, uncertainty and coverage. Identify newly binding constraints and distinguish expected effects from observed ones. Rate each proposal supported in the tested conditions, contradicted, inconclusive or untested. Leave a different edit untested against the original proposal. Revise the recommendation and list what would change it again.
