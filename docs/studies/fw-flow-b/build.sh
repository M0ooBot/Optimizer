set -eu
src=tools/fw_study_2/flow
mkdir -p "$1/src"
cp "$src/CMakeLists.txt" "$1/src/"
sed 's/foils.size() < 11/foils.size() < 64/' "$src/worker.cpp" > "$1/src/worker.cpp"
grep -q 'foils.size() < 64' "$1/src/worker.cpp"
if [ "${4:-}" = audit ]; then
    sed -i -e '1i#include <fstream>\n#include <cstdlib>' -e "/registeredPlane->restoreMesh();/r $(dirname "$0")/mesh.inc" "$1/src/worker.cpp"
    grep -q FW_EXPORT_VORTICES "$1/src/worker.cpp"
fi
cmake -S "$1/src" -B "$1/worker" -G Ninja -DFLOW5_SOURCE="$2" -DFLOW5_BUILD="$3" -DCMAKE_BUILD_TYPE=Release
cmake --build "$1/worker" --parallel 2
