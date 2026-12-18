# Partial B06 reader witness

The saved cutoff run `fw_routine-420214c997d6447fa1b42903a4fe90a0`
reconciled all 159 public case IDs and 34 native process starts and reaps.
It preserved 129 unfinished aerodynamic cases. The
[reader witness](reader-cutoff.json) uses the saved run with SHA-256
`23b8abf8905344fa49a2738f68632866df7560e4cb342273bca4b98a031200f4`
and verifies the same index bytes after inspection.

The LF-normalized reader witness has SHA-256
`b49a88b5833efefc601e76ae85796193521d46b390e5c819285bd4e806ce6837`.
The [portable archive manifest](archive/manifest.json) has SHA-256
`920d13d8275d45e7cebd498555de3ef300911b52bbfd03b9ca5fe512b0f28667`.
The [bundled replay tool](archive/archive-tool.py) matches the LF bytes of
the repository source and has SHA-256
`0055c3f92ccd09c6589357ed29226d65179b03ac42369308116550bfdc39e0ba`.
The ZIP retains SHA-256
`0b98ddf8ef4bf6e6af37ee368699dfa8600d65ff23be1cdba016154600f49f9f`.
Verification, restoration and replay succeeded with that unchanged ZIP.

The pinned Plane UI bridge at
`ab64350cd9e9277579e2417f2d2068f5659f8c9e` imported an independent temporary
copy. The witness verifies the imported Plane UI package bytes against the
pinned Git archive before inspecting the run. Its operating-point, geometry and first strip page responses matched
the Optimizer reader exactly for both forward cruise examples. The reader
then paged all 284 strips for each. The JSON records the strip units and
digests of the exact rows, operating points, raw commands and raw attempt
states. The power-off example applies 0 N. The powered level example applies
0.5599094931048533 N. The raw and indexed states record installed thrust
separately from the inviscid aerodynamic inputs.

The reader retains the uncut installation, motor at 368.7 mm and thrust
point and nominal disc at 401.0 mm, along with possible motor overlap and
disc separation in the root-chord axial screen. The
`final_cad_clearance_pending` warning and unresolved cutout remain visible.
The required physical disc clearance after cutting is 15 mm.

| Case | Published disposition | Saved reader evidence |
| --- | --- | --- |
| `low-speed.vsm` | Unresolved | Partial curve and strip datasets remain available. VSM supported 7 of 9 attempted angles. |
| `flow5.cruise` and `flow5.climb` | Excluded | Both cases are addressable with `flow5_geometry_unqualified` and no curve. The bound geometry lacks a qualified translation. |
| `warm-expected.cruise.pack_aft.level` | Missing | The cutoff left this aerodynamic result omitted and there is no dataset. |

The original stored cutoff record was unchanged. The 159-ID inventory uses
the M7 reader correction that exposes recorded diagnostic exclusions through
the same case API as other planned work. This witness exercises the
read-only Plane UI bridge and the saved Optimizer readers. It starts neither
a browser nor a numerical solver. Browser rendering and full-run coverage
remain separate checks.

Reproduce from the Optimizer root with the preserved cutoff design and
pinned Plane UI checkout.

```sh
export PYTHONPATH=src:.:$HOME/fw-m7-coord/plane-ui
export TMPDIR="$HOME/fw-m7-coord/tmp/planning"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
"$HOME/repos/Plane-UI/.venv/bin/python" -B \
  docs/studies/fw-integration/m7/workflow/cutoff/reader-cutoff.py \
  "$HOME/fw-m7-coord/fault-stage/b06/designs/flying-wing-1" \
  fw_routine-420214c997d6447fa1b42903a4fe90a0 \
  --scratch "$TMPDIR" --plane-ui-repo "$HOME/repos/Plane-UI"
```

## Replay with the installed wheel

Set `RESTORED` to a copy restored from the cutoff archive and `READER_PYTHON` to the interpreter with the reviewed M7 wheel and its dependencies installed. The fresh isolated process reads the saved inventory, installation, forward power-off point, strip page and raw command excerpt. It works without MCP or solver bindings and checks that the stored index remains byte-identical. [Restore commands](README.md)

The example succeeded on Python 3.12 with the wheel from Optimizer
`8d70dcd1dae579ee0488bf99043e5a02e33ca01b` with SHA-256
`e93ba564c65a25afef4b1ae459d1ecdf57ec39ae9a13a7e541031150d2512a50`.

```sh
"$READER_PYTHON" -I -B - "$RESTORED/designs/flying-wing-1" <<'PY'
from hashlib import sha256
from pathlib import Path
from sys import argv

from planeopt.fw_results import inspect_saved

design = Path(argv[1])
run_id = "fw_routine-420214c997d6447fa1b42903a4fe90a0"
case_id = "warm-expected.cruise.pack_forward.off"
index = design / "runs" / run_id / "result.json"
original = index.read_bytes()
assert sha256(original).hexdigest() == "23b8abf8905344fa49a2738f68632866df7560e4cb342273bca4b98a031200f4"

inventory = inspect_saved(design, run_id, "list_results", case_id=case_id)
geometry = inspect_saved(design, run_id, "get_design_geometry")["geometry"]
point = inspect_saved(design, run_id, "get_operating_point", case_id=case_id)
strips = inspect_saved(design, run_id, "get_spanwise_data", case_id=case_id,
                      evidence_id=f"{case_id}:native-strips", limit=64)
raw = inspect_saved(design, run_id, "get_raw_solver_output", case_id=case_id,
                    artifact_id="1:commands.txt", length=64)

assert inventory["run"]["run_id"] == run_id
assert geometry["installation"]["W9"] == "open"
assert point["case"]["case_id"] == case_id
assert len(strips["rows"]) == 64 and strips["total_rows"] == 284
assert raw["data"] and index.read_bytes() == original
print(f"{run_id} {case_id}: first 64 of 284 strips, raw command excerpt, W9 open")
PY
```
