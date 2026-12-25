#!/bin/bash
# Build pinned flow5 v7.58 and the 64-foil headless worker without root.
# usage: bash build.sh DEST        (run from the Optimizer repository root; DEST must not exist)
# Follows docs/studies/fw-integration/m7/recovery/FLOW5.md. Deviations: dev packages are unpacked
# into a private sysroot, and the unused flow5-app GUI is not built.
set -eu
umask 022
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
STUDY2_COMMIT=a78b47fbd62a3b83396267892227eb41eb526409
patch="$PWD/docs/studies/fw-integration/m4/flow5/upstream.patch"
flowb="$PWD/docs/studies/fw-flow-b"
flow5dir="$PWD/docs/studies/fw-flow5-pitch/flow5"
repo=$PWD
dest=$1
sys=$dest/sysroot
lib=$sys/usr/lib/x86_64-linux-gnu

if [ ! -e "$dest/debs.sha256" ]; then
    test ! -e "$dest" || { echo "$dest exists without a finished sysroot"; exit 1; }
    mkdir -p "$dest/debs" "$sys" "$dest/study2"
    git archive $STUDY2_COMMIT | tar -x -C "$dest/study2"
    git -c core.autocrlf=false clone -q --single-branch --branch v7.58 --depth 1 https://github.com/techwinder/flow5.git "$dest/upstream"
    git -C "$dest/upstream" apply "$patch"
    cd "$dest/debs"
    # The versions in docs/studies/fw-study-2/flow/build-packages.txt plus what this machine lacks.
    apt-get install -s --no-install-recommends qt6-base-dev=6.10.2+dfsg-7 libopenblas-dev=0.3.32+ds-5 \
        liblapacke-dev=3.12.1-7ubuntu1 libocct-data-exchange-dev=7.9.2+dfsg-4 libgmsh-dev=4.14.0+ds1-1build4 > ../apt-plan.txt
    grep '^Inst' ../apt-plan.txt | sed -E 's/^Inst ([^ ]+) (\[[^]]*\] )?\(([^ ]+) .*/\1=\3/' > ../packages.txt
    apt-get download $(cat ../packages.txt) > ../download.log 2>&1
    for d in *.deb; do dpkg -x "$d" "$sys"; done
    sha256sum *.deb > ../debs.sha256
fi
cd "$repo"
test "$(git -C "$dest/upstream" rev-parse HEAD)" = 498394f34520513bb110a0d7a21c230f97ae943b
echo "45cbcf211bf86b80d2f86771a8cf331c354c0b9377042050c025dfedcf8b5d91  $patch
de436078b50e119d6239111cb764d687fb58ab72bd32e86f01e78ba534f9fa69  $dest/study2/tools/fw_study_2/flow/worker.cpp
38a7e6d63a8ede08944235eb78305ecae8b3ea1a830dd580e3e13be43a01c8ac  $dest/study2/tools/fw_study_2/flow/CMakeLists.txt" | sha256sum -c

# Headers and libraries come from the sysroot. System libraries are still searched last.
export CPLUS_INCLUDE_PATH=$sys/usr/include/x86_64-linux-gnu/openblas-pthread:$sys/usr/include/opencascade:$sys/usr/include
export C_INCLUDE_PATH=$CPLUS_INCLUDE_PATH
export LIBRARY_PATH=$lib/openblas-pthread:$lib
runtime=$lib/openblas-pthread:$lib/lapack:$lib/blas:$lib
cat > "$dest/qt.conf" <<EOF
[Paths]
Prefix=$sys/usr
ArchData=lib/x86_64-linux-gnu/qt6
Headers=include/x86_64-linux-gnu/qt6
Libraries=lib/x86_64-linux-gnu
Data=share/qt6
Binaries=lib/qt6/bin
LibraryExecutables=lib/qt6/libexec
HostPrefix=$sys/usr
HostData=lib/x86_64-linux-gnu/qt6
HostBinaries=lib/qt6/bin
HostLibraries=lib/x86_64-linux-gnu
HostLibraryExecutables=lib/qt6/libexec
EOF
mkdir -p "$dest/build"
cd "$dest/build"
LD_LIBRARY_PATH=$lib "$sys/usr/lib/qt6/bin/qmake6" -qtconf "$dest/qt.conf" "$dest/upstream/flow5.pro" \
    CONFIG+=ordered "QMAKE_LFLAGS+=-Wl,-rpath-link,$runtime"
LD_LIBRARY_PATH=$lib make -j8 sub-flow5-io-lib-make_first-ordered

worker() {
    out=$dest/$1
    mkdir -p "$out"
    cp "$dest/study2/tools/fw_study_2/flow/CMakeLists.txt" "$out/"
    sed 's/foils.size() < 11/foils.size() < 64/' "$dest/study2/tools/fw_study_2/flow/worker.cpp" > "$out/worker.cpp"
    grep -q 'foils.size() < 64' "$out/worker.cpp"
    if [ "$1" = worker-audit ]; then   # same edit as fw-flow-b/build.sh audit
        sed -i -e '1i#include <fstream>\n#include <cstdlib>\n#include <planeopp.h>' -e "/registeredPlane->restoreMesh();/r $flowb/mesh.inc" "$out/worker.cpp"
        sed -i "/retained_3d_points/r $flow5dir/doublets.inc" "$out/worker.cpp"
        # Panel centroid, normal, area and Cp in the operating-point files when FW_EXPORT_PANELS is set.
        sed -i 's/exportAllPOpps(native, true, false)/exportAllPOpps(native, true, std::getenv("FW_EXPORT_PANELS") != nullptr)/' "$out/worker.cpp"
        grep -q FW_EXPORT_VORTICES "$out/worker.cpp" && grep -q FW_EXPORT_PANELS "$out/worker.cpp"
        grep -q FW_EXPORT_DOUBLETS "$out/worker.cpp"
    fi
    LD_LIBRARY_PATH=$lib cmake -S "$out" -B "$out/build" -G Ninja -DFLOW5_SOURCE="$dest/upstream" -DFLOW5_BUILD="$dest/build" \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$sys/usr" \
        -DCMAKE_EXE_LINKER_FLAGS="-L$lib -Wl,-rpath-link,$runtime"
    LD_LIBRARY_PATH=$lib cmake --build "$out/build" --parallel 4
}
worker worker
worker worker-audit

cat > "$dest/env.sh" <<EOF
export LD_LIBRARY_PATH=$dest/build/flow5-lib:$dest/build/flow5-io-lib:$dest/build/XFoil-lib:$runtime
export QT_QPA_PLATFORM=offscreen OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
EOF
cd "$dest"
sha256sum worker/build/fw2_flow5_worker worker-audit/build/fw2_flow5_worker build/flow5-io-lib/libflow5-io-lib.so.1 \
    build/flow5-lib/libflow5-lib.so.1 build/XFoil-lib/libXFoil.so.1 | tee binaries.sha256
. ./env.sh
ldd worker/build/fw2_flow5_worker | grep 'not found' && exit 1 || echo "all libraries resolved"
