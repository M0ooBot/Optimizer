#!/usr/bin/env bash
# Keep the archived case read-only. Link its fields into a fresh sampling directory.
set -eo pipefail

src=$(realpath "${1:?usage: postprocess-yplus.sh SAVED_CASE NEW_SAMPLING_DIR}")
out=$(realpath -m "${2:?}")
last=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stopping"]["iteration_limit"])' "$src/setup.json")
mkdir "$out"
cp -as "$src/system" "$src/constant" "$src/$last" "$out"
cd "$out"
if test -e "$last/yPlus"; then
    printf 'The saved case already has a yPlus field. Use that file directly.\n' >&2
    exit 1
fi
source /opt/openfoam14/etc/bashrc
foamPostProcess -solver incompressibleFluid -func yPlus -time "$last" > log.yplus 2>&1
test -s "$last/yPlus"
