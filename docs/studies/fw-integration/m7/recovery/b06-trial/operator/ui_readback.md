# Reopen the installed B06 results in Plane UI

Run the readback once for each completed `stock-direct-v2` screen, with the parent and edit receipt pairs in separate outputs. Close the original UI session before these checks. The verifier starts a fresh saved-only reader and imports just the bound run into a fresh Plane UI store. Its loopback server accepts only saved reads. It opens an independent Chromium context, checks the displayed revision, run and operating case, and compares downloads against the installed reader.

Use the same installed Optimizer wheel under the admitted UI Python, with the sealed Playwright, CFD and Chromium runtime. The staged files are the raw Plane UI export, its `plane-ui-raw.zip` and `ui-raw-members.json`, the verified `ui_readback.py` operator in this directory, and the separately named corrected `stock_ui_readback.py`. The latter is the original Git blob at Optimizer `9215cb165cf573335560d8a2ea231cbe59403e01` and has SHA-256 `d3584a49475b8a0dc01abb4e88479ea1b357e3d5c1686426bc8fa7fc0bab60f6`. The operator verifies all 75 deployed and archived Plane UI members from `ab64350cd9e9277579e2417f2d2068f5659f8c9e`. The installed reader needs no Optimizer or Plane UI checkout. Prepare the runtime JSON with Python, dependency origin and package digests, and Chromium identity as described in the stock runtime reference. [Runtime seal](../../stock/UI-READBACK.md)

## Prepare the separate UI interpreter

After the clean service wheel build is approved, use a separate guarded phase to prepare the reader runtime from that installation. Set `SERVICE_BUILD` to the guarded build's output and `SERVICE_BUILD_SHA256` to its retained `build.json` hash. `HISTORICAL_RUNTIME` is the previously admitted stock UI runtime document, identified by SHA-256 `f3af5f0be99c25fa0f98e1714f8660b314ebdf8d1f377d43480066cf1ad19d06`. The helper uses its plain CFD package, Playwright 1.66.0 and greenlet 3.5.6 RECORDs, and sealed Chromium revision 1259. Set `GREENLET_HEADER` to the verified relocated `greenlet.h`, whose 4,755 bytes the wheel RECORD binds as `greenlet-3.5.6.data/headers/greenlet.h` with SHA-256 `b33e69611490a9e7603add80320c4b65d4e33bea9caff24cbe0884251f48009f`. `NEW_UI_RUNTIME` is a fresh directory under a disjoint owned `0700` ext4 parent. Budget space and inodes for a separate site-packages copy and its verification. [Historical reader admission](../../stock/READER-ADMISSION.md)

```bash
ARGV=(/usr/bin/python3 -I -B "$TOOLS/ui_prepare.py"
      --driver "$TOOLS/stock_ui_readback.py" --historical-runtime "$HISTORICAL_RUNTIME"
      --service-build "$SERVICE_BUILD" --service-build-sha256 "$SERVICE_BUILD_SHA256"
      --ui "$UI_ROOT" --build "$UI_PAYLOADS/plane-ui-raw.zip"
      --members "$UI_PAYLOADS/ui-raw-members.json" --greenlet-header "$GREENLET_HEADER"
      --output "$NEW_UI_RUNTIME")
```

Run the prepared command through the operation guard and verify closure. Use the guard's existing `fw-b06-<32 hex>.service` unit name format and reviewed arguments. The helper checks the browser roster, add-on bytes and exact service package copy. It installs the separately verified Plane UI package bytes in that same reader environment. The isolated CPython 3.12.14 probe verifies the new origins and model without starting the UI or a solver. The helper writes `prepare.json` and the sealed `ui-runtime.json`. Use `$NEW_UI_RUNTIME/venv/bin/python` as `UI_PYTHON`, `$NEW_UI_RUNTIME/ui-runtime.json` as `UI_RUNTIME`, and retain the runtime hash from `prepare.json` for the operation. [Operation guard](README.md)

Run the separately guarded launch control after both completed v2 runs have been captured. It verifies the separately retained saved-result hashes, the installed Plane UI files, CFD backend and prepared interpreter. From a clean directory it runs the exact pinned local designer launcher with its work directory inside the fresh operation output. The launcher imports the original pair through the installed reader and opens `python -I -B -m plane_ui --no-browser`. The control checks both real saved operating points against direct installed reads. The original child waits for its PID generation, pidfd and scope to be verified before it starts the launcher. A successful check records SIGINT sent to that same pidfd, its exit notification and original zero wait status. Retain `launch.json`, private cleanup, guard closure and `server.log`. This step verifies the installed command and saved-result routing without starting a browser or solver. The designer can use the local launcher or installed commands without this operator script.

```bash
ARGV=(/usr/bin/python3 -I -B "$TOOLS/ui_launch_check.py"
      --runtime "$NEW_UI_RUNTIME" --prepare-sha256 "$PREPARE_SHA256"
      --design "$DESIGN" --driver "$TOOLS/stock_ui_readback.py"
      --members "$UI_PAYLOADS/ui-raw-members.json"
      --launcher "$DESIGNER_LAUNCHER" --launcher-sha256 "$DESIGNER_LAUNCHER_SHA256"
      --baseline-run-id "$PARENT_V2" --baseline-result-sha256 "$PARENT_RESULT_SHA256"
      --edited-run-id "$EDIT_V2" --edited-result-sha256 "$EDIT_RESULT_SHA256"
      --output "$UI_LAUNCH_OUTPUT")
```

## Check a saved run

Set `DESIGN` to the example design directory, `UI_ROOT` to the plain export that contains `plane_ui`, and `UI_PAYLOADS` to the directory containing the ZIP and member roster. Set `TOOLS` to the staged operator files and `UI_OUTPUT` to a fresh output under an owned ext4 `0700` parent on the same device as the saved run and disjoint from the inputs. Keep the independent receipt, delivery and runtime hashes from the preceding operations. `PREVIEW_DELIVERY_SHA256` and `SCREEN_DELIVERY_SHA256` identify each respective committed `delivery.json`. Use the matching `PREVIEW` and `SCREEN` directories for each revision.

```bash
ARGV=(
  "$UI_PYTHON" -I -B "$TOOLS/ui_readback.py"
  --design "$DESIGN" --preview "$PREVIEW" --preview-sha256 "$PREVIEW_SHA256"
  --preview-delivery-sha256 "$PREVIEW_DELIVERY_SHA256"
  --receipt "$SCREEN" --receipt-sha256 "$SCREEN_SHA256" --delivery-sha256 "$SCREEN_DELIVERY_SHA256"
  --driver "$TOOLS/stock_ui_readback.py" --ui "$UI_ROOT"
  --build "$UI_PAYLOADS/plane-ui-raw.zip" --members "$UI_PAYLOADS/ui-raw-members.json"
  --runtime "$UI_RUNTIME" --runtime-sha256 "$UI_RUNTIME_SHA256" --output "$UI_OUTPUT"
)
```

Run this `ARGV` under the operation guard. Verify independent process closure under the original holder before accepting the readback. The operator binds the preview's exact station roster to completed CG progress and the station buttons in the browser. Balance and controls checks include the governed pitch and signed roll selections, and their exported saved conditions and observations. Cruise checks cover governing W6 and W12 links, the native wing-load plot and the matching electrical demand in the Propulsion pane. The low-speed sweep and both Flow5 dispositions retain their saved support limits. The uncut model's station coordinates, interference, required cutouts and open W9 check are verified against the installed reader. Keep the 15 mm post-cut disc requirement open for physical CAD. [Operation guard](README.md)

Keep `readback.json`, the exact saved-read and bridge records, screenshots and saved-file inventories. The Geometry capture contains the verified installation stations, interference and W9 requirements. The limiting snapshots are taken during the selected trim and signed roll point exports, including the high-pitch power-off launch settings for both roll signs. Review the screenshots before sharing. Keep files ending in `-private` and the original `downloads-private` directory local. When the native wing-loading export contains no detected local path, the verifier writes an exact copy as `wing-loading-export.json` after checking the downloaded data against the saved reader. Review it before sharing.

The open time starts before loopback and browser setup and ends with the first confirmed operating-case selection. Export times include initiating each download and reading its JSON. Record these separately from the solver delivery receipt. The broad automated checks require the recorded complete CG transition and supported cruise and low-speed plots. A missing prerequisite holds automated coverage and leaves the imported selection available for direct inspection. A failed readback leaves independently written artifacts and the post-read inventory when available. Treat every saved support gap explicitly and withhold the affected evidence claim if the browser and the reader cannot be reconciled.

For manual inspection, open one bound readback directory with the same pinned renderer. Use the printed loopback URL and choose the operating case in Results. End the session with Ctrl+C before opening the second readback. A directory with `selection.json` and an incomplete automated readback can still serve the imported evidence for support-gap review after guard closure.

```bash
"$UI_PYTHON" -I -B "$TOOLS/ui_readback.py" open --readback "$UI_OUTPUT" \
  --driver "$TOOLS/stock_ui_readback.py" --ui "$UI_ROOT" \
  --build "$UI_PAYLOADS/plane-ui-raw.zip" --members "$UI_PAYLOADS/ui-raw-members.json" \
  --runtime "$UI_RUNTIME" --runtime-sha256 "$UI_RUNTIME_SHA256"
```

Run a targeted recheck through `planeopt-fw` using the parent run ID and a supported investigation from its saved list. Keep that separate child out of the parent/edit comparison. [Installed example](../example/README.md)
