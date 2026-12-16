"""Publish, materialize, and replay a completed M4 comparison from archived evidence."""

import argparse
from contextlib import ExitStack
import gzip
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

from tools.fw_m3_benchmark_evidence import encoded
from tools.fw_m3_publish_archive import Blobs, digest, file_digest, read_json, read_result
from tools.fw_m4_public_redact import Redaction, clean_source, public_evidence, rebind, tar_members
from tools.fw_m4_public_store import REFERENCE, Store, checked_key, child, safe_name

SCHEMA = "fw-m4-offline-publication-v1"
ROOT = Path(__file__).resolve().parents[1]
SOURCE = ("source.tar.gz", "m4-source.tar.gz")
FILES = frozenset((*SOURCE, "tracked.patch.gz", "provenance.json", "client.json",
                   "client-events.jsonl", "result.json.gz", "work-reservations.json", "request.lock"))
M5_SCHEMA = "fw-m5-comparison-v1"
LABEL = re.compile("[a-z0-9][a-z0-9+-]*")


def safe_label(label):
    if not LABEL.fullmatch(label):
        raise ValueError("Unexpected campaign or sample label")
    return label


def archive_files(raw, result):
    names = {path.relative_to(raw).as_posix() for path in raw.rglob("*") if path.is_file() or path.is_symlink()}
    flow = {f"flow5/{phase}/{name}": key
            for phase, item in result["flow5"]["comparisons"].items()
            for name, key in item["artifacts"].items()}
    zips = set(result["blob_index"].values())
    traces = {"worker-trace.json", "request-allowances.json"} if "scheduler" in result else set()
    files = FILES | traces
    if names != files | zips | flow.keys():
        raise ValueError("Committed sample file inventory differs")
    return flow, zips, files


def source_members(read, provenance):
    members = {}
    for name in SOURCE:
        package = tar_members(read(name))
        if {key.casefold() for key in members} & {key.casefold() for key in package}:
            raise ValueError("Overlapping frozen source files")
        members.update(package)
    if {name: digest(data) for name, data in members.items()} != provenance["source_sha256"]:
        raise ValueError("Frozen source member digests differ from provenance")
    if digest(gzip.decompress(read("tracked.patch.gz"))) != provenance["tracked_patch_sha256"]:
        raise ValueError("Frozen patch digest differs from provenance")
    return members


def frozen_python(members, python, command, *, stdin=None):
    with TemporaryDirectory(prefix="m4-source-") as scratch:
        source = Path(scratch)
        for name, data in members.items():
            target = child(source, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(source / "src"), str(source))))
        process = subprocess.run([python, *command], cwd=source, env=env, input=stdin,
                                 capture_output=True, text=True)
        if process.returncode:
            error = Redaction().text(process.stderr.strip())
            raise ValueError(f"Frozen M4 replay failed ({process.returncode})\n{error}")
        return json.loads(process.stdout.strip().splitlines()[-1])


def full_replay(request, python):
    request = request.resolve()
    members = source_members(lambda name: child(request, name).read_bytes(),
                             read_json(request / "provenance.json"))
    module = "tools.fw_m5_benchmark" if "tools/fw_m5_benchmark.py" in members else "tools.fw_m4_benchmark"
    return frozen_python(members, python, ["-m", module, "replay", str(request)])


def check_receipts(result, client, events, reservations):
    from tools.fw_m4_benchmark import observation_targets

    if not events or events[-1]["event"] != "result" or events[-1]["sha256"] != client["result_sha256"]:
        raise ValueError("Client event log does not bind the committed result")
    last = events[-1]
    first = {}
    delays = []
    for event in events:
        event_type = event["event"]
        value = event["received_s"]
        if event_type == "case":
            first.setdefault(event["phase"], value)
            if event["phase"] == "launch" and all(event["values"].get(key) is not None
                                                 for key in ("lift_n", "elevator_deg")):
                first.setdefault("launch_loading_control", value)
            if event["values"].get("lift_n") is not None:
                first.setdefault("aerodynamic", value)
                if event["status"] == "supported":
                    first.setdefault("supported_aerodynamic", value)
            delays.append(value - (event["at"]-client["submitted_monotonic"]))
        first.setdefault(event_type, value)
    if "vsm" in first and "launch_loading_control" in first:
        first["preliminary_low_speed"] = max(first["vsm"], first["launch_loading_control"])
    if (first != client["first_s"]
            or client["targets"] != observation_targets(first, last["received_s"], result["full_routine_measured"])
            or client["receipt_s"] != last["received_s"]
            or client["committed_s"] != last["at"]-client["submitted_monotonic"]
            or client["committed_reply_delivery_s"] != client["receipt_s"]-client["committed_s"]
            or client["publication_s"] != last["publication_s"]
            or client["max_case_delivery_s"] != (max(delays) if delays else None)
            or client["resources"]["server_tree_cpu_s"] != last["server_tree_cpu_s"]
            or client["resources"]["worker_occupied_s"] != last["worker_occupied_s"]
            or reservations != result["reservations"]):
        raise ValueError("Campaign telemetry does not agree with its original event and reservation records")



def capture_flow(raw, result, files, store, redaction):
    public = {}
    for name, expected in files.items():
        data = child(raw, name).read_bytes()
        if digest(data) != expected:
            raise ValueError("Flow5 original artifact digest differs")
        clean = redaction.json(data)[0] if name.endswith(".json") else redaction.raw(data)
        public[name] = store.put(clean)
    result["flow5"] = rebind(result["flow5"], redaction.observations)
    result["flow5"]["mission_identity"] = result["mission_result"]["identity"]
    for phase, item in result["flow5"]["comparisons"].items():
        item["artifacts"] = {name: public[f"flow5/{phase}/{name}"] for name in item["artifacts"]}
    return public

def capture(raw, store, python):
    original_result = read_result(raw)
    flow, zips, files = archive_files(raw, original_result)
    original = {name: file_digest(child(raw, name)) for name in files | zips | flow.keys()}
    before = full_replay(raw, python)
    provenance = read_json(raw / "provenance.json")
    client = read_json(raw / "client.json")
    events = [json.loads(line) for line in (raw / "client-events.jsonl").read_bytes().splitlines()]
    if client["result_sha256"] != original["result.json.gz"]:
        raise ValueError("Original sample result and receipt disagree")
    check_receipts(original_result, client, events, read_json(raw / "work-reservations.json"))
    redaction = Redaction(provenance)
    for document in (original_result, client, events):
        redaction.observe(document)
    trace = None
    if "worker-trace.json" in files:
        trace = read_json(raw / "worker-trace.json")
        if original["worker-trace.json"] != original_result["worker_trace_sha256"]:
            raise ValueError("Original worker trace digest differs")
        redaction.observe(trace)
    for name, expected in flow.items():
        if name.endswith(".json"):
            data = child(raw, name).read_bytes()
            if digest(data) != expected:
                raise ValueError("Flow5 original artifact digest differs")
            redaction.observe(json.loads(data))
    public = {}

    def save(name, data):
        public[name] = store.put(data)

    with Blobs(raw, original_result["blob_index"]) as archive:
        result = public_evidence(original_result, archive, store, redaction)

    source_changes = {}
    clean_provenance = redaction.value(provenance)
    for name in SOURCE:
        clean, initial, portable = clean_source(child(raw, name).read_bytes(), redaction)
        save(name, clean)
        clean_provenance["source_sha256"].update(portable)
        source_changes.update({key: [initial[key], value] for key, value in portable.items()
                               if initial[key] != value})
    patch = (raw / "tracked.patch.gz").read_bytes()
    old_patch = gzip.decompress(patch)
    new_patch = redaction.raw(old_patch)
    clean_provenance["tracked_patch_sha256"] = digest(new_patch)
    save("tracked.patch.gz", gzip.compress(new_patch, mtime=0) if new_patch != old_patch else patch)
    save("provenance.json", encoded(clean_provenance))

    public.update(capture_flow(raw, result, flow, store, redaction))
    if trace is not None:
        public_trace = rebind(redaction.value(trace), redaction.blobs)
        save("worker-trace.json", encoded(public_trace))
        result["avl_attempts"] = public_trace["avl_attempts"]
        result["worker_trace_sha256"] = public["worker-trace.json"]
        allowances = (raw / "request-allowances.json").read_bytes()
        if digest(allowances) != result["request_allowances_sha256"]:
            raise ValueError("M5 request allowance digest differs")
        save("request-allowances.json", allowances)
        events = rebind(events, redaction.blobs)
    save("result.json.gz", gzip.compress(encoded(result), mtime=0))
    client["result_sha256"] = events[-1]["sha256"] = public["result.json.gz"]
    save("client.json", encoded(redaction.value(client)))
    save("client-events.jsonl", b"".join(encoded(redaction.value(event)) + b"\n" for event in events))
    save("work-reservations.json", encoded(result["reservations"]))
    lock = (raw / "request.lock").read_bytes()
    if lock:
        raise ValueError("Unexpected request lock payload")
    save("request.lock", lock)
    return dict(original=original, files=public, replay=before,
                original_blobs=original_result["blob_index"],
                changed_blobs={key: new for key, new in redaction.blobs.items() if key != new},
                observations=redaction.observations, source_changes=source_changes,
                mission_identities=[original_result["mission_result"]["identity"],
                                    result["mission_result"]["identity"]]), redaction



def verify_redactions(store, sample, redaction):
    for name, key in sample["files"].items():
        data = store.fetch(key)
        if name in SOURCE:
            for member, contents in tar_members(data).items():
                redaction.require_no_paths(member)
                redaction.require_no_paths(contents)
        elif name.endswith(".gz"):
            redaction.require_no_paths(gzip.decompress(data))
        else:
            redaction.require_no_paths(data)
    for key in set(redaction.blobs.values()):
        redaction.require_no_paths(store.fetch(key))

def checked_index(result, sample):
    index = result["blob_index"]
    mapped = {sample["changed_blobs"].get(key, key) for key in sample["original_blobs"]}
    if (set(index) != mapped or set(sample["changed_blobs"]) - set(sample["original_blobs"])
            or any(name not in sample["original"] for name in sample["original_blobs"].values())):
        raise ValueError("Original and public evidence inventories disagree")
    return index


def materialize(store, sample, target):
    target.mkdir(parents=True)
    for name, key in sample["files"].items():
        path = child(target, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(store.fetch(key))
    result = read_result(target)
    index = checked_index(result, sample)
    archives = {}
    for key, name in index.items():
        if not re.fullmatch(r"evidence-\d+\.zip", name):
            raise ValueError("Unexpected materialized ZIP filename")
        archives.setdefault(name, []).append(checked_key(key))
    for name, keys in archives.items():
        with ZipFile(child(target, name), "x", compression=ZIP_STORED) as archive:
            for key in keys:
                archive.writestr(key, gzip.compress(store.fetch(key), compresslevel=1, mtime=0))
    client = read_json(target / "client.json")
    events = [json.loads(line) for line in (target / "client-events.jsonl").read_bytes().splitlines()]
    check_receipts(result, client, events, read_json(target / "work-reservations.json"))
    if result["mission_result"]["identity"] != sample["mission_identities"][1]:
        raise ValueError("Public receipt or sample binding disagrees")
    archive_files(target, result)


def replay_sample(store, sample, python):
    with TemporaryDirectory(prefix="m4-replay-") as scratch:
        output = Path(scratch) / "request"
        materialize(store, sample, output)
        result = full_replay(output, python)
    if result != sample["replay"]:
        raise ValueError("Original and public full M4 replay results differ")
    return result


def receipt_snapshot(raw, samples, fetch):
    receipts = {}
    for label, receipt in json.loads(raw).items():
        if label not in samples:
            continue
        sample = samples[label]
        if (receipt["result_sha256"] != sample["original"]["result.json.gz"]
                or digest(encoded(receipt)) != sample["original"]["client.json"]):
            raise ValueError("Campaign sample index and original receipt disagree")
        receipts[label] = json.loads(fetch(sample["files"]["client.json"]))
    return receipts


def read_manifest(root):
    manifest = read_json(child(root, "release.json"))
    if manifest["schema"] != SCHEMA:
        raise ValueError("Unsupported M4 release schema")
    return manifest


def audit_pairs(comparison):
    if comparison["schema"] == M5_SCHEMA:
        from tools.fw_m5_benchmark import comparison_pairs

        for round_name, _ in comparison["schedule"]:
            for kind, (baseline, candidate) in comparison_pairs(comparison).items():
                yield f"audit-{round_name}-{kind}.json", f"{round_name}-{candidate}", f"{round_name}-{baseline}"
        return
    for round_name, order in comparison["schedule"]:
        baseline = f"{round_name}-disabled"
        for arm in order:
            if arm != "disabled":
                candidate = f"{round_name}-{arm}"
                yield f"audit-{candidate}.json", candidate, baseline


def check_audit_pairs(campaign, comparison):
    for filename, candidate, baseline in audit_pairs(comparison):
        if filename in campaign["metadata"] and (
                candidate not in campaign["samples"] or baseline not in campaign["samples"]):
            raise ValueError("Published correctness audit lacks both public samples")


def campaign_snapshot(source, campaign, store, checkout):
    comparison_bytes = (source / "comparison.json").read_bytes()
    if digest(comparison_bytes) != campaign["original"]:
        raise ValueError("Original campaign manifest changed during publication")
    original = json.loads(comparison_bytes)
    redaction = Redaction()
    redaction.observe(original)
    clean = redaction.value(original)
    binding = clean["source"] if original["schema"] == M5_SCHEMA else clean["binding"]
    if binding.get("host"):
        binding["host"] = "<timing-host>"
    if binding.get("environment", {}).get("WSL_DISTRO_NAME"):
        binding["environment"]["WSL_DISTRO_NAME"] = "<wsl-distribution>"
    objects = campaign["metadata"]

    def save(name, transformed, original_bytes):
        value = dict(original=digest(original_bytes), public=store.put(encoded(transformed)))
        prior = objects.get(name)
        if prior is not None and prior != value:
            campaign["history"].append({"name": name, **prior})
        objects[name] = value

    save("comparison.json", clean, comparison_bytes)
    if (source / "samples.json").exists():
        data = (source / "samples.json").read_bytes()
        save("samples.json", receipt_snapshot(data, campaign["samples"], store.fetch), data)
    for filename, candidate, baseline in audit_pairs(original):
        if candidate not in campaign["samples"] or baseline not in campaign["samples"]:
            continue
        path = child(source, filename)
        if path.is_file():
            data = path.read_bytes()
            document = json.loads(data)
            audit_redaction = Redaction()
            audit_redaction.observe(document)
            save(filename, audit_redaction.value(document), data)
    if len(campaign["samples"]) == len(campaign["schedule"]) and (source / "comparison-timing.json").exists():
        data = (source / "comparison-timing.json").read_bytes()
        save("comparison-timing.json", json.loads(data), data)

    bindings = original.get("source", original.get("binding"))["source_protocol_sha256"]
    if "pyproject.toml" not in campaign["source"]:
        path = child(checkout, "pyproject.toml")
        raw = path.read_bytes()
        if digest(raw) != bindings["pyproject.toml"]:
            raise ValueError("Use the original comparison checkout to capture pyproject.toml")
        campaign["source"]["pyproject.toml"] = dict(original=digest(raw), public=store.put(redaction.raw(raw)))


def publish(source, root, name, reference, python, checkout):
    source, root = source.resolve(), root.resolve()
    if root.is_relative_to(source) or source.is_relative_to(root):
        raise ValueError("Raw comparison and release directories must be separate")
    root.mkdir(parents=True, exist_ok=True)
    lock = root.with_name(root.name + ".publishing")
    with lock.open("xb"):
        pass
    try:
        return publish_locked(source, root, name, reference, python, checkout)
    finally:
        lock.unlink()


def publish_locked(source, root, name, reference, python, checkout):
    child(root, "chunks").mkdir(exist_ok=True)
    manifest = (read_manifest(root) if (root / "release.json").exists()
                else dict(schema=SCHEMA, reference=file_digest(reference / "release.json") if reference else None,
                          campaigns={}, chunks={}, objects={}))
    # Only the active writer can remove chunk files left ahead of the
    # manifest by an interrupted invocation.
    committed = {f"{number}.zip" for number in manifest["chunks"]}
    for path in child(root, "chunks").iterdir():
        if re.fullmatch(r"\d{5,}\.(?:zip|work)", path.name) and path.name not in committed:
            child(root, f"chunks/{path.name}").unlink()
    raw_manifest = read_json(source / "comparison.json")
    if raw_manifest["schema"] not in ("fw-m4-native-comparison-v2", M5_SCHEMA):
        raise ValueError("Unsupported campaign source schema")
    labels = [safe_label(f"{round_name}-{arm}") for round_name, order in raw_manifest["schedule"] for arm in order]
    if not labels or len(labels) != len(set(labels)):
        raise ValueError("Campaign schedule is empty or contains duplicate labels")
    original = file_digest(source / "comparison.json")
    campaign = manifest["campaigns"].setdefault(safe_label(name), dict(
        original=original, schedule=labels, samples={}, conditioning={}, metadata={}, history=[], source={}))
    if campaign["original"] != original or campaign["schedule"] != labels:
        raise ValueError("Original campaign manifest or sample schedule changed")
    check_audit_pairs(campaign, raw_manifest)
    with ExitStack() as stack:
        scratch = stack.enter_context(TemporaryDirectory(prefix=f".{root.name}-staging-", dir=root.parent))
        store = Store(root, reference, manifest, stack, staging=Path(scratch))
        requests = [(campaign["samples"], label) for label in labels]
        requests.extend((campaign["conditioning"], safe_label(path.name))
                        for path in sorted(source.glob("recovery-*")) if path.is_dir())
        for samples, label in requests:
            raw = child(source, label)
            if label in samples:
                if file_digest(child(raw, "client.json")) != samples[label]["original"]["client.json"]:
                    raise ValueError("An archived original receipt changed")
                continue
            if not (raw / "client.json").is_file():
                continue
            sample, redaction = capture(raw, store, python)
            store.flush()
            verify_redactions(store, sample, redaction)
            replay_sample(store, sample, python)
            samples[label] = sample
            # Commit per request so interrupted publication can resume.
            campaign_snapshot(source, campaign, store, checkout)
            store.flush()
            check_binding(store, campaign, label, sample)
            store.commit()
        campaign_snapshot(source, campaign, store, checkout)
        store.flush()
        store.commit()
    return dict(campaign=name, published=len(campaign["samples"]), scheduled=len(labels),
                conditioning=len(campaign["conditioning"]), chunks=len(manifest["chunks"]))


def check_binding(store, campaign, label, sample):
    result = json.loads(gzip.decompress(store.fetch(sample["files"]["result.json.gz"])))
    checked_index(result, sample)
    client = json.loads(store.fetch(sample["files"]["client.json"]))
    provenance = json.loads(store.fetch(sample["files"]["provenance.json"]))
    receipt_key = sample["files"]["result.json.gz"]
    if client["label"] != label or client["result_sha256"] != receipt_key:
        raise ValueError("Sample label or client digest differs")
    comparison = json.loads(store.fetch(campaign["metadata"]["comparison.json"]["public"]))
    recovery = re.fullmatch(r"recovery-(.+)-\d+", label)
    scheduled = recovery[1] if recovery else label
    arm = next((arm for round_name, order in comparison["schedule"] for arm in order
                if scheduled == f"{round_name}-{arm}"), None)
    if arm is None:
        raise ValueError("Sample or conditioning request lacks a scheduled comparison arm")
    declared = comparison["arms"][arm]
    m5 = comparison["schema"] == M5_SCHEMA
    binding = comparison["source"] if m5 else comparison["binding"]
    affinity = comparison["cpus"] if m5 else sorted(map(int, comparison["cpus"].split(",")))
    if (result["switches"] != declared["switches"]
            or result["flow5"]["enabled"] != declared.get("flow5", True)):
        raise ValueError("Sample does not match the declared comparison arm")
    if m5:
        from tools.fw_m5_benchmark import scheduler_settings

        scheduler = scheduler_settings(declared, cpu_slots=len(affinity),
                                       memory_mib=comparison["memory_mib"], retained=comparison["retained"])
        trace_key = sample["files"]["worker-trace.json"]
        trace = json.loads(store.fetch(trace_key))
        if (result["scheduler"] != scheduler or provenance["scheduler"] != scheduler
                or trace["settings"] != scheduler or result["worker_trace_sha256"] != trace_key
                or result["request_allowances_sha256"] != sample["files"]["request-allowances.json"]):
            raise ValueError("M5 scheduler or worker trace binding differs")
    if (provenance["avl_sha256"] != declared.get("avl_sha256", comparison["avl_sha256"])
            or provenance["mission_sha256"] != comparison["mission_sha256"]
            or provenance["flow5_sha256"] != comparison["flow5_sha256"]
            or provenance["source_revision"] != binding["source_revision"]
            or provenance["inputs_sha256"] != binding["fixture_sha256"]
            or provenance["threads"] != binding["threads"]
            or provenance["workers"] != comparison["workers"]
            or provenance["affinity"] != affinity):
        raise ValueError("Sample provenance does not match frozen campaign")
    events = [json.loads(line) for line in store.fetch(sample["files"]["client-events.jsonl"]).splitlines()]
    check_receipts(result, client, events, json.loads(store.fetch(sample["files"]["work-reservations.json"])))
    expected_inputs = binding["flow5_runtime_sha256"]
    if (sorted(provenance["flow5_runtime_sha256"].values()) != sorted(expected_inputs.values())
            or sorted(provenance["dependencies"]) != sorted(row[:2] for row in binding["dependency_records"])
            or provenance["python"] != binding["python"]
            or provenance["kernel"] != binding["kernel"]):
        raise ValueError("Sample dependency bindings differ from frozen campaign")
    if (result["flow5"]["mission_identity"] != result["mission_result"]["identity"]
            or result["mission_result"]["identity"] != sample["mission_identities"][1]):
        raise ValueError("Public sample identity differs")
    for phase, observation in result["flow5"]["comparisons"].items():
        flow_binding = observation.get("binding")
        if flow_binding and flow_binding["state_sha256"] != result["mission_result"]["records"][
                observation["case_id"]]["observation_hashes"]["full"]:
            raise ValueError("Flow5 public evidence is misbound to its AVL source")
        for name, key in observation["artifacts"].items():
            if sample["files"].get(f"flow5/{phase}/{name}") != key:
                raise ValueError("Flow5 artifact digest differs from public evidence")
    members = source_members(lambda name: store.fetch(sample["files"][name]), provenance)
    for name, expected in binding["source_protocol_sha256"].items():
        if name in campaign["source"]:
            if campaign["source"][name]["original"] != expected:
                raise ValueError("Campaign source file digest differs")
        elif name in members:
            current = digest(members[name])
            old, new = sample["source_changes"].get(name, [current, current])
            if old != expected or new != current:
                raise ValueError("Sample source differs from frozen campaign")
        else:
            raise ValueError("Frozen campaign source member is missing")
    return client


def qualified_client(store, sample, client):
    from tools.fw_m5_benchmark import qualified_receipt

    result = json.loads(gzip.decompress(store.fetch(sample["files"]["result.json.gz"])))
    events = [json.loads(line) for line in store.fetch(sample["files"]["client-events.jsonl"]).splitlines()]
    return qualified_receipt(result, client, events)


def verify_audit(store, document, hands, clients, python, *, scheduling=None, experiment=None):
    direct, candidate = hands
    if scheduling is not None:
        clients = [qualified_client(store, sample, client) for sample, client in zip(hands, clients, strict=True)]
    if ([document["direct_identity"], document["candidate_identity"]] != [
            direct["mission_identities"][0], candidate["mission_identities"][0]]
            or document["timing_targets"] != [client["targets"] for client in clients]):
        raise ValueError("Archived audit differs from original campaign sample bindings")
    if python is None:
        return
    results = [json.loads(gzip.decompress(store.fetch(sample["files"]["result.json.gz"])))
               for sample in hands]
    natives = [json.loads(store.fetch(result["vsm"]["blob"])) for result in results]
    provenance = json.loads(store.fetch(direct["files"]["provenance.json"]))
    members = source_members(lambda name: store.fetch(direct["files"][name]), provenance)
    native_blobs = []
    if experiment == "m5-follow-up" and "exact_native_pair" in document["review"]:
        for result in results:
            keys = {item["case"] for item in result["evidence"].values() if item["case"]}
            keys.update(attempt["native"]["stdout.txt"] for item in result["evidence"].values()
                        for attempt in item["attempts"].values() if "stdout.txt" in attempt["native"])
            native_blobs.append({key: store.fetch(key).decode("utf-8", errors="surrogateescape") for key in sorted(keys)})
    program = (
        "import json, sys\n"
        "from tools.fw_m4_benchmark_comparison import audit\n"
        "results, natives, scheduling, experiment, native_blobs = json.load(sys.stdin)\n"
        "if experiment == 'm5-follow-up':\n"
        "    from tools.fw_m5_benchmark import audit_results, exact_native_pair\n"
        "    paired = audit_results(results, natives, experiment=experiment)\n"
        "    if native_blobs:\n"
        "        exact_native_pair(paired, results, natives,\n"
        "                          lambda index, digest: native_blobs[index][digest].encode('utf-8', 'surrogateescape'))\n"
        "else:\n"
        "    paired = audit(*results, native_vsm=natives)\n"
        "if experiment in ('cg-follow-up', 'cg-follow-up-v2'):\n"
        "    from tools.fw_m5_gates import review_followup\n"
        "    options = {'strict_flow': True} if experiment == 'cg-follow-up-v2' else {}\n"
        "    paired['review'] = review_followup(paired, results, natives, **options)\n"
        "elif scheduling is not None and experiment != 'm5-follow-up':\n"
        "    from tools.fw_m5_gates import review\n"
        "    paired['review'] = review(paired, results, natives, scheduling=scheduling)\n"
        "print(json.dumps(paired, allow_nan=False))\n"
    )
    replay = frozen_python(members, python, ["-c", program], stdin=encoded([results, natives, scheduling, experiment, native_blobs]).decode())
    replay["timing_targets"] = [client["targets"] for client in clients]


    # An estimate can refer to a seed visited later during publication. In
    # that case its public record retains the original seed digest. Resolve
    # both spellings against the original candidate case, before changing
    # the archived case links.
    for case_id, item in document["cases"].items():
        estimate = item.get("estimate")
        if not estimate or "source_observation_sha256" not in estimate:
            continue
        seed = document["cases"].get(estimate["source_case"])
        original_seed = seed["candidate"]["observation_sha256"] if seed else None
        if seed is None or estimate["source_observation_sha256"] != original_seed:
            raise ValueError("Archived estimate source differs from its candidate observation")
        public_seed = candidate["observations"].get(original_seed, original_seed)
        estimate["source_observation_sha256"] = public_seed
        replay_estimate = replay["cases"].get(case_id, {}).get("estimate")
        if replay_estimate and replay_estimate.get("source_observation_sha256") == original_seed:
            replay_estimate["source_observation_sha256"] = public_seed

    # Compare the original audit after substituting mapped public joins.
    for index, side in enumerate(("direct", "candidate")):
        sample = hands[index]
        document[f"{side}_identity"] = sample["mission_identities"][1]
        for item in document["cases"].values():
            links = item[side]
            old = links["observation_sha256"]
            links["observation_sha256"] = sample["observations"].get(old, old)
            old = links["dense_blob"]
            links["dense_blob"] = sample["changed_blobs"].get(old, old)

    for field in ("direct_path", "candidate_path"):
        document.pop(field, None)
    if encoded(document) != encoded(replay):
        raise ValueError("Archived correctness audit differs from the frozen comparison replay")

def verify_release(store, complete, all_replays, python):
    from tools.fw_m4_benchmark import statistics

    store.verify()
    if not store.manifest["campaigns"]:
        raise ValueError("Release lacks a declared campaign")
    referenced = set()
    summary = {}
    for name, campaign in store.manifest["campaigns"].items():
        safe_label(name)
        snapshots = campaign["metadata"]
        compare = json.loads(store.fetch(snapshots["comparison.json"]["public"]))
        if snapshots["comparison.json"]["original"] != campaign["original"]:
            raise ValueError("Original comparison digest differs")
        labels = [f"{round_name}-{arm}" for round_name, order in compare["schedule"] for arm in order]
        if labels != campaign["schedule"] or len(labels) != len(set(labels)):
            raise ValueError("Published comparison schedule differs")
        samples = campaign["samples"]
        if set(samples) - set(labels):
            raise ValueError("Unexpected campaign samples")
        for filename in snapshots.keys() | campaign["source"].keys():
            safe_name(filename)
        for entry in [*snapshots.values(), *campaign["history"], *campaign["source"].values()]:
            checked_key(entry["original"])
            referenced.add(checked_key(entry["public"]))
        clients = {}
        all_samples = samples | campaign["conditioning"]
        if len(all_samples) != len(samples) + len(campaign["conditioning"]):
            raise ValueError("Timed and conditioning sample labels overlap")
        for label, sample in all_samples.items():
            safe_label(label)
            clients[label] = check_binding(store, campaign, label, sample)
            referenced.update(sample["files"].values())
            referenced.update(sample["changed_blobs"].get(key, key) for key in sample["original_blobs"])
            for filename, key in sample["original"].items():
                safe_name(filename)
                checked_key(key)
            for filename in sample["files"]:
                safe_name(filename)
            for old, new in sample["observations"].items():
                checked_key(old)
                checked_key(new)
            if all_replays:
                replay_sample(store, sample, python)
        indexed = {}
        if "samples.json" in snapshots:
            indexed = json.loads(store.fetch(snapshots["samples.json"]["public"]))
            if set(indexed) - set(samples) or any(receipt != clients[label]
                                                 for label, receipt in indexed.items()):
                raise ValueError("Campaign receipt index differs from published sample receipts")
        pairs = {filename: (candidate, baseline) for filename, candidate, baseline in audit_pairs(compare)}
        audits = pairs.keys()
        if set(snapshots) - (audits | {"comparison.json", "samples.json", "comparison-timing.json"}):
            raise ValueError("Unexpected campaign comparison file")
        check_audit_pairs(campaign, compare)
        if complete and (set(samples) != set(labels) or set(indexed) != set(labels)
                         or audits - snapshots.keys() or "comparison-timing.json" not in snapshots):
            raise ValueError("Campaign lacks scheduled samples or final derived comparisons")
        if "comparison-timing.json" in snapshots and compare["schema"] == M5_SCHEMA:
            from tools.fw_m5_benchmark import timing as m5_timing

            timing = m5_timing({label: qualified_client(store, sample, clients[label])
                                for label, sample in samples.items()}, compare)
            if json.loads(store.fetch(snapshots["comparison-timing.json"]["public"])) != timing:
                raise ValueError("Published M5 timing differs from archived receipts")
        elif "comparison-timing.json" in snapshots:
            timing = {arm: dict(cold_s=clients[f"cold-{arm}"]["receipt_s"],
                                warm=statistics([clients[f"warm-{n}-{arm}"]["receipt_s"] for n in range(1, 4)]))
                      for arm in compare["arms"]}
            baseline = timing["disabled"]["warm"]["median_s"]
            for arm in timing.values():
                arm["change_from_disabled_pct"] = 100*(arm["warm"]["median_s"]/baseline-1)
                arm["misses_300_s"] = arm["warm"]["median_s"] > 300
            if json.loads(store.fetch(snapshots["comparison-timing.json"]["public"])) != timing:
                raise ValueError("Published campaign timing differs from archived receipts")
        for filename in sorted(audits & snapshots.keys()):
            document = json.loads(store.fetch(snapshots[filename]["public"]))
            label, baseline = pairs[filename]
            verify_audit(store, document, (samples[baseline], samples[label]),
                         (clients[baseline], clients[label]), python if all_replays else None,
                         scheduling=(not filename.endswith("-reductions.json") if compare["schema"] == M5_SCHEMA else None),
                         experiment=compare.get("experiment"))
        summary[name] = dict(published=len(samples), scheduled=len(labels), conditioning=len(all_samples)-len(samples))
    if referenced != store.objects.keys():
        raise ValueError("Unaccounted publication object")
    return summary


def verify_original(store, name, source):
    campaign = store.manifest["campaigns"][name]
    for filename, entry in campaign["metadata"].items():
        if file_digest(child(source, filename)) != entry["original"]:
            raise ValueError("Original campaign metadata digest differs")
    for label, sample in (campaign["samples"] | campaign["conditioning"]).items():
        raw = child(source, label)
        expect = sample["original"]
        raw_result = read_result(raw)
        flow, zips, files = archive_files(raw, raw_result)
        if (set(expect) != files | zips | flow.keys()
                or raw_result["blob_index"] != sample["original_blobs"]
                or raw_result["mission_result"]["identity"] != sample["mission_identities"][0]):
            raise ValueError("Original sample inventory or identity differs")
        if any(file_digest(child(raw, filename)) != key for filename, key in expect.items()):
            raise ValueError("Original sample file digest differs")
        with Blobs(raw, raw_result["blob_index"]) as archive:
            for key in archive.index:
                archive.fetch(key)
                store.fetch(sample["changed_blobs"].get(key, key))
    return dict(campaign=name, originals_verified=len(campaign["samples"])+len(campaign["conditioning"]))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=ROOT / REFERENCE)
    parser.add_argument("--no-reference", action="store_true")
    parser.add_argument("--python", default=sys.executable)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("publish")
    create.add_argument("source", type=Path)
    create.add_argument("release", type=Path)
    create.add_argument("campaign")
    create.add_argument("--checkout", type=Path, default=ROOT)
    show = commands.add_parser("show")
    show.add_argument("release", type=Path)
    show.add_argument("campaign")
    show.add_argument("file")
    original = commands.add_parser("verify-original")
    original.add_argument("release", type=Path)
    original.add_argument("campaign")
    original.add_argument("source", type=Path)
    for command in ("materialize", "replay", "verify"):
        sub = commands.add_parser(command)
        sub.add_argument("release", type=Path)
        if command == "verify":
            sub.add_argument("--complete", action="store_true")
            sub.add_argument("--all-replays", action="store_true")
        else:
            sub.add_argument("campaign")
            sub.add_argument("sample")
        if command == "materialize":
            sub.add_argument("output", type=Path)
    args = parser.parse_args()
    reference = None if args.no_reference else args.reference
    if args.command == "publish":
        result = publish(args.source, args.release, args.campaign, reference, args.python, args.checkout)
    else:
        manifest = read_manifest(args.release)
        with ExitStack() as stack:
            store = Store(args.release, reference, manifest, stack)
            if args.command == "verify":
                result = verify_release(store, args.complete, args.all_replays, args.python)
            elif args.command == "show":
                campaign = manifest["campaigns"][args.campaign]
                entry = (campaign["metadata"] | campaign["source"])[args.file]
                sys.stdout.buffer.write(store.fetch(entry["public"]))
                return
            elif args.command == "verify-original":
                result = verify_original(store, args.campaign, args.source)
            else:
                campaign = manifest["campaigns"][args.campaign]
                sample = (campaign["samples"] | campaign["conditioning"])[args.sample]
                if args.command == "materialize":
                    if args.output.resolve().is_relative_to(args.release.resolve()):
                        raise ValueError("Materialized output must be outside the release")
                    materialize(store, sample, args.output)
                    result = dict(materialized=args.sample)
                else:
                    result = replay_sample(store, sample, args.python)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
