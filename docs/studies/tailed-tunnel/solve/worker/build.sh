#!/usr/bin/env bash
# usage: build.sh TOOL_DIR OUT_DIR
# TOOL_DIR is the output of docs/studies/fw-flow5-pitch/flow5/build.sh. It is only read.
set -euo pipefail
tool=$(realpath "$1"); out=$(realpath -m "$2"); here=$(cd "$(dirname "$0")" && pwd)
. "$tool/env.sh"
sys=$tool/sysroot
lib=$sys/usr/lib/x86_64-linux-gnu
export CPLUS_INCLUDE_PATH=$sys/usr/include/x86_64-linux-gnu/openblas-pthread:$sys/usr/include/opencascade:$sys/usr/include
export C_INCLUDE_PATH=$CPLUS_INCLUDE_PATH LIBRARY_PATH=$lib/openblas-pthread:$lib
cmake -S "$here" -B "$out" -G Ninja -DFLOW5_SOURCE="$tool/upstream" -DFLOW5_BUILD="$tool/build" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$sys/usr" \
    -DCMAKE_EXE_LINKER_FLAGS="-L$lib -Wl,-rpath-link,$LD_LIBRARY_PATH"
cmake --build "$out" --parallel 4
