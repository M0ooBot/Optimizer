# Repeat the FW1 B washout trial

Start with B06 at 2.5° washout. Increase `wing.washout_deg` to 3.5° to lessen lift on the swept outer panels. Lower outer loading may improve the available control margin. Keep the edit for further investigation only if the matched evidence supports lower outer loading, less governing absolute pitch command and better limiting travel in both roll signs. Withdraw the preference if either sign worsens, a requirement crosses into failure, power or stability deteriorates beyond its applicable uncertainty, or the observed loading trend reverses. Record an inconclusive comparison when gaps could change the direction. [Original trial proposal](../../../workflow/B06-PROPOSAL.md)

## Unpack the example

Copy [b06-example.zip](b06-example.zip), this README and [verify_example.py](verify_example.py) to a local directory. The example includes two real 71-file Wing Builder light exports, separate editable JSON parameter files, the frozen workbook, intent and catalog, and one mission declaration per revision. Use a fresh writable directory on the Linux filesystem in WSL for outputs. Set `DIST` to the absolute path to the downloads and `WORK` to a fresh absolute output path. Use Bash.

```sh
set -eu
mkdir "$WORK"
EXAMPLE="$WORK/b06-example"
(
  cd "$DIST"
  printf '%s  %s\n' 51b95c2bf2cb67b1632090dd3f1ceaa5bdf7565be560fa235e32ba4bc06b10a3 b06-example.zip | sha256sum -c -
)
python3 -m zipfile -e "$DIST/b06-example.zip" "$WORK"
python3 -B "$DIST/verify_example.py" "$EXAMPLE"
```

The parent, workbook, intent, top-level catalog JSONs and parent parameters come from [Optimizer `0cc24c4a`](https://github.com/M0ooBot/Optimizer/tree/0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae/designs/fw1-b). The stored edit export comes from [the retained M7 archive at `2ec5d6f5`](https://github.com/M0ooBot/Optimizer/blob/2ec5d6f5888b60f55eaadbdcb139613d09432fd6/docs/studies/fw-integration/m7/workflow/b06m7.tar.gz). The mission declarations match the [historical requests](../../../workflow/requests/) and bind `b06` or `b06m7` to launch at 8 and 10 m/s, cruise at 12 m/s, fast at 16 m/s and bare neutral VSM at 8 m/s. The verifier checks both revision manifests and all listed geometry artifacts, the workbook, intent, catalog fingerprint, parameter change and missions.

## Preview and run the parent

Use the installed trial wheel with its `mcp` extra and the reviewed AVL, VSM and Flow5 bindings. Activate the service environment so `python`, `planeopt-fw` and `planeopt` resolve to that installation. Use the shipped `uiuc_ancf_10x6` propeller table and leave the propeller and Python import overrides unset. Set `STOCK_AVL` to the absolute stock AVL path and `FLOW5_ROOT` to the retained Flow5 directory. B06's Flow5 contour slots should show a geometry exclusion with the declared dependencies present. [Runtime and UI binding reference](../../stock/DEPLOYMENT.md)

```bash
python -I -c 'from planeopt.propulsion import BUILTIN_PROPS_DIR, find_prop_table; p = find_prop_table("uiuc_ancf_10x6"); assert p.parent == BUILTIN_PROPS_DIR; print(p)'
mkdir "$WORK/receipts"
common=(
  --designs-root "$EXAMPLE/designs" --catalog "$EXAMPLE/catalog"
  --design-folder flying-wing-1 --avl "$STOCK_AVL" --cpu-limit 8
  --flow5 "$FLOW5_ROOT/worker/fw2_flow5_worker"
  --flow5-lib "$FLOW5_ROOT/flow5-io-lib/libflow5-io-lib.so.1"
  --flow5-lib "$FLOW5_ROOT/flow5-lib/libflow5-lib.so.1"
  --flow5-lib "$FLOW5_ROOT/XFoil-lib/libXFoil.so.1"
)
preview() {
  planeopt-fw preview "${common[@]}" --revision "$1" --configuration "$2" \
    --mission "$EXAMPLE/mission/$1.json" --output "$WORK/receipts/$1-$2-preview"
}
evaluate() {
  planeopt-fw run "${common[@]}" --revision "$1" --configuration "$2" \
    --mission "$EXAMPLE/mission/$1.json" --preview-receipt "$WORK/receipts/$1-$2-preview" \
    --output "$WORK/receipts/$1-$2-screen"
}
preview b06 stock-direct-v1
preview b06 stock-direct-v2
```

Review both preview receipts for the `b06` revision, attached mission, the requested configuration, complete coverage and any declared gaps. Use the approved trial setup before submitting `evaluate b06 stock-direct-v1` and then `evaluate b06 stock-direct-v2`. Keep both receipts and record the two saved run IDs. Each preview and evaluation has a distinct receipt path. The reference and experimental runs bind the same parent export. [Trial scope](../SCOPE.md)

## Export the one-parameter edit

Regenerate the edit from the editable parent using Wing Builder `06946dcab3d137175d2a87506b2701c41cf45dd1` and Airfoil Converter `d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105`. Set `WING_BUILDER` and `CONVERTER` to the absolute paths to dedicated clean checkouts at those revisions. Set `WB_PYTHON` to the absolute path of the Wing Builder environment’s Python. Use its locked environment, for example `uv sync --locked --all-extras` from the pinned Wing Builder directory with its intended Python version. The export runs in that environment while the screen and comparison use the Optimizer installation. The commands use Wing Builder's `create_revision` and `export_revision` in light mode, as in the historical replay. [Exporter provenance and geometry replay](../../../workflow/rebind-b06.md)

```bash
test "$(git -C "$WING_BUILDER" rev-parse HEAD)" = 06946dcab3d137175d2a87506b2701c41cf45dd1
test "$(git -C "$CONVERTER" rev-parse HEAD)" = d77bbdf45a8c0aa92efbc2a3d3007cfe4f904105
test -z "$(git -C "$WING_BUILDER" status --porcelain --untracked-files=all -- \
  src tools pyproject.toml uv.lock runs/winglet-b/tip/stress-combined/st_dat)"
test -z "$(git -C "$CONVERTER" status --porcelain --untracked-files=all -- src pyproject.toml uv.lock)"

REBUILD="$WORK/rebuild"
mkdir "$REBUILD" "$REBUILD/source" "$REBUILD/delivery"
cp "$EXAMPLE/parameters/b06.parameters.json" "$REBUILD/b06m7.parameters.json"
```

Open `$REBUILD/b06m7.parameters.json` in a text editor, change only `wing.washout_deg` from `2.5` to `3.5`, and save. Keep the packaged parent file as the baseline. Then check the edit and export it into a separate directory.

```bash
python3 -B "$DIST/verify_example.py" "$EXAMPLE" --edited-parameters "$REBUILD/b06m7.parameters.json"
(
  cd "$WING_BUILDER"
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 "$WB_PYTHON" -I -B - \
    "$WING_BUILDER" "$CONVERTER" "$REBUILD/b06m7.parameters.json" \
    "$REBUILD/source/b06m7" "$REBUILD/delivery/b06m7" \
    "$EXAMPLE/designs/flying-wing-1/workbook.xlsx" "$EXAMPLE/catalog" <<'PY'
import json
from pathlib import Path
import sys

builder, converter, parameters, source, delivery, workbook, catalog = map(Path, sys.argv[1:])
sys.path.insert(0, str(builder / "src"))
from planeopt.fw_bundle import create_revision, export_revision

create_revision(source, json.loads(parameters.read_bytes()), converter)
export_revision(source, delivery, converter, workbook, catalog, mode="light")
PY
)
GEOMETRY="$EXAMPLE/designs/flying-wing-1/geometry"
mv "$GEOMETRY/b06m7" "$REBUILD/archived-b06m7"
mv "$REBUILD/delivery/b06m7" "$GEOMETRY/b06m7"
python3 -B "$DIST/verify_example.py" "$EXAMPLE" --edited-parameters "$REBUILD/b06m7.parameters.json"
preview b06m7 stock-direct-v2
```

Keep the source and the archived export from the rebuild. Any hash mismatch leaves the replay unverified. Review the preview for the edited revision and the rederived reference dimensions, mass, CG and inertia, with the same battery track and mission as the parent. Keep the two installed states bound to their own geometry. The historical rebind recovered expected masses of 0.814642 and 0.813561 kg, forward/aft CG x of 238.246/246.504 and 238.005/246.274 mm, and 17 planned CG stations each. The root incidence stays fixed and the outer tips lose one degree of incidence. The fin joint moves with the changed geometry. Submit `evaluate b06m7 stock-direct-v2` after reviewing its binding. [Historical rebind measurements](../../../workflow/rebind-b06.md)

## Reopen the saved results and compare

Close the original session and reopen both v2 runs in the installed Plane UI using their saved IDs. Each result lives under `designs/flying-wing-1/runs/<run_id>/`. Set `PARENT_V2` and `EDIT_V2` to the saved v2 run IDs for `b06` and `b06m7`, respectively. Set `UI_PYTHON` to the Python executable from the supplied Plane UI installation and `UI_STORE` to a new writable ext4 directory. The import copies the two saved runs into one local study.

```sh
"$UI_PYTHON" -I -B - "$EXAMPLE/designs/flying-wing-1" "$UI_STORE" "$PARENT_V2" "$EDIT_V2" <<'PY'
from pathlib import Path
import sys
from plane_ui.optimizer_results import import_results

design, store = map(Path, sys.argv[1:3])
assert import_results(design, store, "b06-washout", sys.argv[3:]) == 2
PY
"$UI_PYTHON" -I -B -m plane_ui --data "$UI_STORE" --no-browser
```

Open the printed loopback URL with `#results?aircraft=flying-wing-1&study=b06-washout` appended. Use **Revision / saved run** and **Operating case** to inspect each revision. Verify its limiting trim, signed roll and stability cases, CG coverage, power and low-speed gaps. Compare an exported operating point or plot with the saved values. End the local server with Ctrl+C.

```sh
planeopt fw-compare "$EXAMPLE/designs/flying-wing-1" "$PARENT_V2" "$EDIT_V2" > "$WORK/comparison.json"
```

Review the matched conditions, unmatched rows, strip load fractions over the shared outer span, absolute trim, roll travel in each sign and electrical power. Check the saved case values behind a reported change. Distinguish modeled failures from missing or incompatible evidence. Use any targeted recheck as an investigation of the saved parent. The edit has its own evaluation.

In Plane UI check both uncut installations. Motor station is (368.7, 0, 16.0) mm, with thrust point and nominal 254 mm disc at (401.0, 0, 16.0) mm in geometry axes. The axial screen shows possible motor overlap and nominal disc separation at the root chord. Record any needed motor and swept-disc cutout using the actual CAD and keep W9 open through the final 15 mm post-cut disc clearance check. The aerodynamic and mass models use uncut geometry. Treat the example as developmental evidence. For evaluation through the default legacy engine, omit the routine engine and configuration fields. [Installed service and saved results](../../../../../../FW_ROUTINE_SERVICE.md)
