#!/usr/bin/env bash
# Reduce the two neutral B19 12 m/s pitch points at the saved forward CG.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
run=$(realpath "${1:?usage: reduce-finned-pitch.sh FINNED_PITCH_QUEUE REDUCTION_OUTPUT [ALPHA...]}")
out=$(realpath -m "${2:?}")
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C
shift 2
if (($# == 0)); then set -- 3.39444 8.39444; fi
for alpha in "$@"; do
    "${PYTHON:-python3}" "$tools/sa_reduce.py" "$run/alpha-$alpha" --name "${CASE_PREFIX:-}b19-finned-12ms-a$alpha" \
        --output "$out" --area 0.25576847416923915 --chord 0.291101177674866 --semispan 0.47370781515834215 \
        --moment-point 0 0.007493010164351341 -0.3064936194080153 \
        --sections-sha256 beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267
done
