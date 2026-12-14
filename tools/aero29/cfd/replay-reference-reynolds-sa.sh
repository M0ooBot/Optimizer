#!/usr/bin/env bash
# Clean-start Reynolds replay on the retained true-scale FX 63-137 grid.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
src=$(realpath "${1:?usage: replay-reference-reynolds-sa.sh TRUE_SCALE_REFERENCE_CASE NEW_OUTPUT_DIR REYNOLDS}")
out=$(realpath -m "${2:?}")
reynolds="${3:?}"
test -f "$src/done"
grep -qE 'cells:[[:space:]]+1004018$' "$src/log.check"
mkdir "$out" "$out/fx63137-alpha-4"
cd "$out/fx63137-alpha-4"
mkdir constant
cp -a "$src/0" "$src/system" "$src/setup.json" "$src/geometry.json" "$src/mesh-settings.json" .
cp -a "$src"/constant/{geometry,physicalProperties,momentumTransport} constant/
sha256sum "$src/setup.json" "$src/0/U" "$src"/constant/polyMesh/{points,faces,owner,neighbour,boundary} > replay-source.sha256
python3 - "$reynolds" <<'PY'
import json
from math import cos, isclose, radians, sin
from pathlib import Path
import re
import sys

setup_file = Path("setup.json")
case_geometry = json.loads(Path("geometry.json").read_text())
setup = json.loads(setup_file.read_text())
chord = case_geometry["reference_chord_m"]
nu = setup["kinematic_viscosity_m2_s"]
if chord != .0889 or setup["alpha_deg"] != 4 or not isclose(setup["speed_m_s"] * chord / nu, 100000):
    raise ValueError("Expected the exact true-scale Re 100k study input")
reynolds = float(sys.argv[1])
if reynolds <= 0:
    raise ValueError("Reynolds number must be positive")
speed = reynolds * nu / chord
alpha = radians(setup["alpha_deg"])
u_file = Path("0/U")
text = u_file.read_text()
old_speed = setup["speed_m_s"]
old = (0., old_speed * sin(alpha), -old_speed * cos(alpha))
pattern = r"uniform\s+\(\s*([-+.\dEe]+)\s+([-+.\dEe]+)\s+([-+.\dEe]+)\s*\)"
matches = list(re.finditer(pattern, text))
if len(matches) != 4 or any(
    not all(isclose(float(value), target, abs_tol=1e-10) for value, target in zip(match.groups(), old))
    for match in matches
):
    raise ValueError("Expected all four frozen U input vectors to match the Re 100k condition")
value = f"uniform (0 {speed * sin(alpha):.12g} {-speed * cos(alpha):.12g})"
u_file.write_text(re.sub(pattern, value, text))
setup["speed_m_s"] = speed
setup_file.write_text(json.dumps(setup, indent=2) + "\n")
PY
bash "$tools/solve-sa.sh" "$PWD" "$src"
touch "$out/done"
