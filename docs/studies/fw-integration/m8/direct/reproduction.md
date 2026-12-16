# M7 DIRECT public comparison replay

The comparison generated from M7 `27ca95cee0d2f8f5aef95abc481d0092e4b7850f` matched the published JSON byte for byte under WSL Python 3.14.4. The 3,340,337-byte file hashes to `70de44e040c859f4971f5d843114122bd28f05e4d8b4cdf3fece705104dc7963`. The replay used one thread and started no solvers. [Pinned DIRECT instructions and evidence](https://github.com/M0ooBot/Optimizer/tree/27ca95cee0d2f8f5aef95abc481d0092e4b7850f/docs/studies/fw-integration/m7/direct)

## Reproduction

Run in WSL. Set `M8` to the absolute M8 checkout path and `SCRATCH_ROOT` to an existing disk-backed scratch directory. Windows-linked checkouts can use `git.exe` with the Windows path to M8.

```sh
set -eu
PIN=27ca95cee0d2f8f5aef95abc481d0092e4b7850f
DIRECT=docs/studies/fw-integration/m7/direct
M5="$M8/docs/studies/fw-integration/m5/original/release"
SCRATCH=$(mktemp -d "$SCRATCH_ROOT/m8-public-direct.XXXXXXXX")
M8_WIN=$(wslpath -w "$M8")
mkdir "$SCRATCH/tools" "$SCRATCH/src" "$SCRATCH/src/planeopt" "$SCRATCH/archive"
git.exe -C "$M8_WIN" diff --quiet "$PIN" -- docs/studies/fw-integration/m5/original/release
for file in tools/fw_m7_compare.py tools/fw_m3_benchmark_evidence.py \
            tools/fw_m3_publish_archive.py tools/fw_m4_public.py \
            tools/fw_m4_public_redact.py tools/fw_m4_public_store.py \
            src/planeopt/__init__.py src/planeopt/fw_successor_routine_store.py \
            src/planeopt/fw_successor_store.py
do
    git.exe -C "$M8_WIN" show "$PIN:$file" > "$SCRATCH/$file"
done
git.exe -C "$M8_WIN" show "$PIN:$DIRECT/b19-client.tar.gz" > "$SCRATCH/client.tar.gz"
git.exe -C "$M8_WIN" show "$PIN:$DIRECT/b19-comparison.json" > "$SCRATCH/published.json"
echo "cc1e41905c3603c5c20b7355802ed2e35a076f97d467f57df2f03d53d5b89837  $SCRATCH/client.tar.gz" | sha256sum -c -
tar -xzf "$SCRATCH/client.tar.gz" -C "$SCRATCH/archive"
RESULT=$(python3 -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["evidence"]["result"])' \
         "$SCRATCH/archive/direct01-b19/response.json")
echo "54c154c16288e9915b44bed2d53b7d6aa7ba4b5c7cec7f0156e7cfe507ac0c9d  $RESULT" | sha256sum -c -
env TMPDIR="$SCRATCH" PYTHONPATH="$SCRATCH:$SCRATCH/src" \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    nice -n 12 python3 -B "$SCRATCH/tools/fw_m7_compare.py" b19 \
    "$SCRATCH/archive/direct01-b19" "$SCRATCH/comparison.json" --m5-release "$M5"
cmp "$SCRATCH/published.json" "$SCRATCH/comparison.json"
sha256sum "$SCRATCH/comparison.json"
```

The client tar contains the preview and direct captures. Its original response references the absolute saved run on the public M7 staging tree. The saved index and VSM object are separate dependencies. The replay used that existing public run and checked the saved index against the published digest. The pinned reader checked the VSM object against its indexed digest. The captured preview and dispatch plan fingerprints agreed, and both captured request and response pairs matched their receipt hashes. A portable restore needs the saved result and addressable objects with verified reader bindings while preserving the original wire evidence.

## Portable saved-result alternative

Use the [pinned saved run](https://github.com/M0ooBot/Optimizer/tree/7f29f4d3c37d1e3da1f9d715fd4da1354e52b7f1/docs/studies/fw-integration/m7/workflow/b19) if the original operator path is unavailable. With the pinned comparison sources already staged, read only the result and the VSM curve object. From WSL on the Windows-linked M8 checkout:

```sh
cd "$M8"
PYTHONPATH="$M8" python3 -B - "$SCRATCH" <<'PY'
import json
from pathlib import Path
import runpy
import sys

audit = runpy.run_path("docs/studies/fw-integration/m8/direct/raw.py")
archive = audit["Archive"](git="git.exe")
target = Path(sys.argv[1]) / "restored"
(target / "objects").mkdir(parents=True)
raw = archive.read(f"{archive.root}/result.json")
assert audit["digest"](raw) == audit["RESULT_SHA256"]
(target / "result.json").write_bytes(raw)
key = json.loads(raw)["vsm"]["blob"]
(target / "objects" / key).write_bytes(archive.read(f"{archive.root}/objects/{key}"))
PY
env TMPDIR="$SCRATCH" PYTHONPATH="$SCRATCH:$SCRATCH/src" \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    nice -n 12 python3 -B "$SCRATCH/tools/fw_m7_compare.py" b19 \
    "$SCRATCH/restored/result.json" "$SCRATCH/comparison-portable.json" --m5-release "$M5"
sha256sum "$SCRATCH/comparison-portable.json"
```

The portable result is 3,337,345 bytes and hashes to `5cd84ae3b4bc03b0e8d3237a74fdc6eb394a96db10c893e58185f65621ff601a`. It matches the published comparison after setting the M7 side’s `timing.client` to null and its `timing.measurement_scope` to `saved service counters` in the two M7 pairs. The original client receipt remains the source for delivery timings.

## What the replay establishes

All three comparisons matched 147 logical mission roles and their operating inputs. M7 direct versus M5 direct reported 821 bounded values within tolerance, 1,095 values compared without a bound, and zero missing or out-of-tolerance values. Each comparison involving M5 reduced retained 36 missing values. The requirement assessments traversed in the published comparator were unchanged. Its summary comparison reads the general requirement map, while M7 publishes the governing W6 and W12 assessments under `cruise_stability`. The corresponding per-case metrics enter the comparison separately.

Independent readiness still requires binding the real preview, dispatch, summaries, array and plot sources to the input-derived roster; recomputing selected raw loads, signed commands, propulsion and governing assessments; and rejecting identity, support and governing-case faults using the real archive. The historical comparator uses the available records from each arm. Shared omissions, wrong shared winners and incompatible output definitions require an independent check. The original public wire response also retains M7's documented null success reasons, so strict schema and saved reader checks need the corrected service evidence. Complete B06 and exact-edit public evidence are separate from this B19 comparison. [M8 protocol](../PROTOCOL.md) · [M8 independent receipt checks](../contract.md)
