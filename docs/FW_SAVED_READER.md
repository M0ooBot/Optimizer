# Inspect saved flying-wing evidence

Pass the design folder and a saved run ID to the same reader used by the MCP server and Plane UI.

~~~python
from pathlib import Path
from planeopt.fw_results import inspect_saved, list_saved_runs

design = Path("designs/flying-wing-1")
run_id = list_saved_runs(design)["runs"][0]["run_id"]
catalog = inspect_saved(design, run_id, "list_results")
dataset = catalog["series"][0]

page = inspect_saved(
    design, run_id, "get_spanwise_data",
    case_id=dataset["case_id"], evidence_id=dataset["evidence_id"], limit=64,
)
~~~

Keep the run directory together when copying a result to another workspace. Place it under <code>&lt;design&gt;/runs/&lt;run-id&gt;</code> and preserve the owning design folder name. Successor runs use a compact index and compressed, individually verified objects. Development and full evaluations retain their existing public fields and are indexed in memory. For a published M3 or later mission directory, copy the saved index and its adjacent evidence ZIP partitions. Keep a benchmark run’s recorded ID as its directory name. When the original benchmark omitted an ID, the directory name supplies it. The run header flags imports whose original owner or ID is unverified. Benchmark strip pages verify the selected member against the original case ID, the full observation hash and the sparse case record, including any declared reuse. A retained raw AVL output must also match the captured attempt state and its native artifact hash. Their row count becomes available on the first data read. Use the archive preparation utility to create the separate frozen B19 study records.

## Read operations

| Operation | Selection and result |
| --- | --- |
| <code>list_results</code> | Filter by case ID, quantity or support. Returns run identity, summary, and bounded cases, series, warnings, gaps, plots, raw artifacts and suggested comparisons. Use <code>section</code> and that section's <code>next_cursor</code> value for more. |
| <code>get_design_geometry</code> | Returns retained planform, sections, installation, controls, known edit information and geometry gaps. Section stations use the saved datum and link to the catalog's spanwise evidence. |
| <code>get_plot</code> | Supply a plot ID and optionally a case ID or saved <code>x</code> and <code>y</code> columns. Returns conditions, captions, warnings, series IDs and PNG. MCP supplies the PNG as image content. Python returns PNG bytes encoded as <code>image_base64</code>. |
| <code>get_spanwise_data</code> | Supply an evidence ID and optionally a case ID, field selection, page limit and continuation. The <code>rows</code> contain exact saved values and named derived fields when the source supports them. Iterate the continuation for lossless export. |
| <code>get_operating_point</code> | Supply the case ID for its saved condition, operating point or observations and associated evidence IDs. |
| <code>get_solver_diagnostics</code> | Reads saved convergence and solver information, coverage gaps and attempt pages. A case filter scopes linked attempts. |
| <code>compare_distributions</code> | Supply both case IDs and both evidence IDs, plus the second run ID when different. Options include <code>basis</code>, <code>center_half_width_m</code> and <code>bin_edges_m</code>. A quantitative overlay requires compatible saved conditions and supported strip forces. Native AVL comparisons use the verified CPOML projected main-wing domain. They report tip-blend and fin loads separately, including when AVL joins them into the wing surface. If the saved main-wing boundary cannot be verified, the comparison omits the overlay and regional shares. The aerodynamic reference span remains a separate matched dimension. Successor child comparisons report the matching basis for use by the read tool. An uncaptured parent reports its omission and has no usable series link. |
| <code>get_raw_solver_output</code> | Supply case and artifact IDs from the catalog. Returns checksum-verified bytes as base64, with an optional bounded offset and length. |

Row and inventory limits default to 64 and accept up to 256. Use an unchanged field selection and filter when continuing. Selecting a corrupt or missing artifact raises a read error. An index-only import can still show checksum-verified case facts and a flow5 scalar warning with an incomplete dense binding. Plots and overlays that depend on the missing data are unavailable. Conflicting case or state evidence invalidates the affected numeric claims. Case and evidence links are scoped to the saved run and design.

Mission summaries include recorded support and execution counts, discrete CG checks and solver counts where saved. A partially supported operating point can still link to valid component evidence. Flow5 warnings and span data are labeled diagnostic and tied to the selected mission case and state.

Low-speed pages retain unsupported samples with their original values and support labels. Plots leave gaps at unsupported samples. Solver diagnostics requalify modeled peak brackets using retained flank, continuation and section coverage evidence. This read leaves the original W7 verdict and physical-stall status unchanged.

The reader and plots issue zero solver calls. Historical lifting-line evidence and fitted estimates carry separate source state and derivation fields. Run new computations through the evaluate or investigation tools. Keep W9 open until CAD checks the actual installation and verifies the 15 mm propeller-disc clearance after cutting.

## Compare a saved geometry revision with its parent

Call <code>get_operating_point</code> with the variant run and case and supply the baseline as <code>other_run_id</code>. <code>other_case_id</code> defaults to the variant case ID. Both runs must belong to the same design. The variant must name the baseline in <code>parent_run_id</code> and bind the saved parent index bytes through <code>input_hashes.parent_result_sha256</code>. The guarded review command checks both runs against its allowlist.

The response adds <code>comparison</code> with the revision identifiers and canonical geometry digests, verified parameter edits, saved point conditions, run and case coverage, matched deltas and gaps. Each delta is variant minus baseline in the reported units. A supported cruise comparison can coexist with an unavailable slow point. The comparison leaves ranking to the reviewer. Spanwise overlays continue to use the stricter <code>compare_distributions</code> checks.

Portable variants can declare their geometry edits through matching <code>geometry.edit_parameters</code> rows and <code>geometry.parameter_inputs</code> with the same parameter IDs and units, the parent values and the revised values. If a parameter also changes a separate numeric geometry field, put its key path in <code>geometry_path</code> on both parameter definitions. The field uses the parameter units. For fixed-command comparisons, retain <code>case.comparison_conditions</code>, explicit <code>case.point_units</code> and the model digest. The Tern analytical fixture checks matched speed, density, sideslip and trim basis while using the saved installed mass and CG of each revision.

## Compare two complete routine evaluations

From an installed package, pass the owning design directory and two complete `stock-direct-v2` run IDs. Use `--edited-design` when the edited run belongs to a different design directory.

```sh
planeopt fw-compare ./designs/flying-wing-1 PARENT_RUN_ID EDITED_RUN_ID > comparison.json
```

The command reads the committed results and evidence without running a solver. The JSON retains each revision and run ID, result checksum, plan, coverage, warnings and installation. Find matched cases under `matched` and rows without a physical match under `unmatched`. Geometry and diagnostic selectors appear there as `non_operating_case` rows. Match fields include atmosphere, speed, battery placement, power mode and the signed roll target. Airborne trim and roll use each revision's installed mass, CG and inertia. CG-grid pairs require the same installed inputs.

Each numeric delta is edited minus baseline. Cruise load share uses verified native strips and the outer 40% of the shared projected main-wing span at the two saved trim states. The report records the complete supporting case IDs and evidence IDs for readback in Plane UI. Conditional trim, incomplete evidence and different signed-roll margin definitions leave the corresponding deltas unavailable. Review the saved warnings and governing cases with the deltas. A targeted recheck has its own run and is ineligible as either comparison input.

## Portable review fixtures

A small fixture may use an inline <code>result.json</code> with <code>schema</code> set to <code>fw-saved-results-v1</code>, an existing <code>kind</code>, its <code>run_id</code>, <code>design_folder</code> and <code>revision</code>. It may provide <code>geometry</code>, <code>summary</code>, <code>diagnostics</code>, <code>cases</code>, <code>series</code>, <code>warnings</code> and <code>gaps</code>. Each case has its ID, condition and saved point or observations. A series has an evidence ID, case ID, quantity, units and exact rows. A plot descriptor can specify the x and y columns and title. Use the successor store for new captured mission artifacts that need independently verifiable pages.
