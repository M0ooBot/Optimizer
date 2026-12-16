#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
    echo 'Usage: bash stage-stock-toolchain.sh PACKAGE_DIRECTORY NEW_WSL_DIRECTORY' >&2
    exit 2
fi

recipe=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
packages=$(realpath "$1")
prefix=$(realpath -m "$2")
if [[ "$prefix" == /mnt/* || "$prefix" == /mnt ]]; then
    echo 'Place the toolchain in a new directory on the WSL filesystem.' >&2
    exit 2
fi

cd "$packages"
sha256sum --check "$recipe/stock-packages.sha256"
mkdir -m 700 "$prefix"
mkdir "$prefix/tmp"
export TMPDIR="$prefix/tmp"

version=16-20260322-1ubuntu1
for package in gfortran-16-x86-64-linux-gnu libgcc-16-dev libgfortran-16-dev; do
    dpkg-deb --extract "${package}_${version}_amd64.deb" "$prefix"
done

driver=usr/libexec/gcc/x86_64-linux-gnu/16
dpkg-deb --fsys-tarfile "gcc-16-x86-64-linux-gnu_${version}_amd64.deb" |
    tar -x -C "$prefix" "./$driver/collect2" "./$driver/liblto_plugin.so"

# Keep the dynamic Fortran runtime identical to the installed and M5 arms.
runtime=usr/lib/x86_64-linux-gnu/libgfortran.so.5
test -r "/$runtime"
mkdir -p "$prefix/$(dirname "$runtime")"
ln -s "/$runtime" "$prefix/$runtime"
