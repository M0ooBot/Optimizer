# Recovery wheel build

On 17 December 2026, A-BUILD-01 built source `8a795b22a04e0728ea89ebef56c839b43b492f2c` offline in a fresh WSL installation. The job used the shared reservation, one CPU and one numerical thread. All 26 recorded process identities exited. No solver or focused harness ran.

| Binding | SHA-256 |
| --- | --- |
| Git source archive, including the commit header | `b810fd7af554edd3dcf5534d0d606897bb0b7d4115171fd3522978238e90c19f` |
| [Recovery wheel](planeopt-0.1.0-py3-none-any.whl), reproduced byte for byte by the second build | `6cee0a6d229fa53dd622e8ee1a36fa5712d4512880e1517378c4f7f307859522` |
| Installed modeling package, as computed by the service | `45db869c8666cc55272638b849597e649f94cb7026b3851e24674ae1b7e7cdb4` |
| Headerless M7 core and MCP dependency export | `dc533a700e874573387ce50cba022233d7789342493dc23e75a98c6dce7881a5` |
| Supplementary VSM dependency pins | `728cfcc3742c6b5141cfd9bea65913ebd465de196f40c608aab0d202020d5bf1` |
| Cached VSM 2.3.0 distribution RECORD | `1731d0b3dfd91ebe8811a0b015f923bc8a28111af782cc9b176892b3212b0e4d` |
| VSM source at `a2a91cb02c05cef4c0201dfe2a666eba8e941f0f`, as computed by the service | `4f5203a6d8474d185fffd950db5a25fcb2e95caf696318142b2b8e937e6b441a` |
| Stock AVL 3.52 executable | `fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a` |

The archive comment identified the pinned commit. Every one of the 794 package payload files matched the archived source byte for byte. The license and metadata description matched the archived license and README. All 799 wheel RECORD entries passed membership, size and SHA-256 checks, with the RECORD self-entry unhashed as specified. The archive used unique relative member names and contained no symlinks. Generated metadata contained no private build paths.

## Offline reproduction

Reserve the host for build and install and use a separate permission-restricted directory on the Linux filesystem. Use uv 0.12.17 and CPython 3.12.14. The same bundled uv builder used for the original M7 candidate warned that its version was outside the declared uv-build range below 0.12. Both builds completed. [Public recovery reservation](../../../../../FW_SOLVER_PUBLIC_RECOVERY.md) · [Original M7 candidate](../../candidate/README.md)

Run from the linked M7 checkout with the selected single-CPU affinity. Set `PYTHON312` to the approved interpreter, `STOCK_AVL` to the reviewed executable and `VSM_CACHE` to the reviewed unpacked VSM distribution. Set `PRIVATE_BUILDS` to an existing permission-restricted, writable directory on the Linux filesystem. Use the Git for Windows binary `git.exe` from WSL. The archive command pins line-ending conversion and the tar file mode mask so the source archive matches the recorded seal.

~~~sh
umask 077
unset PYTHONPATH PYTHONHOME LD_PRELOAD LD_AUDIT
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export UV_CONCURRENT_BUILDS=1 UV_CONCURRENT_DOWNLOADS=1 UV_CONCURRENT_INSTALLS=1 RAYON_NUM_THREADS=1
export UV_OFFLINE=1 UV_NO_CONFIG=1 UV_PYTHON_DOWNLOADS=never
REV=8a795b22a04e0728ea89ebef56c839b43b492f2c
OUT=$(mktemp -d "$PRIVATE_BUILDS/recovery.XXXXXXXX")
mkdir "$OUT/source" "$OUT/dist" "$OUT/rebuild"

git.exe -c core.autocrlf=true -c tar.umask=0002 archive --format=tar "$REV" \
  src pyproject.toml README.md LICENSE > "$OUT/source.tar"
tar -xf "$OUT/source.tar" -C "$OUT/source"
(cd "$OUT/source" && uv build --wheel --offline --out-dir "$OUT/dist")
(cd "$OUT/source" && uv build --wheel --offline --out-dir "$OUT/rebuild")
WHEEL=planeopt-0.1.0-py3-none-any.whl
cmp "$OUT/dist/$WHEEL" "$OUT/rebuild/$WHEEL"
sha256sum "$OUT/source.tar" "$OUT/dist/$WHEEL"

git.exe show "$REV:uv.lock" > "$OUT/source/uv.lock"
(cd "$OUT/source" && uv export --frozen --no-dev --no-emit-project --extra mcp --offline --no-header) \
  > "$OUT/requirements.txt"
uv venv --offline --python "$PYTHON312" "$OUT/venv"
PYTHON="$OUT/venv/bin/python"
uv pip sync --offline --require-hashes --only-binary :all: --link-mode copy --python "$PYTHON" "$OUT/requirements.txt"
uv pip install --offline --no-deps --link-mode copy --python "$PYTHON" "$OUT/dist/$WHEEL"
uv pip check --offline --python "$PYTHON"
~~~

The core and MCP hashes came from the unchanged lock shared with M7 `de3bd999c077e7c7dbba3ab9d10bd3a967fa283a`. The regenerated headerless export matched the M7 export after its two tool-generated header lines were removed. The first isolated probe exposed two missing VSM runtime dependencies that the M9 venv inherited from its reviewed dependency tree. The following CPython 3.12 Linux x86-64 wheel hashes came from the same Git lock.

~~~text
numba==0.66.0 --hash=sha256:0999e3ee1b18c48e1fb51d11af35ef59852c7f4f50569c9550c25faef0616ad1
llvmlite==0.48.0 --hash=sha256:416fa4c2c66c2c6dc6d0a402648c19206e548efa0aa1eff01ad5cdad0af8217d
~~~

Save those two lines as `requirements-vsm.txt` and check the seal in the table. Use `uv pip install --offline --require-hashes --no-deps --only-binary :all: --link-mode copy --python "$PYTHON" -r "$OUT/requirements-vsm.txt"`. Check the cached VSM RECORD against the table and verify each hashed member’s digest and length. Copy `VSM` and `vsm-2.3.0.dist-info` into the new environment’s site-packages, omitting bytecode caches.

The core and MCP dependency check passed. After copying VSM, the distribution check reported four VSM requirements that are also absent from the M9 reference environment. They were `odfpy`, `scikit-learn`, `screeninfo` and `surfplanadapter`. The first expanded import probe used the module name `WingGeometry` as its class name and failed on the original M9 installation. The corrected probe imported the production `Wing` class along with `BodyAerodynamics` and `Solver` on both installations without invoking a solve.

From outside the repository, use the installed interpreters with `-I -B`. Verify that `planeopt.__file__` resolves inside each venv and call `fingerprint._package_digest()` and `fingerprint.require_unchanged_package()`. The archived M9 installation returned its published model pin `1bfe21780f626837606f393437315a5c46cfd68c5d70b26fd3d4be2b3668f6ce`. The new installation returned the recovery pin above. With `fw_successor_routine_bindings`, compare `model_bindings()` across the two environments and call `native_bindings(RoutineServerSettings(avl_path=Path(STOCK_AVL)))` to check stock AVL bytes without running it. The modeling profile, AeroSandbox, NeuralFoil, NumPy, SciPy and the VSM source and runtime versions matched M9. All versions of distributions selected for the recovery environment matched their M9 counterparts.

The historical Flow5 worker and three libraries were unavailable during A-BUILD-01. Flow5 was therefore outside the build checks and requires its own binding verification against the M7 native pins before use. B06 retains its published contour exclusions. B19’s Flow5 comparisons and the numerical VSM results require their authorized checks. W9 remains open for the final CAD clearance check. [M7 native pins](../../candidate/README.md)
