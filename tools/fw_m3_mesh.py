"""Capture and compare the fixed-command B19 mesh experiment on WSL."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack, contextmanager, suppress
import gzip
from hashlib import sha256
from io import BytesIO
import json
from math import isclose
import multiprocessing as mp
import os
from pathlib import Path
import re
from select import select
import shutil
import signal
from statistics import median
import subprocess
import sys
from tarfile import TarInfo, open as tar_open
from time import perf_counter

from tools.fw_m3_benchmark import DEFAULT_MISSION, ROOT, SOURCE_AVL_SHA256, THREAD_LIMITS, emit, provenance, read_json
from tools.fw_m3_benchmark_evidence import BlobWriter, atomic, encoded, pack, read_blob
from tools.fw_m3_mesh_compare import (classification_changes, eligibility, fixed_command, full_row, governing_changes,
                                      mesh_invariants, mesh_roster, points, retrims, reusable_point,
                                      validate_expanded, verify_provenance)
from tools.fw_successor_benchmark import SampleTree, system_load, utc


ORDER = (("cold", (12, 6)), ("warm-1", (12, 6)), ("warm-2", (6, 12)), ("warm-3", (12, 6)))
HOST_TIMEOUT_S = 120
INACTIVITY_TIMEOUT_S = 600
PATH_ARGUMENTS = {
    "avl": "<stock-avl-3.52>",
    "inputs": "<m0-inputs>",
    "mission": "<mission-json>",
    "git_root": "<git-checkout>",
    "output": "<request-output>",
    "reference": "<portable-expanded-12>",
    "sensitivity": "<portable-expanded-6>",
}


def local_paths(args, **overrides):
    options = vars(args) | overrides
    names = {str(Path(options[name]).resolve()): token for name, token in PATH_ARGUMENTS.items()
             if options.get(name) is not None}
    for path, token in ((ROOT, "<frozen-source>"), (Path(sys.executable), "<benchmark-python>"),
                        (Path.home(), "<operator-home>")):
        names.setdefault(str(path), token)
    for path, token in list(names.items()):
        if match := re.match(r"^/mnt/([a-z])/([^/]+/[^/]+)(?:/|$)", path):
            drive, account = match.groups()
            if account.lower().startswith("users/"):
                names.setdefault(f"/mnt/{drive}/{account}", "<operator-windows-home>")
            windows = f"{drive.upper()}:{path[6:]}"
            names.setdefault(windows, token)
            names.setdefault(windows.replace("/", "\\"), token)
    return dict(sorted(names.items(), key=lambda item: -len(item[0])))


def portable(value, names):
    if isinstance(value, str):
        for path, token in names.items():
            value = re.sub(re.escape(path) + r"(?![\w.-])", lambda _: token, value)
    elif isinstance(value, dict):
        stock_solver = value.get("executable_sha256") == SOURCE_AVL_SHA256
        value = {key: PATH_ARGUMENTS["avl"] if key == "executable" and stock_solver
                 else portable(item, names) for key, item in value.items()}
    elif isinstance(value, (list, tuple)):
        value = [portable(item, names) for item in value]
    return value


def portable_archive(output, stamp, names):
    """Preserve solver bytes and replace local invocation examples in archived prose."""
    clean_tar = BytesIO()
    source = output / "source.tar.gz"
    original = {}
    with tar_open(source, "r:gz") as reader, tar_open(fileobj=clean_tar, mode="w") as writer:
        for entry in reader:
            data = reader.extractfile(entry).read()
            clean = portable(data.decode("utf8"), names).encode("utf8")
            if clean != data:
                if not entry.name.endswith(".md"):
                    raise ValueError(f"Local path in frozen code: {entry.name}")
                original[entry.name] = stamp["source_sha256"][entry.name]
                stamp["source_sha256"][entry.name] = sha256(clean).hexdigest()
            item = TarInfo(entry.name)
            item.size = len(clean)
            writer.addfile(item, BytesIO(clean))
    if original:
        atomic(source, gzip.compress(clean_tar.getvalue(), compresslevel=1, mtime=0))
        stamp["original_prose_sha256"] = original
    patch = gzip.decompress((output / "tracked.patch.gz").read_bytes())
    if any(path.encode() in patch for path in names):
        raise ValueError("Local invocation path in frozen tracked patch")


def portable_stamp(args, stamp, names):
    stamp = portable(stamp, names)
    stamp["command"] = ["python", "-m", "tools.fw_m3_mesh", args.action]
    for key, token in PATH_ARGUMENTS.items():
        if getattr(args, key, None) is not None:
            stamp["command"].extend((f"--{key.replace('_', '-')}", token))
    return stamp


def timing_cases(mission):
    rows = mesh_roster(mission)
    commands = {}
    for key, row in rows.items():
        phase, mode, speed = row["phase"], row["mode"], row["condition"]["speed_m_s"]
        command = dict(alpha_deg=5., elevator_deg=0., aileron_deg=0., p_rad_s=0., gamma_deg=0., thrust_n=0.)
        if phase == "cruise" and mode == "off":
            command.update(elevator_deg=-2.)
        elif phase == "launch" and mode == "full" and speed == 10:
            command.update(alpha_deg=8., elevator_deg=2., thrust_n=None,
                           gamma_deg=row["condition"]["climb_path_limit_deg"])
        elif phase == "roll" and speed == 8 and row["edge"] == "nominal":
            command.update(alpha_deg=10., elevator_deg=3., aileron_deg=4. * row["sign"],
                           p_rad_s=1.2 * row["sign"])
        else:
            continue
        commands[key] = dict(condition=row["condition"], command=command)
    if len(commands) != 4:
        raise ValueError("Timing subset must contain exactly four commands")
    return commands


def capture_group(args, mission, output, group):
    from planeopt.fw_successor_direct import THRUST_TOL_N, DirectEvaluator
    from planeopt.mvp_controls import AVL_CLAF_THICKNESS

    worker = output / "sessions" / group[0][0]
    worker.mkdir()
    blobs = BlobWriter(output / "blobs")
    names = local_paths(args, output=output)
    captured = {}

    def save(number, artifacts):
        record = {}
        for name, data in artifacts.items():
            if name == "stdout.txt":
                data = portable(data.decode("utf8", errors="surrogateescape"), names).encode(
                    "utf8", errors="surrogateescape")
            if any(path.encode() in data for path in names):
                raise ValueError(f"Local invocation path in native artifact: {name}")
            record[name] = blobs.put(data)
        captured[number] = record

    results = {}
    started = perf_counter()
    with DirectEvaluator.from_revision(
        args.inputs / "designs/flying-wing-1", mission["revision"], catalog_dir=args.inputs / "catalog",
        avl_command=str(args.avl), chords=args.chords, work_dir=worker, artifact_sink=save, fresh=True,
        claf=AVL_CLAF_THICKNESS,
    ) as evaluator:
        for key, row in group:
            begin = perf_counter()
            command = row["command"].copy()
            condition = row["condition"]
            thrust = command.pop("thrust_n")
            if thrust:
                # Bind the same installed power at the frozen requested thrust.
                power = evaluator._power(condition, required=None if row.get("full_power") else thrust)
                capture = evaluator._capture(condition, command["alpha_deg"], command["elevator_deg"],
                                             command["aileron_deg"], command["p_rad_s"], 0., 0., 0., None, None)
                state = evaluator._forces(condition, capture, command["gamma_deg"], thrust, power, True)
                if (not power or power["violations"] or abs(power["thrust_n"] - thrust) > THRUST_TOL_N
                        or state["modeled_drag_n"] is None):
                    state.update(status="unresolved", gap="Unsupported installed fixed-command operating point")
            else:
                state = evaluator.evaluate(condition, **command, throttle=1. if thrust is None else 0.)
            number = state["state_id"]
            if state["counts"]["operating_points"] != 1 or number not in captured:
                raise ValueError(f"Incomplete native point for {key}")
            results[key] = dict(state=blobs.put(encoded(portable(state, names))), native=captured.pop(number),
                                elapsed_s=perf_counter()-begin)
            atomic(output / "progress" / f"{key}.json", encoded(results[key]))
        counts = evaluator.counts
        bindings = portable(evaluator.mission_bindings, names)
    return dict(cases=results, counts=counts, solver=bindings, elapsed_s=perf_counter()-started,
                affinity=sorted(os.sched_getaffinity(0)), pid=os.getpid())


def fixed_request(args, mission, request, pool):
    started = perf_counter()
    output = Path(request["output"])
    commands = request["commands"]
    (output / "blobs").mkdir()
    (output / "sessions").mkdir()
    size = min(4, len(commands))
    batches = [list(commands.items())[offset::size] for offset in range(size)]
    jobs = [pool.submit(capture_group, args, mission, output, group) for group in batches]
    groups = [job.result() for job in jobs]
    index = pack(output / "blobs", output)
    shutil.rmtree(output / "sessions")
    shutil.rmtree(output / "blobs")
    result = dict(schema="fw-m3-fixed-mesh-v1", commands=commands, groups=groups, index=index,
                  server_elapsed_s=perf_counter()-started, chords=args.chords,
                  matrices_retained_between_points=0)
    data = gzip.compress(encoded(result), compresslevel=1, mtime=0)
    atomic(output / "result.json.gz", data)
    fd = os.open(output, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    emit("result", sha256=sha256(data).hexdigest())


def server(args):
    # Import the evaluator before forking. Each task constructs and closes its own instance.
    __import__("planeopt.fw_successor_direct")

    mission = read_json(args.mission)
    with ProcessPoolExecutor(4, mp_context=mp.get_context("fork")) as pool:
        emit("ready")
        for line in sys.stdin:
            fixed_request(args, mission, json.loads(line), pool)


@contextmanager
def host(args, chords):
    command = [sys.executable, "-m", "tools.fw_m3_mesh", "_server", "--inputs", str(args.inputs),
               "--avl", str(args.avl), "--mission", str(args.mission), "--chords", str(chords)]
    started = perf_counter()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                          start_new_session=True) as child:
        try:
            if read_reply(child, HOST_TIMEOUT_S)["event"] != "ready":
                raise RuntimeError("Fixed-command server did not start")
            yield child, perf_counter()-started
            child.stdin.close()
            if child.wait(timeout=HOST_TIMEOUT_S):
                raise RuntimeError("Fixed-command server failed")
        except BaseException:
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            raise


def read_reply(child, timeout, progress=None):
    count = 0
    deadline = perf_counter() + timeout
    while not select([child.stdout], [], [], min(1., max(0., deadline-perf_counter())))[0]:
        if progress is not None:
            observed = len(list(progress.glob("*.json")))
            if observed > count:
                count = observed
                deadline = perf_counter() + timeout
        if perf_counter() >= deadline:
            raise TimeoutError(f"Fixed-command host gave no reply or completed case for {timeout}s")
    line = child.stdout.readline()
    if not line:
        raise RuntimeError(f"Fixed-command host {child.pid} exited before sending a reply")
    return json.loads(line)


def request(child, commands, output, startup_s=None):
    from psutil import AccessDenied, NoSuchProcess, Process

    before = system_load()
    output.mkdir()
    progress = output / "progress"
    progress.mkdir()
    atomic(output / "request.json", encoded(dict(commands=commands, host_pid=child.pid, submitted_utc=utc())))
    sampler = SampleTree()
    sampler.root = Process(child.pid)
    sampler.start_cpu = sampler.root.cpu_times()
    prior_cpu = {}
    for process in sampler.root.children(recursive=True):
        with suppress(NoSuchProcess, AccessDenied):
            times = process.cpu_times()
            prior_cpu[process.pid, process.create_time()] = times.user + times.system
    try:
        with sampler:
            submitted = perf_counter()
            print(json.dumps(dict(commands=commands, output=str(output))), file=child.stdin, flush=True)
            response = read_reply(child, INACTIVITY_TIMEOUT_S, progress)
            received = perf_counter()
            if response["event"] != "result":
                raise RuntimeError("Unexpected fixed-command server reply")
    except BaseException as error:
        names = local_paths(argparse.Namespace(), output=output)
        atomic(output / "failure.json", encoded(dict(error=portable(repr(error), names), observed_utc=utc())))
        raise
    receipt = received-submitted
    resources = sampler.report()
    resources["tree_cpu_s_reaped_only"] = resources.pop("tree_cpu_s")
    resources["sampled_interval_child_cpu_s"] = sum(max(0., value-prior_cpu.get(key, 0.))
                                                    for key, value in sampler.cpu.items())
    client = dict(startup_s=startup_s, receipt_s=receipt, submitted_monotonic=submitted,
                  resources=resources, before_load=before, after_load=system_load(),
                  result_sha256=response["sha256"], received_utc=utc())
    atomic(output / "client.json", encoded(client))
    print(f"{output.name}: {receipt:.3f}s to receipt", flush=True)
    return client


def verify_state(key, requested, state, native, chords):
    command = requested["command"]
    condition = requested["condition"]
    avl = state["avl"]
    if (state["counts"]["process_starts"] != 1 or state["counts"]["operating_points"] != 1
            or not re.search(rb"Athena Vortex Lattice\s+Program\s+Version\s+3\.52\b", native["stdout.txt"])
            or avl["solver"]["executable_sha256"] != SOURCE_AVL_SHA256
            or avl["solver"]["executable"] != PATH_ARGUMENTS["avl"]
            or not avl["mesh"]["surfaces"]
            or any(surface["chordwise_panels"] != chords for surface in avl["mesh"]["surfaces"])):
        raise ValueError(f"Fixed observation lacks the requested fresh stock lattice: {key}")
    coefficients = state["loads"]["totals"]["coefficients"]
    span = avl["reference"]["dimensions"]["span_m"]
    speed = condition["speed_m_s"]
    requested_coefficients = dict(Alpha=command["alpha_deg"], pitch=command["elevator_deg"],
                                  roll=command["aileron_deg"], Beta=0., **{
                                      "pb/2V": command["p_rad_s"]*span/(2*speed), "qc/2V": 0., "rb/2V": 0.})
    if any(not isclose(coefficients[name], value, rel_tol=0., abs_tol=.0001)
           for name, value in requested_coefficients.items()):
        raise ValueError(f"Fixed observation does not match the requested native commands: {key}")
    thrust = command["thrust_n"]
    power = state.get("power")
    if thrust is None:
        if not power or not 0. < state["throttle"] <= 1.000001:
            raise ValueError(f"Missing full available power state: {key}")
        thrust = power["thrust_n"]
    if (state["gamma_deg"] != command["gamma_deg"] or state["thrust_n"] != thrust
            or any(state["condition"][actual] != condition[expected] for actual, expected in (
                ("speed_ms", "speed_m_s"), ("day", "day"), ("phase", "phase"),
                ("mass_level", "mass_case"), ("workbook_case", "placement")))
            or state["loads"]["state"]["cg_xyz_m"] != condition["cg_xyz_m"]
            or not isclose(state["loads"]["state"]["weight_n"], condition["mass_kg"]*9.80665, abs_tol=1e-8)
            or any(not isclose(state["condition"][name], condition["atmosphere"][name], rel_tol=1e-8)
                   for name in ("pressure_pa", "temperature_k", "density_kg_m3"))):
        raise ValueError(f"Fixed observation does not match the requested physical inputs: {key}")


def replay_fixed(output, commands, chords, *, expected_invariants=None):
    data = (output / "result.json.gz").read_bytes()
    if sha256(data).hexdigest() != read_json(output / "client.json")["result_sha256"]:
        raise ValueError(f"Published fixed-command result hash differs: {output}")
    result = json.loads(gzip.decompress(data))
    if result["commands"] != commands or result["chords"] != chords:
        raise ValueError("Published fixed-command case bindings differ")
    if read_json(output / "request.json")["commands"] != commands:
        raise ValueError("Submitted fixed-command case bindings differ")
    seen = set()
    points = {}
    for group in result["groups"]:
        if (group["affinity"] != list(range(8)) or group["solver"]["chordwise_panels"] != chords
                or group["solver"]["solver"]["executable"] != PATH_ARGUMENTS["avl"]):
            raise ValueError("Fixed-command worker bindings differ")
        invariants = mesh_invariants(group["solver"])
        if expected_invariants is None:
            expected_invariants = invariants
        if invariants != expected_invariants or invariants["solver"]["executable_sha256"] != SOURCE_AVL_SHA256:
            raise ValueError("Fixed-command evidence has inconsistent solver bindings")
        if any(group["counts"].get(key) != len(group["cases"])
               for key in ("native_invocations", "operating_points", "process_starts")):
            raise ValueError(f"Fixed-command worker did not use one fresh native point per case: {group['counts']}")
        group_ids = set()
        for key, case in group["cases"].items():
            if key in points:
                raise ValueError(f"Duplicate fixed-command evidence: {key}")
            def fetch(digest):
                seen.add(digest)
                return read_blob(output, result["index"], digest)
            state = json.loads(fetch(case["state"]))
            native = {name: fetch(digest) for name, digest in case["native"].items()}
            if any(case["native"].get(name) != digest for hashes in (state["avl"]["source_sha256"],
                   state["avl"]["mesh"]["lattice_sha256"], state["profile"]["source_sha256"])
                   for name, digest in hashes.items()):
                raise ValueError(f"Native fixed-command identity differs: {key}")
            verify_state(key, commands[key], state, native, chords)
            group_ids.add(state["state_id"])
            points[key] = state
        if group_ids != set(range(1, 1 + len(group["cases"]))):
            raise ValueError("Fixed-command native state IDs differ from worker attempt inventory")
    if set(points) != set(commands) or seen != set(result["index"]):
        raise ValueError("Published fixed-command evidence inventory differs")
    return points, expected_invariants


def timing(args, mission):
    commands = timing_cases(mission)
    with ExitStack() as stack:
        hosts = {}
        for pair, order in ORDER:
            for chords in order:
                if pair == "cold":
                    hosts[chords] = stack.enter_context(host(args, chords))
                child, startup = hosts[chords]
                output = args.output / f"{pair}-{chords}"
                request(child, commands, output, startup if pair == "cold" else None)
            if pair == "cold":
                cold, _ = replay_timing_samples(args.output, commands, (ORDER[0],))
                atomic(args.output / "cold-correctness.json.gz",
                       gzip.compress(encoded(cold), compresslevel=1, mtime=0))
    report = timing_report(args.output, commands)
    publish_report(args.output, report)
    print(json.dumps(report["summary"]), flush=True)


def replay_timing_samples(output, commands, order):
    receipts, comparisons = {}, {}
    invariants = None
    for pair, arms in order:
        observations = {}
        for chords in arms:
            sample = output / f"{pair}-{chords}"
            observations[chords], invariants = replay_fixed(sample, commands, chords,
                                                            expected_invariants=invariants)
            receipts[pair, chords] = read_json(sample / "client.json")
        comparisons[pair] = {key: points(observations[12][key], observations[6][key]) for key in commands}
    return comparisons, receipts


def timing_report(output, commands):
    verify_provenance(output)
    comparisons, receipts = replay_timing_samples(output, commands, ORDER)
    cold = json.loads(gzip.decompress((output / "cold-correctness.json.gz").read_bytes()))
    if cold != {"cold": comparisons["cold"]}:
        raise ValueError("Cold correctness reduction differs from replay")
    summary = {}
    for chords in (12, 6):
        warm = [receipts[pair, chords]["receipt_s"] for pair, _ in ORDER if pair != "cold"]
        summary[chords] = dict(cold_receipt_s=receipts["cold", chords]["receipt_s"],
                               warm_receipt_s=warm, warm_median_s=median(warm), warm_range_s=[min(warm), max(warm)])
    return dict(schema="fw-m3-mesh-timing-v1", scope="four predeclared fixed commands, through client receipt",
        receipts={f"{pair}-{chords}": run for (pair, chords), run in receipts.items()},
        order=ORDER, summary=summary, comparisons=comparisons)


def comparison(args, mission, *, offline=False):
    roots = (args.reference, args.sensitivity)
    for root in roots:
        if read_json(root / "release.json")["schema"] != "fw-m3-portable-request-v1":
            raise ValueError("Mesh comparison requires published expanded requests")
    reference, sensitivity = validate_expanded(roots)
    if reference["mission"] != mission:
        raise ValueError("Fixed-command workload differs from the expanded evidence mission")
    stamps = verify_provenance(*roots, args.output)
    fresh = {12: {}, 6: {}}
    rows = {}
    for key, declared in mesh_roster(mission).items():
        left = full_row(roots[0], reference, key)
        right = full_row(roots[1], sensitivity, key)
        command = fixed_command(left)
        archived = reusable_point(left, command) if command is not None else None
        rows[key] = dict(withheld=declared["withheld"], command=command,
                         reference_fixed_basis="expanded native" if archived else "fresh explicit command",
                         archived=archived, retrim=retrims(left, right))
        if command is not None:
            fresh[6][key] = dict(condition=declared["condition"], command=command,
                                 full_power=declared["mode"] == "full")
            if archived is None:
                fresh[12][key] = fresh[6][key]
    fixed = {12: {}, 6: {}}
    for chords, commands in fresh.items():
        if not commands:
            continue
        output = args.output / f"fixed-{chords}"
        if not offline:
            with host(args, chords) as (child, startup):
                request(child, commands, output, startup)
        expanded = reference if chords == 12 else sensitivity
        binding = expanded["mission_result"]["identity_data"]["solver"]
        fixed[chords], _ = replay_fixed(output, commands, chords, expected_invariants=mesh_invariants(binding))
    for key, row in rows.items():
        a = row.pop("archived") or fixed[12].get(key)
        row["fixed"] = points(a, fixed[6].get(key))
        if row["command"] is None:
            row["reference_fixed_basis"] = "no observed reference command"
        row["eligibility"] = eligibility([row["retrim"]["eligibility"], row["fixed"]["eligibility"]])
    mission_a, mission_b = (result["mission_result"]["report"] for result in (reference, sensitivity))
    mission_changes = classification_changes(mission_a, mission_b)
    if mission_a["grid"]["cases"] != mission_b["grid"]["cases"]:
        mission_changes["grid.cases"] = [mission_a["grid"]["cases"], mission_b["grid"]["cases"]]
    a_records, b_records = (run["mission_result"]["records"] for run in (reference, sensitivity))
    for key, a_record in a_records.items():
        b_record = b_records[key]
        for name in ("checks", "state"):
            changed = classification_changes(a_record[name], b_record[name])
            if changed:
                mission_changes[f"{key}.{name}"] = changed
    return dict(schema="fw-m3-mesh-comparison-v1", cases=rows, mission=[mission_a, mission_b],
                  governing_case_changes=governing_changes(reference, sensitivity),
                  mission_classification_changes=mission_changes, eligibility=eligibility(
                      [row["eligibility"] for row in rows.values()] + ["fail" if mission_changes else "pass"]),
                  complete_retrim_arms=[dict(client=read_json(root / "client.json"),
                                             provenance=stamp,
                                             solver=run["mission_result"]["identity_data"]["solver"],
                                             counts=run["counts"], scope_intervals=run["scope_intervals"],
                                             phase_intervals=run["phase_intervals"])
                                        for root, run, stamp in zip(roots, (reference, sensitivity), stamps[:2],
                                                                    strict=True)])


def publish_report(output, result):
    atomic(output / "comparison.json.gz", gzip.compress(encoded(result), compresslevel=1, mtime=0))


def replay_report(args, mission):
    expected = gzip.decompress((args.output / "comparison.json.gz").read_bytes())
    if args.reference is None and args.sensitivity is None:
        actual = timing_report(args.output, timing_cases(mission))
    elif args.reference is not None and args.sensitivity is not None:
        actual = comparison(args, mission, offline=True)
    else:
        raise ValueError("Supply both expanded arm directories to replay fixed and retrim correctness")
    if expected != encoded(actual):
        raise ValueError("Published mesh comparison differs from the offline reduction")
    emit("mesh-replayed", schema=actual["schema"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("timing", "compare", "_server"):
        sub = commands.add_parser(name)
        sub.add_argument("--inputs", type=lambda path: Path(path).resolve(), required=True)
        sub.add_argument("--avl", type=lambda path: Path(path).resolve(), required=True)
        sub.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
        if name != "_server":
            sub.add_argument("--output", type=lambda path: Path(path).resolve(), required=True)
            sub.add_argument("--git-root", type=Path, default=ROOT)
        if name == "compare":
            sub.add_argument("--reference", type=Path, required=True)
            sub.add_argument("--sensitivity", type=Path, required=True)
        elif name == "_server":
            sub.add_argument("--chords", type=int, choices=(12, 6), required=True)
    sub = commands.add_parser("roster")
    sub.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
    sub = commands.add_parser("replay", help="Replay paired timing or fixed commands and expanded retrims offline")
    sub.add_argument("output", type=Path)
    sub.add_argument("--mission", type=Path, default=DEFAULT_MISSION)
    sub.add_argument("--reference", type=Path)
    sub.add_argument("--sensitivity", type=Path)
    args = parser.parse_args()
    if args.action == "roster":
        mission = read_json(args.mission)
        print(json.dumps(dict(comparison=list(mesh_roster(mission)), timing=timing_cases(mission)), indent=2))
    elif args.action == "_server":
        server(args)
    elif args.action == "replay":
        replay_report(args, read_json(args.mission))
    else:
        os.sched_setaffinity(0, set(range(8)))
        for var in THREAD_LIMITS:
            os.environ[var] = "1"
        if sha256(args.avl.read_bytes()).hexdigest() != SOURCE_AVL_SHA256:
            raise ValueError("The mesh experiment requires the frozen stock AVL 3.52 executable")
        args.output.mkdir(parents=True)
        args.workers = 4
        names = local_paths(args)
        stamp = portable_stamp(args, provenance(args), names)
        portable_archive(args.output, stamp, names)
        for name in ("fw_m3_mesh.py", "fw_m3_mesh_compare.py"):
            source = (ROOT / "tools" / name).read_bytes()
            atomic(args.output / name, source)
            stamp.setdefault("standalone_source_sha256", {})[name] = sha256(source).hexdigest()
        atomic(args.output / "provenance.json", encoded(stamp))
        mission = read_json(args.mission)
        try:
            if args.action == "timing":
                timing(args, mission)
            else:
                result = comparison(args, mission)
                publish_report(args.output, result)
                print(result["eligibility"], flush=True)
        except BaseException as error:
            atomic(args.output / "failure.json", encoded(dict(error=portable(repr(error), names), observed_utc=utc())))
            raise


if __name__ == "__main__":
    main()
