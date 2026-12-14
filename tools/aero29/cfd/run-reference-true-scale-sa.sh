#!/usr/bin/env bash
# Check the measured wing at its Table 5.1 dimensions and smaller cells per span.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
coords=$(realpath "${1:?usage: run-reference-true-scale-sa.sh APPENDIX_A_CSV CFD_SOURCE NEW_OUTPUT_DIR}")
cfd_source=$(realpath "${2:?}")
out=$(realpath -m "${3:?}")
if [[ -d /mnt/c ]]; then
    free=$(df -B1 --output=avail /mnt/c | tail -1)
    if (( free < 120000000000 )); then
        printf '%s host disk floor reached before %s\n' "$(date -Is)" "$out"
        exit 2
    fi
fi
mkdir "$out"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C

py="${PYTHON:-python3}"
"$py" "$tools/reference-sections.py" "$coords" "$out/sections.json" --chord-mm 88.9
sha256sum "$coords" "$out/sections.json" > "$out/geometry-inputs.sha256"
sha=$(sha256sum "$out/sections.json" | cut -d' ' -f1)
# At exact scale the pilot cell size would be about 0.03941 m. Use 0.033 m here.
speed=$(python3 -c 'print(1e5 * 1.5330881413253555e-5 / .0889)')
"$py" "$tools/prepare-sa.py" --sections "$out/sections.json" --sections-sha256 "$sha" \
    --cfd-source "$cfd_source" --output "$out/fx63137-alpha-4" --speed "$speed" --alpha 4 \
    --reference-area 0.03161284 --reference-chord 0.0889 --base-cell 0.033
source /opt/openfoam14/etc/bashrc
foamDictionary "$out/fx63137-alpha-4/system/controlDict" -entry purgeWrite -set 1 > "$out/log.retention"
bash "$tools/solve-sa.sh" "$out/fx63137-alpha-4"
bash "$tools/release-rank-fields.sh" "$out/fx63137-alpha-4" "$out"
touch "$out/done"
