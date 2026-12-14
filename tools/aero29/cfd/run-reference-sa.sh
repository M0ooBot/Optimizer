#!/usr/bin/env bash
# Re=100,000 at 4 degrees. Use the modified profile in the associated thesis.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
coords=$(realpath "${1:?usage: run-reference-sa.sh APPENDIX_A_CSV CFD_SOURCE NEW_OUTPUT_DIR}")
cfd_source=$(realpath "${2:?}")
out=$(realpath -m "${3:?}")
mkdir "$out"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C

py="${PYTHON:-python3}"
"$py" "$tools/reference-sections.py" "$coords" "$out/sections.json"
sha256sum "$coords" "$out/sections.json" > "$out/geometry-inputs.sha256"
sha=$(sha256sum "$out/sections.json" | cut -d' ' -f1)
# Preserve mesh recipe and roughly match the frozen bare B19 surface cell size per span.
"$py" "$tools/prepare-sa.py" --sections "$out/sections.json" --sections-sha256 "$sha" \
    --cfd-source "$cfd_source" --output "$out/fx63137-alpha-4" --speed 20.11926799639574 \
    --alpha 4 --reference-area 0.02322576 --reference-chord 0.0762 --base-cell 0.03377924
bash "$tools/solve-sa.sh" "$out/fx63137-alpha-4"
touch "$out/done"
