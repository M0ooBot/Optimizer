#!/usr/bin/env bash
# Release duplicate decomposed fields only after a complete reconstructed result.
set -eo pipefail

case_dir=$(realpath "${1:?usage: release-rank-fields.sh CASE CASE_PARENT}")
root=$(realpath "${2:?}")
[[ "$case_dir" == "$root/"* ]]
test -f "$case_dir/done"
if test -f "$case_dir/retain-rank-fields"; then
    printf '%s preserved the decomposed fields in %s\n' "$(date -Is)" "$case_dir"
    exit 0
fi
test -s "$case_dir/log.reconstruct"
last=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stopping"]["iteration_limit"])' "$case_dir/setup.json")
for name in p U phi nut nuTilda wallShearStress yPlus; do
    test -s "$case_dir/$last/$name"
done
test -s "$case_dir/postProcessing/aircraftLoads/0/forces.dat"
# This is a named, generated case below the caller's output directory.
rm -rf -- "$case_dir"/processor{0..7}
printf '%s retained reconstructed %s and force history in %s\n' "$(date -Is)" "$last" "$case_dir"
