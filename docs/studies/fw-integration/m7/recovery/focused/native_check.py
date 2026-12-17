"""Run registered public recovery scopes through the bound routine case worker."""

import argparse
from collections import Counter
from contextlib import ExitStack, nullcontext
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
from time import perf_counter
from types import SimpleNamespace
from uuid import uuid4

from projection import compare, project, safe_json


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[5]
M9_REVISION = "13a3d8bf6ddfde82a9f7caa6f723bac1bcf53c53"
TIMING = "docs/studies/fw-integration/m9/timing"
MANIFESTS = {
    "b06": "b64bac99c6881bedc73997fd928dd35c4eb76a5b4d2eacf9920c5ea05672d0aa",
    "b19": "173ea51db2d1c092e51a1ca10dc181ec14a3612b66a90a7eb1f768a3551b0a6d",
}
ARMS = ("stock-direct-v1", "stock-direct-v2", "stock-powered-v2", "stock-roll-v2", "stock-reduced-v2")
SEEDS = ("warm-high.launch.initial.level", "design-high.launch.initial.level")
OFFS = tuple(key.removesuffix(".level") + ".off" for key in SEEDS)
MATH_ENV = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS",
            "NUMEXPR_NUM_THREADS", "NUMBA_NUM_THREADS")
MIN_FREE_BYTES = 2 * 1024**3
CHECKPOINT_STAGES = {"signed", "sign"}
COORDINATOR_MIB = 384
CASE_MEMORY_MIB = 1792
MAX_TOTAL_MIB = 12288
FOCUSED_CPUS = set(range(8))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_seals(git, wing):
    def blob(name):
        return subprocess.check_output(
            [git, "show", f"{M9_REVISION}:{TIMING}/{wing}/{name}"], cwd=REPO, stderr=subprocess.DEVNULL,
        )

    raw = blob("handoff/manifest.json")
    require(digest(raw) == MANIFESTS[wing], "Portable M9 manifest digest changed")
    manifest = json.loads(raw)
    require(manifest["workload"] == manifest["key"] == wing and manifest["purpose"] == "nominal"
            and manifest["scope"] == "portable_previews", "Unexpected M9 handoff identity")

    def read(name):
        meta = manifest["files"][name]
        compressed = blob("handoff/" + name)
        require(len(compressed) == meta["gzip_bytes"] and digest(compressed) == meta["gzip_sha256"],
                "Compressed M9 handoff artifact differs")
        data = gzip.decompress(compressed)
        require(len(data) == meta["bytes"] and digest(data) == meta["sha256"],
                "Decoded M9 handoff artifact differs")
        return json.loads(data)

    request, preview = read("d/request.json.gz"), read("d/preview.json.gz")
    require(request["name"] == "screen_design" and request["arguments"]["engine"] == preview["engine"]
            == "fw-successor-routine-v1" and request["arguments"]["candidate_revision"] == preview["revision"]
            == wing and request["arguments"]["configuration"] == preview["configuration"]["id"] == ARMS[0],
            "Request and preview differ from nominal direct identity")
    return request, preview


def selected_roles(stage, plan, sign_roles=(), *, extra=()):
    rows = {row["id"]: row for row in plan.roster}
    planned = {row["case_id"]: row for row in plan.preview["cases"]}
    if stage == "seed":
        requested = set(SEEDS)
        require(tuple(rows[key]["seed"] for key in SEEDS) == OFFS, "B06 LEVEL seed roles changed")
    elif stage == "signed":
        matrix = [row for row in plan.roster if row["phase"] == "roll"]
        groups = Counter((row["condition"]["speed_m_s"], row["sign"], row["edge"]) for row in matrix)
        require(set(groups) == {(speed, sign, edge) for speed in (8, 10) for sign in (-1, 1)
                                for edge in ("low", "nominal", "high")} and set(groups.values()) == {4},
                "Signed launch matrix differs from the registered 48 roles")
        requested = {row["id"] for row in matrix}
    else:
        require(stage == "sign" and sign_roles and len(set(sign_roles)) == len(sign_roles),
                "Sign control requires unique sealed comparison roles")
        requested = set(sign_roles)
    scope = set(requested) | set(extra)
    pending = sorted(scope)
    for key in pending:
        require(key in rows, "Selected role leaves the published mission roster")
        case = planned[key]
        dependencies = set(case["depends_on"])
        if case.get("alias_of"):
            dependencies.add(case["alias_of"])
        # A FULL comparison seed may be omitted by direct early dispatch. Run it in all
        # arms so the physical scope remains matched and W5 uses fresh parent evidence.
        if rows[key]["seed"]:
            dependencies.add(rows[key]["seed"])
        pending.extend(sorted(dependencies - scope))
        scope.update(dependencies)
    return requested, scope


def install_paths():
    sys.path.extend((str(REPO / "tools"), str(HERE.parent)))


def private_root(destination):
    require(destination.is_absolute() and destination.parent.resolve(strict=True) == destination.parent,
            "Use a fresh absolute local Linux output directory without symlinks")
    require(not destination.is_relative_to("/mnt") and not destination.is_relative_to(REPO),
            "Place raw evidence on private Linux storage outside the worktrees")
    require(shutil.disk_usage(destination.parent).free >= MIN_FREE_BYTES,
            "Private evidence destination lacks 2 GiB free")
    destination.mkdir(mode=0o700)


def write(path, payload):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, sort_keys=True, separators=(",", ":"), allow_nan=False)
        stream.write("\n")


def invoke_cases(plan, scope, policy, kwargs, output, seconds, lease_live, *,
                 signed_storage=None, reservation=None, worker_mission_run_id=None, worker_policy=None):
    from resource import RUSAGE_SELF, getrusage

    from planeopt.fw_m5_pool import RequestPool
    from planeopt.fw_m5_schedule import run_ready_queue
    from planeopt.fw_successor_mission import merge_mission_batches
    from planeopt.fw_successor_optional import optional_work_counts
    from planeopt.fw_successor_runtime import _Ledger, _allowances, _count_work
    from planeopt.fw_successor_runtime_evidence import WorkerEvents, encoded
    from planeopt.fw_successor_runtime_worker import WorkContext, init_worker, run_case

    mission, roster = json.loads(encoded([plan.mission, plan.roster]))
    switches = policy.switches if policy else ()
    diagnostics = dict(kwargs["diagnostics"], vsm=None, flow5=False)
    aliases = plan.preview["aliases"]
    budget = kwargs["budget"]
    workers = worker_policy["workers"] if worker_policy is not None else 1
    cpu_slots = worker_policy["cpu_slots"] if worker_policy is not None else 1
    allowance = _allowances(roster, diagnostics, scope, aliases, budget, policy=policy)
    published = {row["case_id"]: row["max_native_invocations"] for row in plan.preview["cases"]
                 if row["case_id"] in scope}
    require(published == allowance["avl_points_by_case"], "Runtime allowance differs from published case caps")
    for name in ("objects", "workers", "worker-events"):
        (output / name).mkdir()
    journal = WorkerEvents(output / "worker-events")
    start = perf_counter()
    deadline = start + seconds
    dropped_lease = False

    def stopping():
        nonlocal dropped_lease
        dropped_lease |= not lease_live()
        return dropped_lease or perf_counter() >= deadline

    options = {name: kwargs[name] for name in ("design", "catalog_dir", "avl_command", "configuration", "diagnostics")}
    mission_run_id = worker_mission_run_id if worker_mission_run_id is not None else "focused-" + uuid4().hex
    options.update(output=output, chords=12, mission_run_id=mission_run_id, rechecked=frozenset())
    points = [mission.get("cruise"), mission.get("fast"), mission.get("low_speed"), *mission["launch"]]
    options["anchor_speed"] = next(point["speed_m_s"] for point in points if point and point["speed_m_s"] > 0)
    if policy:
        options["optional_policy"] = policy.binding()

    with (output / "events.jsonl").open("x", encoding="utf-8", buffering=1) as stream:
        def emit(**event):
            stream.write(json.dumps(event, separators=(",", ":"), allow_nan=False) + "\n")

        ledger = _Ledger(journal, emit)

        def unavailable_diagnostic(*_args):
            raise RuntimeError("Diagnostics are out of this focused scope")

        def settle_gap(key, prior):
            # The genuine bound case path settles declaration gaps without native work.
            context = WorkContext(options, mission, roster, journal, deadline)
            try:
                result, paths, _ = context.case([key], prior, {}, switches)
                return result, paths
            finally:
                context.evaluator.close()

        def new_pool():
            return RequestPool({"case": run_case}, init_worker, (options, mission, roster, journal, deadline),
                               workers=workers, cpu_slots=cpu_slots, memory_mib=budget, cutoff=deadline,
                               work_dir=output)

        if signed_storage is None:
            pool_context = new_pool()
        else:
            from signed_admission import calibrated_free_bytes, record_pool_exit, require_case_space

            pool_context = record_pool_exit(
                new_pool, ledger, output / "pool-exit.json", reservation=reservation,
                declared_workers=workers if worker_policy is not None else None,
            )
        with pool_context as pool:
            if worker_policy is not None:
                slot_pids = [process.pid for process, _ in pool._slots]
                require(len(slot_pids) == len(set(slot_pids)) == workers,
                        "Worker pool differs from the admitted slot count")
            widest_case = max(published.values(), default=0)

            def submit(scope, prior, evidence, *, memory_mib):
                if stopping():
                    raise TimeoutError("Focused dispatch stopped before case admission")
                if signed_storage is not None:
                    key, = scope
                    free = calibrated_free_bytes(signed_storage, output)
                    required = require_case_space(free, signed_storage, published[key], concurrent_cases=workers,
                                                  other_case_starts=widest_case)
                    dispatch_limits = (dict(maximum_starts=published[key], concurrent_cases=workers,
                                            other_case_starts=widest_case) if worker_policy is not None else {})
                    emit(event="signed_storage_admitted", case_id=key, free_bytes=free,
                         required_bytes=required, at=perf_counter(), **dispatch_limits)
                return pool.submit(tuple(scope), "case", scope, prior, evidence, switches, memory_mib=memory_mib)

            queued = run_ready_queue(
                mission, roster=roster, opening=plan.preview["opening"], scope=scope, routine=True,
                submit_case=submit, submit_sweep=unavailable_diagnostic, submit_flow=unavailable_diagnostic,
                workers=workers, memory_mib=budget, switches=switches, emit=ledger.emit, drain=ledger.drain,
                vsm_enabled=False, flow_enabled=False, stopping=stopping, settle_gap=settle_gap,
                recover_roll=bool(policy and policy.recover_roll),
            )
            if queued["stopped"]:
                pool.shutdown(cancel=True)
        if signed_storage is None:
            ledger.drain()
            if queued["stopped"]:
                ledger.account_group_cleanup()
        coordinator_rss = getrusage(RUSAGE_SELF).ru_maxrss * 1024
        write(output / "queue.json", dict(trace=queued["trace"], jobs=queued["jobs"], pool=pool.events,
                                          peak_rss_bytes=pool.peak_rss_bytes, coordinator_rss_bytes=coordinator_rss,
                                          allowances=allowance,
                                          evidence=queued["evidence"], observations=queued["observations"]))
        encountered = Counter(row["case_id"] for row in ledger.events if row["event"] == "native_started")
        require(all(key in published and count <= published[key] for key, count in encountered.items()),
                "Recorded native starts cross the published per-case ceiling")
        require(coordinator_rss + pool.peak_rss_bytes <= (budget + COORDINATOR_MIB) * 1024**2,
                "Conservative sum of measured process-group peaks exceeds the total memory allowance")
        require(not dropped_lease, "Reservation holder exited during the focused run")
        require(not queued["stopped"], "Focused arm reached its deadline. Partial evidence is retained")
        require(set(queued["evidence"]) == scope, "Focused queue did not account for its declared scope")
        if worker_policy is not None:
            from signed_admission import durable_receipt, verify_pool_execution

            readback = verify_pool_execution(pool.events, slot_pids, worker_policy)
            durable_receipt(output / "pool-readback.json", readback)

    merged = merge_mission_batches(mission, queued["batches"], roster=roster, routine=True,
                                   require_complete=False)
    write(output / "mission.json", merged)
    work = _count_work(ledger.events, merged, queued["evidence"], allowance, partial=False)
    if policy:
        work.update(optional_work_counts(merged["records"], queued["evidence"],
                                         allowance["optional_method_limits"], policy))
    return SimpleNamespace(mission=merged, evidence=queued["evidence"], work=work, allowance=allowance,
                           peak_rss_bytes=pool.peak_rss_bytes, coordinator_rss_bytes=coordinator_rss,
                           wall_s=perf_counter() - start)


def signed_storage_plan(args, ceilings, stock_sha256):
    from signed_admission import calibrated_free_bytes, durable_receipt, signed_storage_budget

    path = args.signed_calibration
    require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 65536,
            "Use a bounded local signed storage calibration file")
    raw = path.read_bytes()
    require(digest(raw) == args.signed_calibration_sha256, "Signed storage calibration differs from the reviewed digest")
    data = json.loads(raw)
    require(data["schema"] == "fw-m7-signed-storage-calibration-v1" and data["wing"] == args.wing
            and data["chordwise_panels"] == 12 and data["avl_sha256"] == stock_sha256,
            "Signed storage calibration does not match this wing, mesh and stock solver")
    sources = data["source_sha256"]
    require(isinstance(sources, list) and sources
            and all(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) for value in sources),
            "Signed storage calibration needs public source digests")
    keys = ("largest_attempt_bytes", "largest_case_bytes", "input_bytes")
    sizes = {name: data[name] for name in keys}
    reference = signed_storage_budget(ceilings, **sizes, arm=args.arm)
    reference["filesystem"] = data.get("filesystem")
    # Before staging, price all five arms at the registered direct ceiling.
    direct = ceilings[ARMS[0]]
    require(sum(direct.values()) == 720, "The sealed signed direct ceiling differs from its registration")
    prestage = signed_storage_budget({arm: direct for arm in ARMS}, **sizes, arm=args.arm)
    free = calibrated_free_bytes(reference, args.output)
    durable_receipt(args.output / "signed-admission.json", dict(
        calibration_sha256=args.signed_calibration_sha256, calibration=data,
        free_before_staging=free, conservative_prestage_estimate=prestage,
        exact_scope_estimate=reference if args.stage == "signed" else None,
    ))
    require(free >= prestage["minimum_free_before_staging"],
            "Private evidence storage cannot admit the planned focused execution")
    return sizes, reference["filesystem"]


def focused_resources(args, affinity, host_total, available):
    """Select the old single-worker budget or require an exact opt-in resource binding."""
    if args.workers is None:
        memory = min(host_total, available, MAX_TOTAL_MIB)
        require(memory >= CASE_MEMORY_MIB + COORDINATOR_MIB, "Current memory cannot admit one case and coordinator")
        workers, cpu_slots = 1, 1
    else:
        workers, memory, cpu_slots = args.workers, args.memory_mib, len(FOCUSED_CPUS)
        require(affinity == FOCUSED_CPUS, "Explicit focused workers require the full CPU affinity mask 0–7")
        work_claims = CASE_MEMORY_MIB * workers + COORDINATOR_MIB
        require(1 <= workers <= 5 and work_claims <= memory <= MAX_TOTAL_MIB,
                "Explicit focused memory cannot cover all requested workers and the coordinator within the registered ceiling")
        require(host_total >= memory, "Host or cgroup capacity is below the fixed focused memory ceiling")
        require(available >= work_claims, "Available memory cannot admit all focused work claims and the coordinator")
    return dict(workers=workers, cpu_slots=cpu_slots, math_threads=1, affinity=sorted(affinity),
                worker_memory_mib=memory - COORDINATOR_MIB, coordinator_memory_mib=COORDINATOR_MIB)


def canonical_digest(value):
    return digest(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def checkpoint_sources(stage):
    paths = [HERE / name for name in ("native_check.py", "projection.py", "signed_admission.py",
                                     "calibrate_signed_storage.py", "audit_signed.py")]
    if stage == "sign":
        paths.append(HERE.parent / "replay_baseline.py")
    return {source.name: digest(source.read_bytes()) for source in paths}


def checkpoint_binding(args, run_binding, scope, configurations, baseline, harness):
    """Bind a fresh local attempt to a reproducible, deadline-matched comparison group."""
    group = dict(
        wing=args.wing, stage=args.stage, timeout_s=args.timeout,
        request_sha256=canonical_digest(run_binding["request"]), mission_sha256=run_binding["mission_sha256"],
        scope_sha256=canonical_digest(scope), configurations=configurations, model_sha256=run_binding["model"],
        model_bindings_sha256=canonical_digest(run_binding["models"]), snapshot_sha256=canonical_digest(run_binding["snapshot"]),
        input_hashes=run_binding["input_hashes"], calibration_sha256=args.signed_calibration_sha256,
        harness_sha256=harness, baseline_sha256=canonical_digest(baseline) if baseline is not None else None,
        resource_policy=run_binding["resource_policy"],
    )
    attempt_id = uuid4().hex
    return dict(schema="fw-m7-focused-checkpoint-plan-v1", stage=args.stage, wing=args.wing, arm=args.arm,
                attempt_id=attempt_id, worker_mission_run_id=f"focused-{attempt_id}",
                group_sha256=canonical_digest(group), group=group,
                configuration=configurations[args.arm], timeout_s=args.timeout,
                holder_sha256=canonical_digest(run_binding["reservation"]))


def focused_result(args, mission_sha, requested, summaries, *, checkpoint=None, worker_identity=None):
    common = dict(wing=args.wing, stage=args.stage, mission_sha256=mission_sha,
                  scope="focused_bound_avl_cases", requested=sorted(requested), arms=summaries)
    if checkpoint is not None:
        require(set(summaries) == {checkpoint["arm"]} and re.fullmatch("[0-9a-f]{64}", worker_identity or ""),
                "A checkpoint requires exactly one completed worker identity")
        return dict(schema="fw-m7-focused-checkpoint-v1", **common, arm=checkpoint["arm"],
                    attempt_id=checkpoint["attempt_id"], group_sha256=checkpoint["group_sha256"],
                    worker_mission_identity=worker_identity, worker_mission_run_id=checkpoint["worker_mission_run_id"])
    return dict(schema="fw-m7-focused-check-v1", **common,
                comparisons=[compare(summaries[left], summaries[right]) for left, right in
                             [(ARMS[0], ARMS[1]), *((ARMS[1], arm) for arm in ARMS[2:])]])


def run(args):
    from fw_m7_faults import require_reservation
    from fw_m7_workflow import stage_b06, stage_b19
    from planeopt import fingerprint
    from planeopt.fw_m5_pool import memory_capacity_mib
    from planeopt.fw_successor_mission import fingerprint as identity
    from planeopt.fw_successor_routine_bindings import (
        STOCK_AVL_SHA256, RoutineServerSettings, check_binaries, model_bindings, native_bindings,
        require_configuration,
    )
    from planeopt.fw_successor_routine_plan import plan_routine
    from planeopt.fw_successor_routine_service import _configuration
    from planeopt.fw_successor_service import _capture_snapshot
    from planeopt.fw_successor_optional import plan_optional
    from planeopt.mvp_evaluate import _read_bound_inputs
    from planeopt.mvp_screen_service import _snapshot_hashes
    from planeopt.mvp_server import input_snapshot

    require(Path.cwd().resolve() == REPO, "Launch from the linked M7 worktree root")
    affinity = os.sched_getaffinity(0)
    require(bool(affinity) and affinity <= FOCUSED_CPUS, "Apply the authorized CPU mask 0–7")
    reservation = require_reservation(args.reservation, args.reservation_owner, args.git)
    private_root(args.output)
    args.owns_output = True
    if args.arm is not None:
        from signed_admission import sync_checkpoint_directory

        sync_checkpoint_directory(args.output.parent)
    tempfile.tempdir = str(args.output)
    resources = focused_resources(args, affinity, *memory_capacity_mib())
    budget = resources["worker_memory_mib"]
    memory = budget + COORDINATOR_MIB
    record_worker_policy = args.arm is not None or args.workers is not None

    harness = checkpoint_sources(args.stage) if args.arm is not None else None
    request, preview = read_seals(args.git, args.wing)
    signed_storage = signed_plan = input_allocation = checkpoint = worker_identity = baseline = None
    if args.stage in CHECKPOINT_STAGES:
        from audit_signed import classify_roll, derive_scope
        from signed_admission import (
            calibrated_free_bytes, durable_receipt, record_arm_storage, record_input_allocation, signed_storage_budget,
        )

        signed_reference = derive_scope(preview)
        if args.stage == "signed":
            signed_plan = signed_reference
        if args.execute:
            storage_sizes, storage_filesystem = signed_storage_plan(args, signed_reference[2], STOCK_AVL_SHA256)
    declaration = request["arguments"]["mission_declaration"]
    config = RoutineServerSettings(avl_path=args.avl, flow5_path=args.flow5,
                                   flow5_libraries=tuple(args.flow5_library), experiments=ARMS[1:])
    native, models = native_bindings(config), model_bindings()
    directories = dict.fromkeys(str(Path(item["source"]).parent) for item in native["flow5"]["libraries"].values())
    os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(directories)
    require(fingerprint._package_digest().hex() == args.model_sha256, "Installed modeling package differs from pin")
    fingerprint.require_unchanged_package()
    inputs = args.output / "inputs"
    {"b06": stage_b06, "b19": stage_b19}[args.wing](args.git, inputs)
    design = inputs / "designs" / request["arguments"]["design_folder"]
    sign_roles = ()
    if args.stage == "sign":
        from replay_baseline import replay
        baseline = replay(args.git, args.wing, args.bundle, ("cold",))
        pairs = baseline["pairs"][0]["pitch_residual_crossings"]
        sign_roles = tuple(pair["arms"]["d"]["case_id"] for pair in pairs)
        require(all(pair["arms"]["d"]["case_id"] == pair["arms"]["r"]["case_id"] for pair in pairs),
                "Historic sign anchors use different role identities")
        write(args.output / "baseline-sign-controls.json", baseline)

    with ExitStack() as stack:
        reservation_fd = os.pidfd_open(reservation[3])
        stack.callback(os.close, reservation_fd)
        snapshot = stack.enter_context(input_snapshot())
        poller = select.poll()
        poller.register(reservation_fd, select.POLLIN)
        local, catalog, snapshot_hashes, check_source = _capture_snapshot(design, args.wing, inputs / "catalog", snapshot)
        bound = _read_bound_inputs(local, args.wing, None, None, catalog, "auto")
        direct = plan_routine(bound, args.wing, declaration=declaration, workers=resources["workers"], memory_mib=budget,
                              flow5_available=native["flow5"] is not None,
                              vsm_available=models["vsm"]["status"] == "available")
        mission_sha = identity(direct.mission)
        require(mission_sha == preview["plan_fingerprint_input"]["mission_sha256"],
                "Resolved mission does not match the M9 direct preview")
        original = {row["case_id"]: row for row in preview["cases"]}
        for row in direct.preview["cases"]:
            match = original[row["case_id"]]
            require(all(identity(row[field]) == identity(match[field]) for field in ("category", "condition", "gap")),
                    "Physical row or available support differs from the sealed public study")
        require(set(original) == {row["case_id"] for row in direct.preview["cases"]} | {"geometry"},
                "Public preview and current plan have different case rosters")
        binding = _configuration(ARMS[0], config, native, models)
        require(binding == preview["configuration"], "Stock-direct-v1 reference binding differs from M9")
        run_binding = dict(request=request, native=native, models=models, model=args.model_sha256,
                           snapshot=snapshot_hashes, mission_sha256=mission_sha, affinity=sorted(affinity),
                           memory_mib=memory, coordinator_pid=os.getpid(), input_hashes=bound.hashes,
                           reservation=json.loads(reservation[2]))
        if record_worker_policy:
            run_binding["resource_policy"] = resources
        write(args.output / "binding.json", run_binding)
        plans, scopes = {}, {}
        for arm in ARMS:
            policy = require_configuration(arm, config)
            plan = plan_optional(direct, policy) if policy else direct
            requested, scope = selected_roles(args.stage, plan, sign_roles)
            plans[arm] = (plan, policy)
            scopes[arm] = scope
        scope = set().union(*scopes.values())
        # One arm can add an alias source whose prerequisites also matter in another arm.
        while True:
            closed = set().union(*(selected_roles(args.stage, plan, sign_roles, extra=scope)[1]
                                   for plan, _ in plans.values()))
            if closed == scope:
                break
            scope = closed
        ceilings = {
            arm: {row["case_id"]: row["max_native_invocations"] for row in plan.preview["cases"]
                  if row["case_id"] in scope}
            for arm, (plan, _) in plans.items()
        }
        if signed_plan is not None:
            require((requested, scope, ceilings) == signed_plan[:3],
                    "Bound signed scope or caps differ from independent sealed preview replay")
        if args.stage in CHECKPOINT_STAGES:
            durable_receipt(args.output / "bound_mission.json", direct.mission)
        scope_record = dict(requested=sorted(requested), cases=sorted(scope),
                            dependencies={arm: sorted(value - requested) for arm, value in scopes.items()},
                            ceilings=ceilings)
        write(args.output / "scope.json", scope_record)
        if not args.execute:
            return dict(schema="fw-m7-focused-plan-v1", wing=args.wing, stage=args.stage,
                        requested=sorted(requested), scope=sorted(scope), mission_sha256=mission_sha)

        if args.stage in CHECKPOINT_STAGES:
            signed_storage = signed_storage_budget(ceilings, **storage_sizes, arm=args.arm,
                                                   sign_control=args.stage == "sign")
            signed_storage["filesystem"] = storage_filesystem
            durable_receipt(args.output / "storage-scope.json", signed_storage)
            input_allocation = record_input_allocation(
                inputs, snapshot, signed_storage, args.output / "storage-inputs.json",
            )
        configurations = {arm: _configuration(arm, config, native, models, policy)
                          for arm, (_, policy) in plans.items()}
        if args.arm is not None:
            require(checkpoint_sources(args.stage) == harness, "Checkpoint study source changed during preflight")
            checkpoint = checkpoint_binding(args, run_binding, scope_record, configurations, baseline, harness)
            durable_receipt(args.output / "checkpoint.json", checkpoint)
            if args.expected_group_sha256 is not None:
                matches = args.expected_group_sha256 == checkpoint["group_sha256"]
                durable_receipt(args.output / "group-expectation.json", dict(
                    expected_sha256=args.expected_group_sha256, actual_sha256=checkpoint["group_sha256"],
                    matches=matches,
                ))
                require(matches, "Checkpoint comparison group differs from the operator-pinned digest")
        summaries = {}
        for arm in (ARMS if args.arm is None else (args.arm,)):
            plan, policy = plans[arm]
            require(require_reservation(args.reservation, args.reservation_owner, args.git) == reservation
                    and not poller.poll(0), "Reservation changed during focused preflight")
            host_total, available = memory_capacity_mib()
            if args.workers is None:
                require(available >= CASE_MEMORY_MIB + COORDINATOR_MIB,
                        "Host memory ran below safe single-case admission")
            else:
                require(focused_resources(args, os.sched_getaffinity(0), host_total, available) == resources,
                        "Focused worker resource binding changed during the block")
            if signed_storage is None:
                free, required = shutil.disk_usage(args.output).free, MIN_FREE_BYTES
            else:
                remaining = signed_storage["arms"].keys() - summaries.keys()
                required = signed_storage["reserve_bytes"] + sum(
                    signed_storage["arms"][key]["estimated_bytes"] for key in remaining
                )
                free = calibrated_free_bytes(signed_storage, args.output)
            require(free >= required, "Private evidence storage cannot admit the remaining focused arms")
            check_source()
            fingerprint.require_unchanged_package()
            check_binaries(native)
            require(_snapshot_hashes(snapshot) == snapshot_hashes, "Frozen inputs changed before dispatch")
            diagnostics = diagnostics_for_worker(plan, native)
            require(require_reservation(args.reservation, args.reservation_owner, args.git) == reservation
                    and not poller.poll(0), "Reservation changed after focused preflight")
            output = args.output / arm
            output.mkdir()
            storage = (nullcontext() if signed_storage is None
                       else record_arm_storage(output, signed_storage, arm, required, input_allocation))
            with storage:
                result = invoke_cases(
                    plan, scope, policy, dict(design=local, catalog_dir=catalog, avl_command=native["avl"]["path"],
                                              configuration=arm, budget=budget, diagnostics=diagnostics),
                    output, args.timeout, lambda: not poller.poll(0), signed_storage=signed_storage,
                    reservation=json.loads(reservation[2]) if signed_storage is not None else None,
                    worker_mission_run_id=checkpoint["worker_mission_run_id"] if checkpoint else None,
                    worker_policy=resources if record_worker_policy else None,
                )
                require(require_reservation(args.reservation, args.reservation_owner, args.git) == reservation,
                        "Reservation changed before focused evidence was closed")
                check_source()
                fingerprint.require_unchanged_package()
                check_binaries(native)
                require(_snapshot_hashes(snapshot) == snapshot_hashes and model_bindings() == models,
                        "Frozen inputs or model bindings changed during dispatch")
                arm_binding = configurations[arm]
                if checkpoint is not None:
                    require(checkpoint_sources(args.stage) == harness, "Checkpoint study source changed during dispatch")
                    identity_data = result.mission["identity_data"]
                    worker_identity = result.mission["identity"]
                    require(identity_data["run_id"] == checkpoint["worker_mission_run_id"]
                            and canonical_digest(identity_data) == worker_identity,
                            "Worker mission identity differs from the pre-dispatch checkpoint attempt")
                write(output / "measurement.json", dict(binding=arm_binding, starts_bound=result.allowance["avl_points"],
                                                       counts=result.work, peak_rss_bytes=result.peak_rss_bytes,
                                                       coordinator_rss_bytes=result.coordinator_rss_bytes,
                                                       wall_s=result.wall_s))
                summaries[arm] = project(plan, result, requested, arm_binding,
                                         classify_signed=classify_roll if signed_plan is not None else None)
                (output / "projection.json").write_text(safe_json(summaries[arm]) + "\n", encoding="utf-8")

    return focused_result(args, mission_sha, requested, summaries, checkpoint=checkpoint, worker_identity=worker_identity)


def diagnostics_for_worker(plan, native):
    from planeopt.fw_successor_runtime import _diagnostics

    flow = native["flow5"]
    return _diagnostics(plan.mission, Path(flow["worker"]["path"])) if flow else _diagnostics(plan.mission, None)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wing", choices=MANIFESTS)
    parser.add_argument("stage", choices=("seed", "signed", "sign"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--git", default="git.exe")
    parser.add_argument("--reservation", type=Path, required=True)
    parser.add_argument("--reservation-owner", required=True)
    parser.add_argument("--avl", type=Path, required=True)
    parser.add_argument("--flow5", type=Path, required=True)
    parser.add_argument("--flow5-library", type=Path, action="append", required=True)
    parser.add_argument("--model-sha256", required=True)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--timeout", type=int, help="Seconds per arm (default 600; explicit with --arm)")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--arm", choices=ARMS, help="Run one fresh signed or sign checkpoint")
    parser.add_argument("--expected-group-sha256", help="Require this checkpoint comparison group")
    parser.add_argument("--workers", type=int, choices=range(1, 6), help="Explicit signed or sign worker slots")
    parser.add_argument("--memory-mib", type=int, help="Fixed total memory including the coordinator")
    parser.add_argument("--signed-calibration", type=Path)
    parser.add_argument("--signed-calibration-sha256")
    args = parser.parse_args(argv)
    if args.arm is not None and (args.stage not in CHECKPOINT_STAGES or not args.execute or args.timeout is None):
        parser.error("--arm requires an executing signed or sign stage and an explicit --timeout")
    if args.expected_group_sha256 is not None:
        if args.arm is None or not re.fullmatch("[0-9a-f]{64}", args.expected_group_sha256):
            parser.error("--expected-group-sha256 requires a checkpoint and a lowercase SHA-256")
    args.timeout = 600 if args.timeout is None else args.timeout
    if args.workers is not None or args.memory_mib is not None:
        if args.stage not in CHECKPOINT_STAGES or not args.execute or args.workers is None or args.memory_mib is None:
            parser.error("--workers and --memory-mib must be supplied together for an executing signed or sign stage")
        if not CASE_MEMORY_MIB * args.workers + COORDINATOR_MIB <= args.memory_mib <= MAX_TOTAL_MIB:
            parser.error("The fixed memory must cover all requested workers and the coordinator within the registered ceiling")
    if args.stage in CHECKPOINT_STAGES and args.execute:
        if args.signed_calibration is None or not re.fullmatch("[0-9a-f]{64}", args.signed_calibration_sha256 or ""):
            parser.error("An executing signed or sign stage needs the reviewed storage calibration file and digest")
    elif args.signed_calibration is not None or args.signed_calibration_sha256 is not None:
        parser.error("Signed storage calibration applies to an executing signed or sign stage")
    if sys.platform != "linux":
        parser.error("Use the reviewed Linux or WSL environment")
    if args.stage == "seed" and args.wing != "b06":
        parser.error("The registered seed gap is specific to B06")
    if (args.stage == "sign") != bool(args.bundle):
        parser.error("Supply the approved nominal saved-index exchange for the sign stage")
    if not 1 <= args.timeout <= 5400 or not re.fullmatch("[0-9a-f]{64}", args.model_sha256):
        parser.error("Provide a finite case-window deadline and the reviewed model digest")
    if os.environ.get("LD_PRELOAD") or os.environ.get("LD_AUDIT"):
        parser.error("Unset loader overrides before starting the reviewed Python")
    return parser, args


def main():
    parser, args = parse_args()

    def stop(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    os.umask(0o077)
    for name in MATH_ENV:
        os.environ[name] = "1"
    install_paths()
    try:
        result = run(args)
        compact = safe_json(result)
        destination = args.output / "compact.json"
        if args.arm is None:
            with destination.open("x", encoding="utf-8") as stream:
                stream.write(compact + "\n")
        else:
            from signed_admission import publish_checkpoint

            publish_checkpoint(args.output, result)
        print(compact)
    except (Exception, KeyboardInterrupt) as error:
        import traceback
        if getattr(args, "owns_output", False):
            failure = args.output / "failure.txt"
            if args.arm is None:
                failure.write_text(traceback.format_exc(), encoding="utf-8")
            else:
                from signed_admission import record_checkpoint_failure

                try:
                    record_checkpoint_failure(args.output, traceback.format_exc())
                except OSError as diagnostic_error:
                    parser.exit(2, f"Focused checkpoint stopped ({type(error).__name__}). "
                                f"The failure diagnostic could not be synced ({type(diagnostic_error).__name__}). "
                                "Retain the local private evidence.\n")
        parser.exit(2, f"Focused study stopped ({type(error).__name__}). Check the local private evidence.\n")


if __name__ == "__main__":
    main()
