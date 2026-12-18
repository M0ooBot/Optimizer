# Installed stock correctness preflight

Register one public wing and configuration per private arm directory. This operator prepares the exact original B06 or B19 export, acquires a real installed MCP preview and binds the full request for a later controller. It never submits that full request. A and B must approve the relevant focused evidence and exact scope before native dispatch. Register the two direct configurations for both wings first. Register roll-only separately when its comparison has been approved. Powered-only and combined remain held. [Installed stock protocol](../INSTALLED-STOCK.md) · [Current dispositions](../STATUS.md)

The arm uses ordinary stock atomic publication for these development correctness screens. A separately measured full inventory check and both client reopens are required after a run. The ordinary MCP committed event carries its existing publication semantics. No timing, integrated durability, publication, broader candidate or installed acceptance credit follows from registration or those correctness runs. [Stock save decision and interface](../INTERFACE.md)

## Operator inputs

Run from the linked M7 repository root in WSL on CPUs 0–7. Launch the operator and later campaign controller with the reviewed CPython 3.12.14 executable inside its venv, isolated mode, bytecode writes disabled and the reviewed empty client bytecode prefix. The operator verifies its real executable, venv prefix, allowed import roots and imported MCP package location. It starts the installed probe and MCP server with distinct private, empty bytecode prefixes. The server passes the dedicated bytecode prefix, no-write policy, `PYTHONSAFEPATH=1` and `PYTHONNOUSERSITE=1` to the wheel’s guardian, supervisor and compute children. This keeps their bare Python module launches in the installed venv and removes the working directory and user site from import lookup. The operator seals the device and inode of each empty bytecode directory and the empty private server working directory, and checks them again after inspection and preview and immediately before admission. The operator pins static scheduling, custom CPU 8, five workers, 12,288 MiB including the 384 MiB coordinator, one math thread and no accelerators. D1 enables zero experiments. D2 or the isolated roll arm enables only its exact v2 ID. [Recovery package and runtime](../build/README.md) · [Qualified Flow5 files](../FLOW5.md)

The original uv 0.12.17 recovery environment contains exactly two reviewed startup files in site-packages. The tagged creator writes the 18-byte `_virtualenv.pth` with no trailing newline, SHA-256 `69ac3d8f27e679c81b94ab30b3b56e9cd138219b1ba94a1fa3606d5a76a1433d`. It embeds the tagged 5,246-byte `_virtualenv.py`, SHA-256 `cfb3db86aaa53bb62b5ff764970bec2d71c9228590a0ebec57f6ec926cc0bf1a`. Preflight accepts this pair with `uv = 0.12.17`, `implementation = CPython`, `version_info = 3.12` and `include-system-site-packages = false` in `pyvenv.cfg`. Both files remain in the sealed full inventory. The running interpreter must independently identify as the final CPython 3.12.14 release. [Tagged uv creator](https://raw.githubusercontent.com/astral-sh/uv/0.12.17/crates/uv-virtualenv/src/virtualenv.rs) · [Tagged embedded module](https://raw.githubusercontent.com/astral-sh/uv/0.12.17/crates/uv-virtualenv/src/_virtualenv.py)

Verify the startup files statically before launching the deployed Python, since Python processes site startup files before invoking preflight. A hook-free venv can still pass. Other `.pth` files, alternate `_virtualenv` modules, and `sitecustomize` or `usercustomize` overrides fail inventory. [CPython site initialization](https://docs.python.org/3.12/library/site.html)

Use an existing mode-0700 arm parent on private Linux ext4 outside the worktrees and mounted Windows drives. Use a fresh arm directory on the distribution’s root ext4 device and a separate existing private, empty client bytecode directory. The operator requires an independently reviewed aggregate storage budget and a separate WSL backing-volume receipt. It checks ext4 device, filesystem type, fragment size, free bytes and inodes, and checks live free space on the Windows volume backing the WSL VHDX. The later controller retains responsibility for live capacity, lease, cgroup, process claims and cleanup.

Supply a canonical `fw-m7-stock-deployment-v1` JSON document with the following exact fields. A file binding has `path` as an absolute lexical Linux path and `sha256` as the digest of the resolved file. Keep the interpreter path in its venv even when the executable is a symlink.

| Field | Binding |
| --- | --- |
| `schema` | `fw-m7-stock-deployment-v1` |
| `python`, `client_mcp`, `wheel`, `stock_avl`, `flow5_worker` | The reviewed files. `client_mcp` binds the venv’s actual `mcp/__init__.py` origin. The wheel, AVL and worker have hard-coded recovery pins. |
| `client_bytecode_root` | The absolute private, empty directory supplied as the operator and controller Python bytecode prefix. |
| `flow5_libraries` | Mapping from each of the three exact library basenames in the Flow5 reference to its file binding. |
| `controller` | The reviewed later campaign supervisor script or packaged entry point. |
| `plane_ui_build`, `plane_ui_importer`, `plane_ui_driver` | Exact build artifact, saved result importer and readback driver files. This binds files for the later client review. |
| `plane_ui_revision` | The reviewed 40-character lowercase source revision of the actual UI build. |
| `runtime_sha256`, `loader_sha256` | Independently reviewed local runtime inventory and effective loader digests. |

Canonical JSON uses UTF-8, sorted keys, compact separators, no nonfinite values and one trailing linefeed. Generate and review the runtime and loader seals under their separate approved read window. The `inventory` subcommand accepts a draft deployment manifest with 64 zero digits in the two inventory fields. It reports the expected digests without importing the service or starting a solver. It verifies the wheel payload and inventories the venv’s configuration and every installed site-packages file. It uses the native worker’s reviewed library-directory order with `ldd` for the stock and Flow5 executables and verifies the resolved Flow5 library identities. Loader evidence retains the kernel vDSO name, ELF interpreter path and bytes, and each required library path and bytes. Runtime addresses are omitted from the seal. Malformed or duplicate records fail inspection. This is a loader inspection of pinned native artifacts. Review these digests and then seal the final deployment document independently. Inventory hashing can read substantial data. Do it only in a separately approved reservation.

~~~sh
TOOL=docs/studies/fw-integration/m7/recovery/stock/preflight.py
taskset -c 0-7 "$SERVER_PYTHON" -I -B -X "pycache_prefix=$CLIENT_BYTECODE_ROOT" "$TOOL" inventory "$PRIVATE_INVENTORY_ROOT" \
  --deployment "$DRAFT_DEPLOYMENT"
~~~

## Reviewed storage and Windows backing records

Supply a canonical `fw-m7-stock-storage-budget-v1` document with exactly `schema`, `wing`, `configuration`, `resources`, `work_bounds`, `components` and `compressed_evidence`. Use the nominal full public work bounds for preparing the preview. The D2 and roll-only preview bounds add `powered_prediction: null` and `possible_roll_estimates: 0` to the direct reference bounds. The operator rechecks the budget against the installed recomputation and the real MCP preview. Record source-bound ext4 allocation and observed full-run estimates in an independently reviewed evidence record before sealing the budget.

- `components` contains exactly `retained_evidence`, `scratch`, `stage`, `archive`, `diagnostics` and `host_reserve`. Each entry has integer `bytes` and `inodes`, and `measurement_sha256` from its reviewed allocation evidence.
- `compressed_evidence` contains the intended matched arm measurements. Each entry has `wing`, `configuration`, `bytes` and `measurement_sha256`. Include D1 and D2 for a direct comparison, or D2 and roll-only for the isolated roll pair. Use an independently reviewed comparable public measurement as a prospective allocation for an unrun arm. The archive component reserves at least twice the sum of these compressed sizes.
- Both scratch and stage must cover the full registered native invocation and logical case ceilings priced with the public A-CAL-01 allocation maxima. Stage also covers two input copies. Retained, scratch and stage inode floors account for the original M9 direct file counts. Include VSM and the B19 Flow5 allocations separately and at least 2 GiB for the host reserve. These conservative floors screen the reviewed whole-mission budget. They are independent of actual transient peaks, which still need full-mission measurements. The Windows backing volume is checked against the aggregate byte floor so WSL can grow its VHDX while using the admitted ext4 space. [Allocation reference](../focused/CALIBRATION.md) · [Whole-mission resource rules](../INSTALLED-STOCK.md#resource-admission-timing-and-handoff)

Supply a separately reviewed canonical `fw-m7-stock-wsl-backing-v1` receipt with exactly `schema`, `distribution`, `distribution_id` (the Windows Lxss registry key GUID including braces), `vhdx_windows_path`, `windows_volume_path` (the containing volume GUID path), `windows_drive` (uppercase letter), `guest_mount`, `guest_source` and `guest_filesystem`. Establish the Windows identity from the intended WSL 2 registry record and `Get-Volume -FilePath` on the actual VHDX. Record the same drive's mount identity from WSL using `findmnt --json --list --output TARGET,SOURCE,FSTYPE --target`. The preflight independently repeats both checks and compares Windows and guest free-space reports against the floor. A root path, unrelated mount, missing Windows volume identity or low live capacity rejects the arm. The receipt includes private operating paths and stays outside Git.

## Prepare, preview and register

Under an explicit preflight GO and appropriate reservation, run the three stages below. Set the arm, reservation budget and transport cutoff prospectively. The client timeout must be longer than the service work cutoff. The service cutoff allows at most two seconds for cleanup and publication, so the later controller must independently enforce its approved request and cleanup window.

~~~sh
taskset -c 0-7 "$SERVER_PYTHON" -I -B -X "pycache_prefix=$CLIENT_BYTECODE_ROOT" "$TOOL" prepare "$WING" "$CONFIG" "$ARM_ROOT" \
  --deployment "$DEPLOYMENT" --expected-deployment-sha256 "$DEPLOYMENT_SHA256" \
  --storage-budget "$STORAGE_BUDGET" --expected-storage-budget-sha256 "$STORAGE_BUDGET_SHA256" \
  --backing-receipt "$BACKING_RECEIPT" --expected-backing-receipt-sha256 "$BACKING_RECEIPT_SHA256" \
  --time-limit-s "$SERVICE_CUTOFF_S" --client-timeout-s "$TRANSPORT_TIMEOUT_S" --git git.exe

taskset -c 0-7 "$SERVER_PYTHON" -I -B -X "pycache_prefix=$CLIENT_BYTECODE_ROOT" "$TOOL" preview "$ARM_ROOT" \
  --expected-prepared-sha256 "$PREPARED_SHA256"

taskset -c 0-7 "$SERVER_PYTHON" -I -B -X "pycache_prefix=$CLIENT_BYTECODE_ROOT" "$TOOL" register "$ARM_ROOT" \
  --expected-prepared-sha256 "$PREPARED_SHA256" --expected-preview-sha256 "$PREVIEW_RECEIPT_SHA256"
~~~

Each stage prints only its seal on success. Pass the exact reviewed value to the next stage. Use a fresh arm directory after a failed or interrupted attempt and retain the original directory. The preview stage allows one `screen_design` call with `preview: true`, captures the tool schema and requires only the submitted and plan-ready progress events, with zero native or case execution. Registration reopens the capture, requires exact equality with an isolated recomputation from the installed package, verifies the nominal M9 geometry, physical roles and covered/excluded phases, and verifies aliases, dependencies and stock native caps against the historical D1 seal. Raw source roster digests also match A’s original public calibration. D2’s only intended direct method change is delivered thrust with a distinct request field. The roll-only v2 arm retains its direct-check ceiling and declared command band. Actual support, signs and decisions remain measurements. [Nominal seals](../focused/README.md) · [Source roster calibration](../focused/CALIBRATION.md) · [V2 conventions](../EXPERIMENTS-v2.md)

## Private output and controller interface

Keep the arm root outside Git and available only for authorized local review. It contains resolved input, executable and loader paths. Private canonical JSON files have an immutable one-shot write policy.

| Output | Contents |
| --- | --- |
| `inputs/`, `home/`, `server/`, `tmp/`, `probe-bytecode/`, `server-bytecode/` | Staged originals with intake, private server/cache locations, empty bytecode prefixes and service scratch location. Preserve the owning design for later readback. |
| `screen-request.json`, `preview-request.json` | Canonical MCP `name` and `arguments` wrappers with the approved cutoff. Their `preview` flag is the only difference. |
| `installed.json` | Independently computed plan, service input and snapshot hashes, model/diagnostic bindings, native bindings and runtime and loader inventories/digests. |
| `prepared.json` | `fw-m7-stock-prepared-v1`. Exact wheel/source/model, arm and policy, deployment and operator file bindings, Git and public source seals, staged file inventory, both request digests, preview arguments, resource policy, sealed bytecode directory identities, reviewed aggregate budget, WSL backing receipt and live-check floors, cutoff and timeout, sealed empty server working-directory identity, server command and environment, and the installed report digest. |
| `preview-response.json`, `preview-events.json`, `tool-schema.json`, `preview-server.log` | Real MCP structured response, original MCP progress message strings and receipt clocks, advertised tool schema, and server stderr. |
| `preview-receipt.json` | `fw-m7-stock-preview-receipt-v1`. Prepared/request and four capture-file seals, MCP tool and protocol, and submission/reply monotonic nanoseconds. |
| `registration.json` | `fw-m7-stock-registration-v1`. Prepared and preview receipt seals, intended wing/configuration and plan fingerprint, full request, controller and model seals, and ordinary-save scope. Written last. |
| `public.json` | Allowlisted `fw-m7-stock-registration-public-v1`. Wing and configuration, plan/mission and original input roster identities, public deployment, budget, WSL receipt and tool/schema/request/preview seals, UI pin, affinity, admitted resources and work bounds, and correctness-only save policy. No local paths, raw wire, receipt clocks, reservation, deployment environment or operator data. |

Immediately before an authorized dispatch, the controller uses the exact installed venv and the approved empty client bytecode prefix and calls `load_registration(root: Path, expected_sha256: str)` from the linked M7 repository root at the registered affinity. It revalidates the reviewed digests, deployment and input bytes, storage binding and floors, the real full request, and the captured preview. The returned mapping is:

- `registration` and `prepared` contain the reviewed manifests.
- `request` is the exact full MCP wrapper with `preview: false`.
- `preview` is the verified real MCP plan.
- `server` contains `argv`, `cwd` and `environment` for the installed stdio server.
- `input_hashes` and `snapshot_hashes` bind the expected saved result and its original inputs.

Callers must use the same request, server command, empty working directory and exact inherited environment. Independently check the holder identity and live lease, host and cgroup admission, live storage and observer readiness immediately before submission and through cleanup. Reject a plan-ready, configuration, work or result identity that differs. Registration supplies no lease and no authorization to dispatch. Prior arm outputs must not share the next arm’s input or run tree. A normal request writes beneath the owning arm’s staged design. Stage changes after the run, including its newly written runs, prevent reusing its registration for another dispatch.

Run the lightweight synthetic controls with `python -B -m unittest discover -s docs/studies/fw-integration/m7/recovery/stock -p test_preflight.py -v`. They exercise request and policy binding, physical/cap drift, progress work, runtime mismatch, alternate MCP imports, missing or nonempty bytecode prefixes, child-process working-directory shadowing, malformed loader records, budget and backing-volume failures, tampering, public path exclusion and symlinks without opening real deployment receipts, Git archives or an MCP server.
