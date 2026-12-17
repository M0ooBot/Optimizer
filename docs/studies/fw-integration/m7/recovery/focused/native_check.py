"""Run registered public recovery scopes through the bound routine case worker."""

import argparse
from collections import Counter
from contextlib import ExitStack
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
COORDINATOR_MIB = 384
MAX_TOTAL_MIB = 12288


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


def invoke_cases(plan, scope, policy, kwargs, output, seconds, lease_live):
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
    options.update(output=output, chords=12, mission_run_id="focused-" + uuid4().hex, rechecked=frozenset())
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

        with RequestPool({"case": run_case}, init_worker, (options, mission, roster, journal, deadline),
                         workers=1, cpu_slots=1, memory_mib=budget, cutoff=deadline, work_dir=output) as pool:
            def submit(scope, prior, evidence, *, memory_mib):
                if stopping():
                    raise TimeoutError("Focused dispatch stopped before case admission")
                return pool.submit(tuple(scope), "case", scope, prior, evidence, switches, memory_mib=memory_mib)

            queued = run_ready_queue(
                mission, roster=roster, opening=plan.preview["opening"], scope=scope, routine=True,
                submit_case=submit, submit_sweep=unavailable_diagnostic, submit_flow=unavailable_diagnostic,
                workers=1, memory_mib=budget, switches=switches, emit=ledger.emit, drain=ledger.drain,
                vsm_enabled=False, flow_enabled=False, stopping=stopping, settle_gap=settle_gap,
                recover_roll=bool(policy and policy.recover_roll),
            )
            if queued["stopped"]:
                pool.shutdown(cancel=True)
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


def run(args):
    from fw_m7_faults import require_reservation
    from fw_m7_workflow import stage_b06, stage_b19
    from planeopt import fingerprint
    from planeopt.fw_m5_pool import memory_capacity_mib
    from planeopt.fw_successor_mission import fingerprint as identity
    from planeopt.fw_successor_routine_bindings import (
        RoutineServerSettings, check_binaries, model_bindings, native_bindings, require_configuration,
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
    require(bool(affinity) and affinity <= set(range(8)), "Apply the authorized CPU mask 0–7")
    reservation = require_reservation(args.reservation, args.reservation_owner, args.git)
    private_root(args.output)
    args.owns_output = True
    tempfile.tempdir = str(args.output)
    host_total, available = memory_capacity_mib()
    memory = min(host_total, available, MAX_TOTAL_MIB)
    require(memory >= 1792 + COORDINATOR_MIB, "Current memory cannot admit one case and coordinator")
    budget = memory - COORDINATOR_MIB

    request, preview = read_seals(args.git, args.wing)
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
        direct = plan_routine(bound, args.wing, declaration=declaration, workers=1, memory_mib=budget,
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
        write(args.output / "binding.json", dict(request=request, native=native, models=models, model=args.model_sha256,
                                                snapshot=snapshot_hashes, mission_sha256=mission_sha,
                                                affinity=sorted(affinity), memory_mib=memory, coordinator_pid=os.getpid(),
                                                input_hashes=bound.hashes, reservation=json.loads(reservation[2])))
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
        write(args.output / "scope.json", dict(requested=sorted(requested), cases=sorted(scope),
                                              dependencies={arm: sorted(value - requested) for arm, value in scopes.items()},
                                              ceilings={arm: {row["case_id"]: row["max_native_invocations"]
                                                              for row in plan.preview["cases"] if row["case_id"] in scope}
                                                        for arm, (plan, _) in plans.items()}))
        if not args.execute:
            return dict(schema="fw-m7-focused-plan-v1", wing=args.wing, stage=args.stage,
                        requested=sorted(requested), scope=sorted(scope), mission_sha256=mission_sha)

        summaries = {}
        for arm, (plan, policy) in plans.items():
            require(require_reservation(args.reservation, args.reservation_owner, args.git) == reservation
                    and not poller.poll(0), "Reservation changed during focused preflight")
            require(memory_capacity_mib()[1] >= 1792 + COORDINATOR_MIB,
                    "Host memory ran below safe single-case admission")
            require(shutil.disk_usage(args.output).free >= MIN_FREE_BYTES,
                    "Private evidence storage ran below the admission reserve")
            check_source()
            fingerprint.require_unchanged_package()
            check_binaries(native)
            require(_snapshot_hashes(snapshot) == snapshot_hashes, "Frozen inputs changed before dispatch")
            diagnostics = diagnostics_for_worker(plan, native)
            require(require_reservation(args.reservation, args.reservation_owner, args.git) == reservation
                    and not poller.poll(0), "Reservation changed after focused preflight")
            output = args.output / arm
            output.mkdir()
            result = invoke_cases(
                plan, scope, policy, dict(design=local, catalog_dir=catalog, avl_command=native["avl"]["path"],
                                          configuration=arm, budget=budget, diagnostics=diagnostics),
                output, args.timeout, lambda: not poller.poll(0),
            )
            require(require_reservation(args.reservation, args.reservation_owner, args.git) == reservation,
                    "Reservation changed before focused evidence was closed")
            check_source()
            fingerprint.require_unchanged_package()
            check_binaries(native)
            require(_snapshot_hashes(snapshot) == snapshot_hashes and model_bindings() == models,
                    "Frozen inputs or model bindings changed during dispatch")
            arm_binding = _configuration(arm, config, native, models, policy)
            write(output / "measurement.json", dict(binding=arm_binding, starts_bound=result.allowance["avl_points"],
                                                   counts=result.work, peak_rss_bytes=result.peak_rss_bytes,
                                                   coordinator_rss_bytes=result.coordinator_rss_bytes,
                                                   wall_s=result.wall_s))
            summaries[arm] = project(plan, result, requested, arm_binding)
            (output / "projection.json").write_text(safe_json(summaries[arm]) + "\n", encoding="utf-8")

    return dict(schema="fw-m7-focused-check-v1", wing=args.wing, stage=args.stage, mission_sha256=mission_sha,
                scope="focused_bound_avl_cases", requested=sorted(requested), arms=summaries,
                comparisons=[compare(summaries[left], summaries[right]) for left, right in
                             [(ARMS[0], ARMS[1]), *((ARMS[1], arm) for arm in ARMS[2:])]])


def diagnostics_for_worker(plan, native):
    from planeopt.fw_successor_runtime import _diagnostics

    flow = native["flow5"]
    return _diagnostics(plan.mission, Path(flow["worker"]["path"])) if flow else _diagnostics(plan.mission, None)


def main():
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
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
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
    def stop(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    os.umask(0o077)
    for name in MATH_ENV:
        os.environ[name] = "1"
    install_paths()
    try:
        compact = safe_json(run(args))
        with (args.output / "compact.json").open("x", encoding="utf-8") as stream:
            stream.write(compact + "\n")
        print(compact)
    except (Exception, KeyboardInterrupt) as error:
        import traceback
        if getattr(args, "owns_output", False):
            (args.output / "failure.txt").write_text(traceback.format_exc(), encoding="utf-8")
        parser.exit(2, f"Focused study stopped ({type(error).__name__}). Check the local private evidence.\n")


if __name__ == "__main__":
    main()
