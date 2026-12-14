#!/usr/bin/env bash
# Run P07 follow-ups serially and keep the reconstructed evidence within the desktop disk budget.
set -o pipefail

tools=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
historical=$(realpath "${1:?usage: run-followup-sa.sh HISTORICAL_RUNS SWEEP_SECTIONS CFD_SOURCE ORIGINAL_AUDIT SCRATCH FX_COORDINATES}")
sweep=$(realpath "${2:?}")
cfd_source=$(realpath "${3:?}")
audit=$(realpath "${4:?}")
scratch=$(realpath "${5:?}")
coords=$(realpath "${6:?}")
test -d "$scratch/history-sa-5" || exit 2
exec >>"$scratch/followup-queue.log" 2>&1

release_ranks() {
    local case_dir last field
    for case_dir in "$1"/*; do
        if [[ ! -d "$case_dir" || ! -e "$case_dir/done" ]]; then
            continue
        fi
        case_dir=$(realpath "$case_dir")
        if [[ "$case_dir" != "$scratch/"* || ! -e "$case_dir/log.reconstruct" ]]; then
            return 2
        fi
        last=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stopping"]["iteration_limit"])' "$case_dir/setup.json")
        for field in p U phi nut nuTilda wallShearStress yPlus; do
            if ! test -s "$case_dir/$last/$field"; then
                printf '%s skipped rank cleanup: incomplete field %s in %s\n' "$(date -Is)" "$field" "$case_dir"
                continue 2
            fi
        done
        rm -rf -- "$case_dir"/processor{0..7}
        printf '%s retained reconstructed %s and force history in %s\n' "$(date -Is)" "$last" "$case_dir"
    done
}

failed=0
stage() {
    local out="$1"
    shift
    local free
    if [[ -d /mnt/c ]]; then
        free=$(df -B1 --output=avail /mnt/c | tail -1)
        if (( free < 120000000000 )); then
            printf '%s host disk floor reached before %s\n' "$(date -Is)" "$out"
            exit 2
        fi
    fi
    printf '%s starting %s\n' "$(date -Is)" "$out"
    if "$@"; then
        printf '%s complete %s\n' "$(date -Is)" "$out"
    else
        printf '%s failed %s\n' "$(date -Is)" "$out"
        failed=1
    fi
    release_ranks "$out"
}

# The initial historical cases and their mesh-generation logs stay in scratch.
release_ranks "$scratch/history-sa-5"
stage "$scratch/reference-sa" bash "$tools/run-reference-sa.sh" "$coords" "$cfd_source" "$scratch/reference-sa"
stage "$scratch/b19-issue28-sa-12" bash "$tools/run-b19-sa.sh" "$audit/mesh5" "$scratch/b19-issue28-sa-12" 12
PAIR_ONLY=1 SURFACE_LEVEL=4 stage "$scratch/history-sa-coarse-5" bash "$tools/run-history-sa.sh" \
    "$historical" "$sweep" "$cfd_source" "$scratch/history-sa-coarse-5" 5
B19_SPEED_M_S=12 stage "$scratch/b19-issue28-full-sa-12" bash "$tools/run-b19-sa.sh" \
    "$audit/meshFull" "$scratch/b19-issue28-full-sa-12" 3.39444 8.39444
continue_c4_pair() {
    local destination="$scratch/history-sa-5-continued"
    local shape result=0
    mkdir "$destination" || return 2
    for shape in c4 c4-sweep-only; do
        local name="$shape-alpha-5"
        if ! bash "$tools/continue-sa.sh" "$scratch/history-sa-5/$name" "$destination/$name" 800; then
            result=1
        fi
    done
    return "$result"
}

stage "$scratch/history-sa-5-continued" continue_c4_pair
REUSE_GRID_DIR="$scratch/history-sa-5" stage "$scratch/history-sa-6" bash "$tools/run-history-sa.sh" \
    "$historical" "$sweep" "$cfd_source" "$scratch/history-sa-6" 6

printf '%s all follow-up stages finished, status=%s\n' "$(date -Is)" "$failed"
exit "$failed"
