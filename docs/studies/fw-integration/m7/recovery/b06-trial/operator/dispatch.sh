#!/usr/bin/env bash
# Run one previously reviewed B06 mission after A grants its live admission.
set -euo pipefail
umask 077

if (($# != 12)); then
  printf '%s\n' 'Usage: dispatch.sh ARM PREFLIGHT_ROOT TRIAL_VENV GUARD COMMON OWNER HOLDER_PID HOLDER_TICKS HOLDER_START_UTC APPROVAL APPROVAL_SHA256 BOOT_PREFLIGHT_ROOT' >&2
  exit 2
fi
arm=$1
root=$2
trial=$3
guard=$4
common=$5
owner=$6
holder_pid=$7
holder_ticks=$8
holder_start=$9
approval=${10}
approval_sha=${11}
boot_proof_root=${12}
case "$arm" in
  b06-v1) revision=b06; configuration=stock-direct-v1 ;;
  b06-v2) revision=b06; configuration=stock-direct-v2 ;;
  b06m7-v2) revision=b06m7; configuration=stock-direct-v2 ;;
  *) printf 'Arm is outside the approved three-mission roster: %s\n' "$arm" >&2; exit 2 ;;
esac
preview_name="$revision-$configuration"
preview="$boot_proof_root/receipts/$preview_name"
example="$root/main-example"
runs="$example/designs/flying-wing-1/runs"
phase=$(/usr/bin/mktemp -d "$boot_proof_root/phases/$arm-screen.XXXXXXXX")
mkdir "$phase/scratch"
unit="fw-b06-$(tr -d - < /proc/sys/kernel/random/uuid).service"
printf '%s\n' "$unit" > "$phase/unit.txt"
printf 'PHASE_ROOT=%s\n' "$phase"
work="$boot_proof_root/work"
stock_avl=/home/m0obot/.local/bin/avl
flowroot=/home/m0obot/fw-m4-flow-recovery.1rtyk3iy/recovered
payload=("$trial/bin/planeopt-fw" run --designs-root "$example/designs" --catalog "$example/catalog"
  --design-folder flying-wing-1 --cpu-limit 8 --avl "$stock_avl" --flow5 "$flowroot/worker/fw2_flow5_worker"
  --flow5-lib "$flowroot/flow5-io-lib/libflow5-io-lib.so.1" --flow5-lib "$flowroot/flow5-lib/libflow5-lib.so.1"
  --flow5-lib "$flowroot/XFoil-lib/libXFoil.so.1" --revision "$revision" --configuration "$configuration"
  --mission "$example/mission/$revision.json" --preview-receipt "$preview" --output "$phase/client"
  --startup-timeout-s 60 --work-timeout-s 5100 --receipt-timeout-s 5400)
verify_inputs() {
  test -d "$runs" && test ! -L "$runs" && test -w "$runs"
  test -z "$(find "$example" -path "$runs" -prune -o \( -perm /222 -o \( ! -type f ! -type d \) \) -print -quit)"
  (cd "$example"; find . -path './designs/flying-wing-1/runs' -prune -o -type f -print0 | sort -z | xargs -0 sha256sum) |
    cmp "$root/main-inputs.sha256" -
}
verify_inputs
/usr/bin/python3 -I -B -S - "$root" "$trial" "$common" "$boot_proof_root" "$owner" "$holder_pid" "$holder_ticks" "$holder_start" \
  "$approval" "$approval_sha" "$preview_name" "$unit" "$phase" "${payload[@]}" <<'PY'
from hashlib import file_digest
import json, os, socket, subprocess, sys
from pathlib import Path
from select import poll, POLLIN
from time import time_ns

def read(path):
    return json.loads(path.read_bytes())

def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()

root, trial, common, boot_proof_root = map(Path, sys.argv[1:5])
owner, pid, ticks, started, approval, pinned, name, unit, phase, *argv = sys.argv[5:]
approval, phase = Path(approval), Path(phase)
assert sha(approval) == pinned, "Arm approval document hash differs"
approved = read(approval)
assert approved["trial"] == "FW1B-TRY-1218-K7"
check = approved["previews"][name]
preview = boot_proof_root / "receipts" / name
for kind in ("receipt", "response", "delivery", "request"):
    assert sha(preview / (kind + ".json")) == check[kind + "_sha256"], "Approved preview file hash differs"
assert sha(preview / "events.jsonl") == check["progress_sha256"], "Approved preview progress hash differs"
result = read(preview / "response.json")
assert result["plan_fingerprint"] == check["plan_fingerprint"]
assert check["resources"] == result["resources"] and check["bounds"] == result["work_bounds"]
assert result["resources"]["max_concurrent_reserved_mib"] == 8960
assert approved["source"]["revisions"][result["revision"]]["mission_declaration_sha256"] == sha(
    root / "main-example" / "mission" / (result["revision"] + ".json"))
assert sha(root / "main-inputs.sha256") == approved["input_manifest_sha256"]
assert sha(boot_proof_root / "loader.json") == approved["loader"]["receipt_sha256"]
loader = read(boot_proof_root / "loader.json")
assert loader["matches_reference"] is True
assert loader["model_sha256"] == approved["installation"]["installed_model_sha256"], "Loader observation belongs to another installed model"
boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
for label, terminal_sha in (("loader", approved["loader"]["terminal_sha256"]), (name, check["terminal_sha256"])):
    terminal = boot_proof_root / "phases" / label / "operation/terminal.json"
    assert sha(terminal) == terminal_sha and read(terminal)["boot_id"] == boot, "Preflight boot or terminal proof differs"
build = read(trial.parent / "build.json")
assert build["source_commit"] == approved["installation"]["package_source"]
assert build["wheel_sha256"] == approved["installation"]["package_sha256"]
assert build["model_sha256"] == approved["installation"]["installed_model_sha256"]
assert sha(trial.parent / "dist" / build["wheel"]) == build["wheel_sha256"]
probe = """import json,sys; from pathlib import Path; from planeopt import __file__,fingerprint
fingerprint.require_unchanged_package()
print(json.dumps([str(Path(sys.prefix).resolve()), str(Path(__file__).resolve()), fingerprint._package_digest().hex()]))
"""
prefix, origin, model = json.loads(subprocess.check_output(
    [str(trial / "bin/python"), "-I", "-B", "-c", probe], cwd=phase, timeout=15,
    env={"PATH": os.defpath, **{key:"1" for key in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS")}}))
assert Path(prefix) == trial and Path(origin).is_relative_to(trial) and model == build["model_sha256"], "Installed import differs from the admitted wheel"
marker = read(common / "fw-solver-native.lock" / "owner.json")
assert marker == {"host":socket.gethostname(),"owner":owner,"pid":int(pid),"start_utc":started}
fd = os.pidfd_open(int(pid))
p = poll()
p.register(fd, POLLIN)
stat = (Path("/proc") / pid / "stat").read_text().rsplit(") ", 1)[1].split()
assert stat[19] == ticks and not p.poll(0), "Holder generation differs at admission"
os.close(fd)
with (phase / "dispatch-private.json").open("x", encoding="utf8") as stream:
    json.dump(dict(arm=name, approved_preview=check, approval_sha256=pinned, unit=unit, argv=argv,
                   input_manifest_sha256=approved["input_manifest_sha256"], installed_model_sha256=model,
                   holder_start_ticks=int(ticks), expected_service_umask="0077",
                   admission_rechecked_utc_ns=time_ns(), claim_mib=8960, guard_window_s=5850),stream,indent=2)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
PY

umask_gate='import os, sys
from pathlib import Path

values = [line.split()[1] for line in Path("/proc/self/status").read_text().splitlines() if line.startswith("Umask:")]
if values != ["0077"]:
    raise SystemExit(f"Expected inherited service umask 0077, observed {values!r}")
print("Verified inherited service umask 0077", flush=True)
os.execv(sys.executable, [sys.executable, "-I", "-B", "-S", *sys.argv[1:]])'

# Preserve systemd-run's original exit separately from tee's exit.
set +e
/usr/bin/systemd-run --user --wait --pipe --collect --expand-environment=no \
  --unit="$unit" --service-type=exec --property=Delegate=no --property=Restart=no --property=KillMode=process \
  --property=UMask=0077 --property=CPUQuota=800% --property=MemoryMax=12884901888 --property=MemorySwapMax=0 \
  --setenv=TMPDIR="$phase/scratch" --setenv=OMP_NUM_THREADS=1 --setenv=OPENBLAS_NUM_THREADS=1 \
  --setenv=MKL_NUM_THREADS=1 --setenv=NUMBA_NUM_THREADS=1 --setenv=BLIS_NUM_THREADS=1 \
  --setenv=VECLIB_MAXIMUM_THREADS=1 --setenv=NUMEXPR_NUM_THREADS=1 \
  /usr/bin/taskset -c 0-7 /usr/bin/python3 -I -B -S -c "$umask_gate" "$guard" run \
    --unit "$unit" --common "$common" --owner "$owner" --holder-pid "$holder_pid" \
    --holder-start-ticks "$holder_ticks" --claim-mib 8960 --window-s 5850 \
    --work "$work" --backing /mnt/c --output "$phase/operation" -- "${payload[@]}" 2>&1 | tee "$phase/attached.log"
pipeline=("${PIPESTATUS[@]}")
set -e
printf '%s\n' "${pipeline[0]}" > "$phase/original-unit-wait.txt"
printf '%s\n' "${pipeline[1]}" > "$phase/tee-wait.txt"
/usr/bin/python3 -I -B -S - "$phase" "${pipeline[0]}" "${pipeline[1]}" <<'PY'
from hashlib import file_digest
import json, os, sys
from pathlib import Path
from time import time_ns

root = Path(sys.argv[1])
files = ("client/receipt.json", "client/delivery.json", "client/request.json", "client/response.json",
         "client/events.jsonl", "operation/terminal.json", "operation/observations.jsonl")
pins = {}
for name in files:
    path = root / name
    if path.is_file():
        with path.open("rb") as stream:
            pins[name] = file_digest(stream, "sha256").hexdigest()
    else:
        pins[name] = None
with (root / "original-client-pins.json").open("x", encoding="utf8") as stream:
    json.dump(dict(unit_wait=int(sys.argv[2]), tee_wait=int(sys.argv[3]), observed_utc_ns=time_ns(), hashes=pins),
              stream, sort_keys=True)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
PY
/usr/bin/sha256sum "$phase/original-client-pins.json"
/usr/bin/python3 -I -B -S "$guard" verify-closure --common "$common" --owner "$owner" \
    --output "$phase/operation" --unit-wait "${pipeline[0]}"
verify_inputs

/usr/bin/python3 -I -B -S - "$phase" <<'PY'
from hashlib import file_digest
import json, sys
from pathlib import Path

root = Path(sys.argv[1])

def sha(name):
    file = root / name
    if file.is_file():
        with file.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest()
    return None

def doc(name):
    return json.loads((root / name).read_bytes())

original = doc("original-client-pins.json")
assert all(sha(name) == digest for name,digest in original["hashes"].items()), "Original post-wait files changed"
summary = {"unit_wait":int((root/"original-unit-wait.txt").read_text()),
           "tee_wait":int((root/"tee-wait.txt").read_text()),
           "hashes":{name:sha(name) for name in ("dispatch-private.json","original-client-pins.json","operation/observations.jsonl",
           "operation/terminal.json","operation/closure.json","client/request.json","client/response.json",
           "client/receipt.json","client/delivery.json","client/events.jsonl")}}
if summary["hashes"]["client/receipt.json"]:
    receipt = doc("client/receipt.json")
    if summary["hashes"]["client/delivery.json"]:
        delivery = doc("client/delivery.json")
        assert delivery["receipt_sha256"] == summary["hashes"]["client/receipt.json"]
        summary["submission_through_committed_receipt_s"] = delivery["submission_through_committed_receipt_s"]
    assert receipt.get("events_sha256") == summary["hashes"]["client/events.jsonl"]
    assert receipt.get("response_sha256") == summary["hashes"]["client/response.json"]
    summary["client_status"] = receipt["status"]
    summary["commit_notice_received_s"] = receipt.get("commit_notice_received_s")
    summary["submission_through_ordinary_reply_s"] = receipt.get("submission_through_ordinary_reply_s")
    events = [row["event"] for row in map(json.loads, (root/"client/events.jsonl").read_bytes().splitlines())
              if row["request_id"] == 2]
    starts = [event["attempt_id"] for event in events if event["event"] == "native_started"]
    reaps = [event["attempt_id"] for event in events if event["event"] == "native_finished"]
    summary["native_starts"], summary["native_reaps"] = len(starts), len(reaps)
    summary["matched_unique_native_waits"] = len(set(starts)) == len(set(reaps)) == len(starts) == len(reaps) and set(starts) == set(reaps)
    if receipt["status"] == "committed":
        assert summary["matched_unique_native_waits"] and receipt["server_cleanup_ok"] is True
        commits = [event for event in events if event["event"] == "committed"]
        assert commits == [receipt["commit_notice"]], "Ordinary commit event differs from the receipt"
    summary["saved_result_sha256"] = receipt.get("saved_result_sha256")
    response = doc("client/response.json")
    if isinstance(response,dict):
        summary.update(run_id=response.get("run_id"), saved_status=response.get("status"))
with (root/"mission-summary.json").open("x",encoding="utf8") as stream:
    json.dump(summary,stream,sort_keys=True,indent=2)
    stream.write("\n")
print(json.dumps(summary,sort_keys=True))
PY
/usr/bin/sha256sum "$phase/mission-summary.json"
printf 'POSTCHECK_RECEIPT=%s\nPOSTCHECK_DESIGN=%s\n' "$phase/client" "$example/designs/flying-wing-1"
test "${pipeline[0]}" = 0 && test "${pipeline[1]}" = 0
