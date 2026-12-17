# Flow5 binary recovery

A-FLOW-01 restored the exact M4 headless worker and three qualified libraries on Ubuntu 26.04 x86-64 under WSL2 on 17 December 2026. SHA-256 checks passed on the build outputs and the retained copies. A separate loader check with an empty private temporary directory resolved all three Flow5 libraries from the retained copy. [M4 provenance](../../m4/flow5/provenance.json) · [Study 2 native build](https://github.com/M0ooBot/Optimizer/tree/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/flow)

| File in the retained layout | SHA-256 |
| --- | --- |
| `worker/fw2_flow5_worker` | `81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75` |
| `flow5-io-lib/libflow5-io-lib.so.1` | `662e3509f0fd28200a15bf4c09b2316e2b045d63270c9cca72d4d8c23bca3b58` |
| `flow5-lib/libflow5-lib.so.1` | `3d65efa4be4b4830cb6bd8df85d22e4d69a73ef2b7bf1e8d6bba64b5e0e8c5e0` |
| `XFoil-lib/libXFoil.so.1` | `42904e5b307dfffc5c5f7f3204bf3f5825a91f9995d47ce144eabb08fb5660dc` |

## Reproduce the build

Use the Study 2 package versions and Linux source bytes at `a78b47fbd62a3b83396267892227eb41eb526409`. The build used GCC/G++ 15.2.0-16ubuntu1, Qt/qmake 6.10.2, CMake 4.2.3 and Ninja 1.13.2. The upstream tag is Flow5 `v7.58` at `498394f34520513bb110a0d7a21c230f97ae943b`. The M4 upstream patch is byte-identical to the Study 2 Ubuntu compatibility patch. It adjusts Ubuntu OpenBLAS paths and removes a GCC-incompatible warning option. Use the exact archived M4 adapter and mesh export include. Their line endings differ from the current Windows checkout. [Build packages](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/flow/build-packages.txt) · [Upstream patch](../../m4/flow5/upstream.patch) · [M4 build adapter archive](../../m4/flow5/timed-source.tar.gz)

| Input | SHA-256 |
| --- | --- |
| M4 `upstream.patch` | `45cbcf211bf86b80d2f86771a8cf331c354c0b9377042050c025dfedcf8b5d91` |
| M4 `timed-source.tar.gz` | `0637b91e628a4a510f01fdf0db6a08a30eb0cc439ea9191fc9190593bf961b05` |
| Archived `tools/fw_m4_flow_build.py` | `355f750e1c693ab3c90f10460776c5fdf176f48e6f15cd0f14cfedbea9f26863` |
| Archived `tools/fw_m4_flow_mesh.inc` | `e1d9a67173c899606d2bb7716d941f7630b101d7d532a7da88aab05d8bf3da1c` |
| Study 2 `tools/fw_study_2/flow/worker.cpp` | `de436078b50e119d6239111cb764d687fb58ab72bd32e86f01e78ba534f9fa69` |
| Study 2 `tools/fw_study_2/flow/CMakeLists.txt` | `38a7e6d63a8ede08944235eb78305ecae8b3ea1a830dd580e3e13be43a01c8ac` |

Run from the repository root in WSL during a coordinated build window. Set `FLOW5_TMP` to the Linux system temporary directory, `STUDY2` to a directory populated from the pinned repository tree with `git archive`, and `ADAPTER_STAGE` to a fresh private directory. Check the patch, archive and Study 2 input hashes before building. Recheck the adapter and include hashes after extraction. The historical aliases are the source tree `fw2-flow-upstream`, the qmake shadow tree `fw2-flow-build` and the M4 adapter output `fw-m4-flow-build`. Keep the original aliases when reproducing the worker digest because the linked binary embeds the absolute qmake library directories in its ELF `DT_RUNPATH`. [Original path aliases](../workflow/b19/reduced/manifest.json) · [Shared reservation procedure](../../../../FW_SOLVER_PUBLIC_RECOVERY.md)

```sh
set -eu
umask 077
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
flow_record="$PWD/docs/studies/fw-integration/m4/flow5"
flow_source="$FLOW5_TMP/fw2-flow-upstream"
flow_lib_build="$FLOW5_TMP/fw2-flow-build"
flow_worker_build="$FLOW5_TMP/fw-m4-flow-build"
for flow_dir in "$flow_source" "$flow_lib_build" "$flow_worker_build" "$ADAPTER_STAGE"; do
    test ! -e "$flow_dir" && test ! -L "$flow_dir" || exit 1
done
mkdir -m 700 "$flow_source" "$flow_lib_build" "$ADAPTER_STAGE"
git -c core.autocrlf=false clone --single-branch --branch v7.58 --depth 1 \
    https://github.com/techwinder/flow5.git "$flow_source"
test "$(git -C "$flow_source" rev-parse HEAD)" = 498394f34520513bb110a0d7a21c230f97ae943b
git -C "$flow_source" apply --check "$flow_record/upstream.patch"
git -C "$flow_source" apply "$flow_record/upstream.patch"
(cd "$flow_lib_build" && qmake6 "$flow_source/flow5.pro" CONFIG+=ordered && make -j3)
sha256sum "$flow_lib_build/flow5-io-lib/libflow5-io-lib.so.1" \
    "$flow_lib_build/flow5-lib/libflow5-lib.so.1" "$flow_lib_build/XFoil-lib/libXFoil.so.1"
```

Require all three library hashes to match the table before building the worker. The archived adapter independently checks the upstream revision, both Study 2 worker input hashes and the linked library bytes. It builds the M4 worker with the larger foil budget and mesh export. [M4 worker procedure](../../m4/flow5/README.md#evidence-and-verification)

```sh
tar -xf "$flow_record/timed-source.tar.gz" -C "$ADAPTER_STAGE" -- \
    tools/fw_m4_flow_build.py tools/fw_m4_flow_mesh.inc
python3 -B "$ADAPTER_STAGE/tools/fw_m4_flow_build.py" \
    "$STUDY2" "$flow_source" "$flow_lib_build" "$flow_worker_build"
sha256sum "$flow_worker_build/worker/fw2_flow5_worker"
```

## Start from the retained copy

Store the worker and three library files under the relative names in the table in a private persistent Linux directory. When copying the three library aliases, dereference them and preserve their exact `.so.1` basenames. Rehash the copied files. Use a private environment file with `FLOW5_WORKER`, `FLOW5_IO_LIB`, `FLOW5_CORE_LIB` and `XFOIL_LIB` set to those persistent files. The recovery used mode 0700 for the retained directory and 0600 for the environment file.

The MCP server takes the worker and each of the three libraries as explicit operator paths. Its routine worker checks the bindings, clears inherited `LD_PRELOAD` and `LD_AUDIT`, and replaces `LD_LIBRARY_PATH` with the reviewed library directories before dispatch. The native launch inherits that search path. The focused harness sets the same search path from its own bound library arguments. The original temporary build trees can be absent. [Binary bindings](../../../../../src/planeopt/fw_successor_routine_bindings.py) · [Routine worker](../../../../../src/planeopt/fw_successor_routine_worker.py) · [Native launch](../../../../../src/planeopt/fw_successor_flow.py) · [Focused procedure](focused/README.md)

```sh
. "$FLOW5_ENV"
env -u LD_LIBRARY_PATH -u LD_PRELOAD -u LD_AUDIT \
    "$SERVER_PYTHON" -m planeopt.mvp_server \
    --designs-root "$DESIGNS" --catalog "$CATALOG" --routine-avl "$STOCK_AVL" \
    --routine-flow5 "$FLOW5_WORKER" --routine-flow5-lib "$FLOW5_IO_LIB" \
    --routine-flow5-lib "$FLOW5_CORE_LIB" --routine-flow5-lib "$XFOIL_LIB"
```

For a caller outside those harnesses, supply the three reviewed directories on `LD_LIBRARY_PATH` in the native exec environment. The loader check below isolates the Linux system temporary directory in a private mount namespace and leaves the host mounts intact. Inspect the output for each exact retained path and any unresolved entries. Follow the hash table when verifying the resolved files.

```sh
. "$FLOW5_ENV"
flow_lib_path="$(dirname "$FLOW5_IO_LIB"):$(dirname "$FLOW5_CORE_LIB"):$(dirname "$XFOIL_LIB")"
bwrap --ro-bind / / --tmpfs /tmp -- \
    env -u LD_PRELOAD -u LD_AUDIT LD_LIBRARY_PATH="$flow_lib_path" ldd "$FLOW5_WORKER"
```

## Recovery result and limits

The build and retained-copy checks ran from 04:48:44.595 to 04:56:33.242 UTC. The build used CPUs 0–7, three qmake build jobs, one math thread per library and a 6,144 MiB aggregate cgroup limit with swap disabled. Peak cgroup memory was 2,125.11 MiB and there were zero limit or out-of-memory events. The workload, monitor and cgroup had exited before release. The subsequent isolated loader check confirmed the three bound SONAMEs and no unresolved dependencies with the old temporary directories hidden.

The full qmake build also produced the ancillary Qt application `flow5-app/flow5`. Its rebuilt SHA-256 was `c1d04030d69171d4da2245de01ff15aa90407a1032478f308dcdd3172bb8b512`, compared with the Study 2 pin `fd42de2ac04029bef6aadb32e314b7b1b42012e1511f452e82896807158d4a49`. The application was unused in the recovery and sits outside the service's four-file binding. The exercise covered build identity and dynamic loading. Numerical dispatch, an eligible installed-client diagnostic and timing require their own evidence. [Study 2 binary pins](https://github.com/M0ooBot/Optimizer/blob/a78b47fbd62a3b83396267892227eb41eb526409/docs/studies/fw-study-2/flow/binaries.sha256)
