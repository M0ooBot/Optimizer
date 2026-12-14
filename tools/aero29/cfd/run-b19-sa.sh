#!/usr/bin/env bash
# Replay either frozen B19 issue grid from clean initial fields.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

src=$(realpath "${1:?usage: run-b19-sa.sh SAVED_CASE NEW_OUTPUT_DIR [ALPHA...]}")
out=$(realpath -m "${2:?usage: run-b19-sa.sh SAVED_CASE NEW_OUTPUT_DIR [ALPHA...]}")
case "$out/" in
    "$src/"*) printf 'Output must be outside the saved case\n' >&2; exit 2 ;;
esac
case "$src/" in
    "$out/"*) printf 'Output must not contain the saved case\n' >&2; exit 2 ;;
esac
test -f "$src/constant/polyMesh/points"
test -f "$src/setup.json"
test -f "$src/0/U"
stl=$(sha256sum "$src/constant/geometry/wing.stl" | cut -d' ' -f1)
case "$stl" in
    5c708ce0c06976588a1e35c14e2a199bae3f46468c6ab322f2c6d22652fc37ed) cells=719232 ;;
    d77c8a58e9ae1686a2eb9ed9973d4d03a51c2edf69253183f5c9d388c4f31e2a)
        cells=729729
        if [[ -f "$src/grid.sha256" ]]; then
            # The coarser full grid has the original STL and its own checked topology.
            (cd "$src"; sha256sum --check --status grid.sha256)
            grep -q 'Mesh OK' "$src/log.check"
            cells=$(awk '$1 == "cells:" {print $2}' "$src/log.check")
            [[ "$cells" =~ ^[0-9]+$ ]]
        fi
        ;;
    *) printf 'Expected an exact retained issue 28 fine bare or finned surface\n' >&2; exit 2 ;;
esac
mkdir "$out"
exec >>"$out/queue.log" 2>&1

source /opt/openfoam14/etc/bashrc
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C

shift 2
if (($# == 0)); then set -- 0 8; fi
speed_arg="${B19_SPEED_M_S:-9.649435416203673}"
for alpha in "$@"; do
    [[ "$alpha" =~ ^-?[0-9]+([.][0-9]+)?$ ]]
    case_dir="$out/alpha-$alpha"
    mkdir "$case_dir"
    cd "$case_dir"
    trap 'err=$?; trap - ERR; printf "%s alpha=%s exit=%s\n" "$(date -Is)" "$alpha" "$err" > FAILED; exit "$err"' ERR
    printf '%s alpha=%s preparing\n' "$(date -Is)" "$alpha"
    cp -a "$src/0" "$src/system" "$src/constant" "$src/setup.json" .
    if [[ "${AERO29_RELEASE_RANKS:-0}" == 1 ]]; then
        foamDictionary system/controlDict -entry purgeWrite -set 1 > log.retention
    fi
    python3 - "$alpha" "$speed_arg" <<'PY'
import json
import math
import re
import sys
from pathlib import Path

setup_path = Path("setup.json")
setup = json.loads(setup_path.read_text())
if setup["alpha_deg"] != 4 or setup["stopping"]["iteration_limit"] != 500:
    raise ValueError("Expected the saved 4 degree, 500-iteration issue case")

old_speed = setup["speed_m_s"]
if not math.isclose(old_speed, 9.649435416203673, abs_tol=1e-12, rel_tol=0):
    raise ValueError("Unexpected issue case airspeed")
alpha, speed = map(float, sys.argv[1:])
if not (speed > 0 and abs(alpha) < 90 and math.isfinite(speed)):
    raise ValueError("Expected positive finite airspeed and absolute angle below 90 degrees")
setup.update(speed_m_s=speed, alpha_deg=alpha)
angle = math.radians(alpha)
old_angle = math.radians(4)
old_vector = (0., old_speed * math.sin(old_angle), -old_speed * math.cos(old_angle))
new_vector = f"(0 {speed * math.sin(angle):.12g} {-speed * math.cos(angle):.12g})"
path = Path("0/U")
text = path.read_text()
pattern = r"uniform\s+\(\s*([-+.\dEe]+)\s+([-+.\dEe]+)\s+([-+.\dEe]+)\s*\)"
matches = list(re.finditer(pattern, text))
if len(matches) != 4 or any(
    not all(math.isclose(float(x), y, abs_tol=1e-10) for x, y in zip(m.groups(), old_vector))
    for m in matches
):
    raise ValueError("Expected identical saved freestream vectors in four field entries")

path.write_text(re.sub(pattern, f"uniform {new_vector}", text))
setup_path.write_text(json.dumps(setup, indent=2) + "\n")
PY
    sha256sum "$src/setup.json" 0/U system/{controlDict,functions,fvSchemes,fvSolution,decomposeParDict} \
        constant/{physicalProperties,momentumTransport,geometry/wing.stl,polyMesh/{points,faces,owner,neighbour,boundary}} > inputs.sha256
    checkMesh > log.check 2>&1
    grep -q 'Mesh OK' log.check
    grep -qE "cells:[[:space:]]+$cells$" log.check
    decomposePar > log.decomp 2>&1
    printf '%s alpha=%s solving\n' "$(date -Is)" "$alpha"
    mpirun -np 8 --bind-to none foamRun -parallel > log.solve 2>&1
    grep -q 'Finalising parallel run' log.solve
    reconstructPar -latestTime > log.reconstruct 2>&1
    foamPostProcess -solver incompressibleFluid -func wallShearStress -latestTime > log.shear 2>&1
    foamPostProcess -solver incompressibleFluid -func yPlus -latestTime > log.yplus 2>&1
    test -s 500/p
    test -s 500/wallShearStress
    test -s 500/yPlus
    test -s postProcessing/aircraftLoads/0/forces.dat
    touch done
    printf '%s alpha=%s complete\n' "$(date -Is)" "$alpha"
    if [[ "${AERO29_RELEASE_RANKS:-0}" == 1 ]]; then
        bash "$tools/release-rank-fields.sh" "$case_dir" "$out"
    fi
    trap - ERR
done

touch "$out/done"
