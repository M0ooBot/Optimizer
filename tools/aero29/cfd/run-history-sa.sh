#!/usr/bin/env bash
# Serial queue for the matched, bare, neutral historical geometries.
set -eo pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
historical=$(realpath "${1:?usage: run-history-sa.sh HISTORICAL_RUNS SWEEP_SECTIONS CFD_SOURCE OUTPUT [ALPHA...]}")
sweep=$(realpath "${2:?}")
cfd_source=$(realpath "${3:?}")
out=$(realpath -m "${4:?}")
shift 4
if (($# == 0)); then set -- 5; fi
mkdir "$out"
exec >>"$out/queue.log" 2>&1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LC_ALL=C

c4="$historical/evaluation-d1e95959b4c04e938044dffe99e0a22b/inputs/designs/flying-wing-1/geometry/fw3l1-c4-lw15-light2/sections.json"
c5="$historical/evaluation-a98640351aea43c1a0bcac408357a177/inputs/designs/flying-wing-1/geometry/fw3l1-c5-light/sections.json"
shapes=(c4 c4-sweep-only c5)
sections=("$c4" "$sweep" "$c5")
checksums=(
    20932724c27e91db0b909052a01df75cf7426e3e6955863f985c4316df898c4c
    2f3c0bd259ccbe809319169a0422d672c1f627b3bbc7f0f53572501425d724be
    197e60fcb42dbb95fd9af9a10cadfe2a3ab493ff625192b434b6d462170f0768
)
areas=(0.3355584039034545 0.3355584039034545 0.3319567379176614)
chords=(0.33434072357321437 0.33434072357321437 0.3447757733649475)
failed=0
for alpha in "$@"; do
    for i in "${!shapes[@]}"; do
        if [[ "${PAIR_ONLY:-0}" == 1 && "${shapes[i]}" == c5 ]]; then
            continue
        fi
        case_dir="$out/${shapes[i]}-alpha-$alpha"
        solver_args=("$case_dir")
        if [[ -n "${REUSE_GRID_DIR:-}" ]]; then
            solver_args+=("$REUSE_GRID_DIR/${shapes[i]}-alpha-5")
        fi
        printf '%s %s preparing\n' "$(date -Is)" "$case_dir"
        if "${PYTHON:-python3}" "$tools/prepare-sa.py" --sections "${sections[i]}" \
            --sections-sha256 "${checksums[i]}" --enclose "${sections[@]}" \
            --cfd-source "$cfd_source" --output "$case_dir" --speed 8.45 --alpha "$alpha" \
            --reference-area "${areas[i]}" --reference-chord "${chords[i]}" --base-cell "${BASE_CELL_M:-0.105}" \
            --surface-level "${SURFACE_LEVEL:-5}" &&
            bash "$tools/solve-sa.sh" "${solver_args[@]}"; then
            printf '%s %s complete\n' "$(date -Is)" "$case_dir"
            if [[ -n "${REUSE_GRID_DIR:-}" ]]; then
                bash "$tools/release-rank-fields.sh" "$case_dir" "$out"
            fi
        else
            printf '%s %s failed\n' "$(date -Is)" "$case_dir"
            failed=1
        fi
    done
done

if ((failed)); then
    touch "$out/FAILED"
    exit 1
fi
touch "$out/done"
