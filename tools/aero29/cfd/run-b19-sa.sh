#!/usr/bin/env bash
# Replay issue 28's fine bare-wing grid from clean initial fields.
set -eo pipefail

src=$(realpath "${1:?usage: run-b19-sa.sh SAVED_MESH5 NEW_OUTPUT_DIR}")
out=$(realpath -m "${2:?usage: run-b19-sa.sh SAVED_MESH5 NEW_OUTPUT_DIR}")
case "$out/" in
    "$src/"*) printf 'Output must be outside the saved case\n' >&2; exit 2 ;;
esac
case "$src/" in
    "$out/"*) printf 'Output must not contain the saved case\n' >&2; exit 2 ;;
esac
test -f "$src/constant/polyMesh/points"
test -f "$src/setup.json"
test -f "$src/0/U"
mkdir "$out"
exec >>"$out/queue.log" 2>&1

source /opt/openfoam14/etc/bashrc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export LC_ALL=C

for alpha in 0 8; do
    case_dir="$out/alpha-$alpha"
    mkdir "$case_dir"
    cd "$case_dir"
    trap 'err=$?; trap - ERR; printf "%s alpha=%s exit=%s\n" "$(date -Is)" "$alpha" "$err" > FAILED; exit "$err"' ERR
    printf '%s alpha=%s preparing\n' "$(date -Is)" "$alpha"
    cp -a "$src/0" "$src/system" "$src/constant" "$src/setup.json" .
    python3 - "$alpha" <<'PY'
import json
import math
import re
import sys
from pathlib import Path

setup_path = Path("setup.json")
setup = json.loads(setup_path.read_text())
if setup["alpha_deg"] != 4 or setup["stopping"]["iteration_limit"] != 500:
    raise ValueError("Expected the saved 4 degree, 500-iteration issue case")

speed = setup["speed_m_s"]
if not math.isclose(speed, 9.649435416203673, abs_tol=1e-12):
    raise ValueError("Unexpected issue case airspeed")
alpha = int(sys.argv[1])
setup["alpha_deg"] = alpha
angle = math.radians(alpha)
old_angle = math.radians(4)
old_vector = (0., speed * math.sin(old_angle), -speed * math.cos(old_angle))
new_vector = f"(0 {speed * math.sin(angle):.12g} {-speed * math.cos(angle):.12g})"
path = Path("0/U")
text = path.read_text()
pattern = r"uniform\s+\(\s*([-+.\dEe]+)\s+([-+.\dEe]+)\s+([-+.\dEe]+)\s*\)"
matches = list(re.finditer(pattern, text))
if len(matches) != 4 or any(
    not all(math.isclose(float(x), y, abs_tol=1e-10) for x, y in zip(m.groups(), old_vector))
    for m in matches
):
    raise ValueError("Expected identical saved Freestream vectors in four field entries")

path.write_text(re.sub(pattern, f"uniform {new_vector}", text))
setup_path.write_text(json.dumps(setup, indent=2) + "\n")
PY
    sha256sum "$src/setup.json" 0/U system/{controlDict,functions,fvSchemes,fvSolution,decomposeParDict} \
        constant/{physicalProperties,momentumTransport,geometry/wing.stl,polyMesh/{points,faces,owner,neighbour,boundary}} > inputs.sha256
    checkMesh > log.check 2>&1
    grep -q 'Mesh OK' log.check
    grep -q '719232' log.check
    decomposePar > log.decomp 2>&1
    printf '%s alpha=%s solving\n' "$(date -Is)" "$alpha"
    mpirun -np 8 --bind-to none foamRun -parallel > log.solve 2>&1
    grep -q 'Finalising parallel run' log.solve
    reconstructPar -latestTime > log.reconstruct 2>&1
    foamPostProcess -solver incompressibleFluid -func wallShearStress -latestTime > log.shear 2>&1
    test -s 500/p
    test -s 500/wallShearStress
    test -s postProcessing/aircraftLoads/0/forces.dat
    touch done
    printf '%s alpha=%s complete\n' "$(date -Is)" "$alpha"
    trap - ERR
done

touch "$out/done"
