#!/usr/bin/env bash
# Mesh, solve and reconstruct one prepared OpenFOAM 14 SA case.
set -eo pipefail

cd "${1:?usage: solve-sa.sh PREPARED_CASE}"
test -f setup.json
test ! -f done
test ! -d processor0
trap 'status=$?; printf "%s exit=%s\n" "$(date -Is)" "$status" > FAILED; exit "$status"' ERR

source /opt/openfoam14/etc/bashrc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C

sha256sum 0/{U,p,nuTilda,nut} system/{blockMeshDict,snappyHexMeshDict,controlDict,functions,fvSchemes,fvSolution,decomposeParDict} \
    constant/{physicalProperties,momentumTransport,geometry/wing.stl} > inputs.sha256
surfaceCheck constant/geometry/wing.stl > log.surface 2>&1
grep -q 'Surface is closed' log.surface
grep -q 'Number of unconnected parts : 1' log.surface
blockMesh > log.block 2>&1
snappyHexMesh -overwrite > log.snap 2>&1
checkMesh > log.check 2>&1
grep -q 'Mesh OK' log.check
decomposePar > log.decomp 2>&1
mpirun -np 8 --bind-to none foamRun -parallel > log.solve 2>&1
grep -q 'Finalising parallel run' log.solve
reconstructPar -latestTime > log.reconstruct 2>&1
foamPostProcess -solver incompressibleFluid -func wallShearStress -latestTime > log.shear 2>&1
foamPostProcess -solver incompressibleFluid -func yPlus -latestTime > log.yplus 2>&1
last=$(python3 -c 'import json; print(json.load(open("setup.json"))["stopping"]["iteration_limit"])')
test -s "$last/p"
test -s "$last/wallShearStress"
test -s "$last/yPlus"
test -s postProcessing/aircraftLoads/0/forces.dat
touch done
