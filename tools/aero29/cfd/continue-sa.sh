#!/usr/bin/env bash
# Continue a settled-field candidate on exactly its existing OpenFOAM grid.
set -eo pipefail

src=$(realpath "${1:?usage: continue-sa.sh RECONSTRUCTED_CASE NEW_CASE END_ITERATION}")
out=$(realpath -m "${2:?}")
end="${3:?}"
test -f "$src/done"
start=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stopping"]["iteration_limit"])' "$src/setup.json")
[[ "$end" =~ ^[0-9]+$ ]] && ((end >= start + 80))
mkdir "$out"
cd "$out"
trap 'status=$?; printf "%s exit=%s\n" "$(date -Is)" "$status" > FAILED; exit "$status"' ERR
cp -a "$src/constant" "$src/system" "$src/$start" "$src/setup.json" "$src/log.check" .
if test -f "$src/geometry.json"; then
    cp -a "$src/geometry.json" "$src/mesh-settings.json" .
fi

source /opt/openfoam14/etc/bashrc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C
foamDictionary system/controlDict -entry startFrom -set latestTime > config.log
foamDictionary system/controlDict -entry endTime -set "$end" >> config.log
foamDictionary system/functions -entry finalFields/writeTimes -set "($end)" >> config.log
python3 - "$end" <<'PY'
import json
from pathlib import Path
import sys

p = Path("setup.json")
setup = json.loads(p.read_text())
setup["stopping"]["iteration_limit"] = int(sys.argv[1])
p.write_text(json.dumps(setup, indent=2) + "\n")
PY

decomposePar -latestTime > log.decomp 2>&1
mpirun -np 8 --bind-to none foamRun -parallel > log.continuation 2>&1
grep -q 'Finalising parallel run' log.continuation
test -s "postProcessing/aircraftLoads/$start/forces.dat"
for name in aircraftLoads outerFlux outletFlux; do
    for earlier in "$src/postProcessing/$name"/*; do
        if ! test -e "postProcessing/$name/${earlier##*/}"; then
            cp -a "$earlier" "postProcessing/$name/"
        fi
    done
done
cat "$src/log.solve" log.continuation > log.solve
reconstructPar -latestTime > log.reconstruct 2>&1
foamPostProcess -solver incompressibleFluid -func wallShearStress -latestTime > log.shear 2>&1
foamPostProcess -solver incompressibleFluid -func yPlus -latestTime > log.yplus 2>&1
test -s "$end/p"
test -s "$end/wallShearStress"
test -s "$end/yPlus"
touch done
