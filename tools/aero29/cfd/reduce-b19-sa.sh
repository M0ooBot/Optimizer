#!/usr/bin/env bash
# Reintegrate the three retained issue fields and the clean-start 0 and 8 degree runs.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
audit=$(realpath "${1:?usage: reduce-b19-sa.sh ORIGINAL_AUDIT B19_REPLAY NEW_YPLUS_DIR REDUCTION_OUTPUT [EXTRA_CASE...]}")
replay=$(realpath "${2:?}")
sampling=$(realpath -m "${3:?}")
out=$(realpath -m "${4:?}")
shift 4
mkdir -p "$sampling" "$out"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C

names=(b19-coarse-4 b19-fine-4 b19-finned-4 b19-fine-0 b19-fine-8)
cases=("$audit/mesh4" "$audit/mesh5" "$audit/meshFull" "$replay/alpha-0" "$replay/alpha-8")
for extra in "$@"; do
    cases+=("$(realpath "$extra")")
    names+=("b19-fine-${extra##*alpha-}")
done
for i in "${!cases[@]}"; do
    case_dir="${cases[i]}"
    name="${names[i]}"
    last=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stopping"]["iteration_limit"])' "$case_dir/setup.json")
    yplus="$case_dir/$last/yPlus"
    if ! test -s "$yplus"; then
        yplus="$sampling/$name/$last/yPlus"
        if ! test -s "$yplus"; then
            bash "$tools/postprocess-yplus.sh" "$case_dir" "$sampling/$name"
        fi
    fi
    "${PYTHON:-python3}" "$tools/sa_reduce.py" "$case_dir" --name "$name" --output "$out" \
        --area 0.25576847416923915 --chord 0.291101177674866 --semispan 0.47370781515834215 \
        --moment-point 0 0.007493010164351341 -0.3064936194080153 --yplus "$yplus" \
        --sections-sha256 beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267
done
