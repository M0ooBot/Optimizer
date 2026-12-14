#!/usr/bin/env bash
# Use the exact finned issue STL and a linearly coarser wall refinement recipe.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
full=$(realpath "${1:?usage: run-finned-coarse-sa.sh SAVED_FINNED_CASE NEW_OUTPUT_ROOT}")
out=$(realpath -m "${2:?}")
if [[ -d /mnt/c ]]; then
    free=$(df -B1 --output=avail /mnt/c | tail -1)
    if (( free < 120000000000 )); then
        printf '%s host disk floor reached before %s\n' "$(date -Is)" "$out"
        exit 2
    fi
fi
stl=$(sha256sum "$full/constant/geometry/wing.stl" | cut -d' ' -f1)
test "$stl" = d77c8a58e9ae1686a2eb9ed9973d4d03a51c2edf69253183f5c9d388c4f31e2a
mkdir "$out" "$out/mesh-seed"
exec >>"$out/queue.log" 2>&1
cd "$out/mesh-seed"
source /opt/openfoam14/etc/bashrc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C
mkdir constant
cp -a "$full/0" "$full/system" "$full/setup.json" .
cp -a "$full"/constant/{geometry,physicalProperties,momentumTransport} constant/
printf '%s preparing the coarser finned grid\n' "$(date -Is)"
foamDictionary system/snappyHexMeshDict -entry castellatedMeshControls/refinementSurfaces/wing/level -set '(3 4)' > config.log
python3 - <<'PY'
import json
from pathlib import Path

path = Path("setup.json")
setup = json.loads(path.read_text())
mesh = setup["mesh"]
if (mesh["surface_level"], mesh["feature_level"]) != (4, 5):
    raise ValueError("Expected the frozen finned issue mesh with levels 4 and 5")
mesh.update(surface_level=3, feature_level=4)
path.write_text(json.dumps(setup, indent=2) + "\n")
PY
surfaceCheck constant/geometry/wing.stl > log.surface 2>&1
grep -q 'Surface is closed' log.surface
blockMesh > log.block 2>&1
snappyHexMesh -overwrite > log.snap 2>&1
checkMesh > log.check 2>&1
grep -q 'Mesh OK' log.check
sha256sum system/{blockMeshDict,snappyHexMeshDict} constant/polyMesh/{points,faces,owner,neighbour,boundary} > grid.sha256
printf '%s coarser finned grid ready, starting the neutral 12 m/s matrix\n' "$(date -Is)"
B19_SPEED_M_S=12 AERO29_RELEASE_RANKS=1 bash "$tools/run-b19-sa.sh" "$PWD" "$out/cases" 5.89444 3.39444 8.39444
touch "$out/done"
