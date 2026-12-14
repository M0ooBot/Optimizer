#!/usr/bin/env bash
# Build the upstream XFOIL 6.99 replay binary in an empty working directory.
set -euo pipefail

archive=xfoil6.99.tgz
curl -fL https://web.mit.edu/drela/Public/web/xfoil/xfoil6.99.tgz -o "$archive"
echo "5c0250643f52ce0e75d7338ae2504ce7907f2d49a30f921826717b8ac12ebe40  $archive" | sha256sum -c
tar -xzf "$archive"
compiler="${XFOIL_FC:-gfortran-16}"
make -j1 -C Xfoil/plotlib PLTLIB=libPlt_gDP.a FC="$compiler" DP=-fdefault-real-8
make -j1 -C Xfoil/bin xfoil FC="$compiler" CHK=-fallow-argument-mismatch INSTALLCMD=true
sha256sum Xfoil/bin/xfoil
