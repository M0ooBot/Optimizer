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
