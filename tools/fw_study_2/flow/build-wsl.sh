#!/usr/bin/env bash
# Tested with Ubuntu 26.04 WSL, qmake6, and GCC 15.
set -euo pipefail
repo="$(cd "$(dirname "$0")" && pwd)"
root="$(realpath -m "$1")"
mkdir -p "$root"
build="$root/build"
source="$root/upstream"
pin=498394f34520513bb110a0d7a21c230f97ae943b

git clone --branch v7.58 --depth 1 https://github.com/techwinder/flow5.git "$source"
test "$(git -C "$source" rev-parse HEAD)" = "$pin"
# Ubuntu ships unsuffixed OpenBLAS libraries and distro LAPACK headers.
# The qmake -Wsfinae-incomplete=0 setting is unsupported by GCC 15.
sed -i 's/-lopenblasp/-lopenblas/g; /Wsfinae-incomplete/d' \
    "$source/flow5-lib/flow5-lib.pro" "$source/flow5-app/flow5-app.pro" "$source/flow5-io-lib/flow5-io-lib.pro"
(
    cd "$source"
    git grep -lz '<openblas/' -- flow5-lib flow5-app |
        xargs -0 sed -i 's,<openblas/lapack.h>,<lapack.h>,g; s,<openblas/cblas.h>,<cblas.h>,g'
    git diff > "$root/ubuntu-build.patch"
)
mkdir "$build"
(
    cd "$build"
    qmake6 "$source/flow5.pro" CONFIG+=ordered
    make -j3
)
cmake -S "$repo" -B "$root/worker" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DFLOW5_SOURCE="$source" -DFLOW5_BUILD="$build"
cmake --build "$root/worker" -j 3
sha256sum "$build"/{flow5-app/flow5,flow5-lib/libflow5-lib.so,flow5-io-lib/libflow5-io-lib.so,XFoil-lib/libXFoil.so} \
    "$root/worker/fw2_flow5_worker" > "$root/binaries.sha256"