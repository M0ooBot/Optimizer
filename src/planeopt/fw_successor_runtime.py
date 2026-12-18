"""Execute a frozen flying-wing routine plan inside the request supervisor."""

from collections import Counter
from hashlib import sha256
import json
from math import isfinite
import os
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from .fw_successor_runtime_evidence import WorkerEvents, encoded, put_evidence, read_evidence


STOCK_CONFIGURATION = "stock-direct-v1"
STOCK_AVL_SHA256 = "fcdbc8dae2f2881861d12cae176c438df3fc98b063b2a1bcce56b81906e4f52a"
VSM_ID = "low-speed.vsm"


def vsm_availability():
    """Identify the installed VSM source without running an operating point."""
    from .fw_successor_vsm import _solver_identity

    try:
        return _solver_identity(), None
    except (ImportError, OSError, RuntimeError) as error:
        return None, f"Pinned VSM unavailable: {error}"


def _positive(value):
    return type(value) in (float, int) and isfinite(value) and value > 0


def _diagnostics(mission, flow5_worker):
    from .fw_successor_flow import verify_worker

    gaps = dict(mission.get("diagnostic_gaps", {}))
    vsm = None
    if (point := mission.get("low_speed")) is not None and VSM_ID not in gaps:
        forward = next(row for row in mission["primary"]["placements"] if row["id"] == mission["forward"])
        if not _positive(point.get("speed_m_s")) or not point.get("source"):
            gaps[VSM_ID] = "Required diagnostic speed or source unavailable"
        elif not _positive(forward.get("mass_kg")) or forward.get("cg_xyz_m") is None:
            gaps[VSM_ID] = "Required mass or CG for the neutral bare-wing reference is unavailable"
        else:
            vsm, gap = vsm_availability()
            if gap:
                gaps[VSM_ID] = gap
    flow_digest = None
    if mission.get("flow5_geometry_qualified", False) and flow5_worker is not None:
        verify_worker(flow5_worker)
        if not os.access(flow5_worker, os.X_OK):
            raise ValueError("Qualified flow5 worker is not executable")
        flow_digest = sha256(flow5_worker.read_bytes()).hexdigest()
    return dict(vsm=vsm, flow5=flow_digest is not None, flow5_sha256=flow_digest, gaps=gaps)


def _allowances(roster, diagnostics, selected, aliases, memory_mib, *, policy=None, rechecked=()):
    from .fw_m5_schedule import MEMORY_MIB, case_memory
    from .fw_successor_flow import PHASES
    from .fw_successor_routine_plan import avl_case_limits
    from .fw_successor_vsm_work import ACTIVE_VSM_WORK

    limits = {}
    optional_bounds = {}
    for row in roster:
        key = row["id"]
        if key not in selected:
            continue
        limits[key] = avl_case_limits(row, alias=key in aliases)
        if policy is not None:
            bounds = policy.case_bounds(row, direct_recheck=key in rechecked, alias=key in aliases)
            optional_bounds[key] = bounds
            limits[key]["direct_points"] = bounds.get("direct_points", bounds["native_points"])
    by_case = {key: sum(values.values()) for key, values in limits.items()}
    reservations = {row["id"]: case_memory(row) for row in roster if row["id"] in selected
                    and not row["dispatch_gap"] and row["id"] not in aliases}
    vsm = ACTIVE_VSM_WORK.limits() if diagnostics["vsm"] else None
    if vsm:
        reservations[VSM_ID] = MEMORY_MIB["vsm"]
    flow5 = [name for name, phase, mode, _, _ in PHASES if diagnostics["flow5"]
             and f"flow5.{name}" not in diagnostics["gaps"] and any(
                 row["primary"] and row["phase"] == phase and row["mode"] == mode and row["id"] in selected
                 for row in roster)]
    reservations.update({f"flow5.{key}": MEMORY_MIB["flow5"] for key in flow5})
    if over := {key: mib for key, mib in reservations.items() if mib > memory_mib}:
        raise ValueError(f"Work cannot fit alone in {memory_mib} MiB: {over}")
    return dict(avl_points_by_case=by_case, avl_limits_by_case=limits,
                avl_points=sum(by_case.values()), avl_automatic_retries=0,
                vsm=vsm, flow5_phases=flow5, flow5_invocations=2 * len(flow5),
                flow5_operating_points=6 * len(flow5), memory_mib=memory_mib, math_threads=1,
                **({"optional_method_limits": optional_bounds} if policy is not None else {}))


class _Ledger:
    def __init__(self, journal, emit):
        self.journal = journal
        self.forward = emit
        self.events = []
        self.checkpoints = {}
        self.pending = {}

    def emit(self, event, **data):
        self.events.append(dict(event=event, **data))
        if self.forward:
            self.forward(event=event, **data)

    def drain(self):
        for raw in self.journal.drain():
            event = raw.pop("event")
            if event == "derivative_checkpoint":
                self.checkpoints[raw["case_id"]] = raw["saved"]
                self.pending.pop(raw["case_id"], None)
            elif event in ("avl_start", "avl_reaped"):
                if native := raw.pop("pending_native", None):
                    self.pending[raw["case_id"]] = (raw["operating_point"], native)
                raw["attempt_id"] = f"avl:{raw['pid']}:{raw['start_ticks']}"
                raw["work_id"] = raw["case_id"]
                if event == "avl_reaped":
                    raw["status"] = "returned" if raw.get("point_returned") else "unresolved"
                self.emit("native_started" if event == "avl_start" else "native_finished", **raw)
            elif event in ("native_started", "native_finished"):
                self.emit(event, **raw)
            elif event == "vsm_native":
                self.emit("vsm_progress", method="vsm", **raw)

    def account_group_cleanup(self):
        finished = {event["attempt_id"] for event in self.events if event["event"] == "native_finished"}
        missing = [event for event in self.events if event["event"] == "native_started"
                   and event["attempt_id"] not in finished]
        for start in missing:
            evidence = {key: start[key] for key in ("attempt_id", "case_id", "work_id", "method", "pid")}
            self.emit("native_finished", at=perf_counter(), status="cancelled", point_returned=False,
                      cleanup="process group reaped by request supervisor", **evidence)

    def recover_cruise(self, output, queued):
        """Recover completed sign pairs if the supervisor killed a worker before its batch returned."""
        from .fw_results_observation import observation_summary
        from .fw_successor_mission import fingerprint

        for key, descriptor in self.checkpoints.items():
            if key in queued["evidence"]:
                continue
            saved = json.loads(read_evidence(output, descriptor))
            batch = saved["batch"]
            row = batch["records"][key]
            row["state"] = json.loads(read_evidence(output, row["state"]))
            attempts = saved["attempts"]
            if key in self.pending:
                number, native = self.pending[key]
                attempts[str(number)] = dict(native=native)
                evidence = row["profile_derivatives"]
                sign = saved["pending_sign"]
                baseline = sign == "baseline"
                sample = evidence["baseline"] if baseline else evidence["signs"][sign]
                sample.update(native_calls=1, reason="Interrupted during native case")
                field = "profile_baseline_points" if baseline else "profile_signed_points"
                evidence["counts"][field] += 1
                for name in (field, "direct_evaluations", "native_invocations", "operating_points", "process_starts"):
                    row["counts"][name] += 1
                digest = fingerprint(evidence)
                for check in ("W6", "W12"):
                    row["checks"][check]["profile_derivatives_sha256"] = digest
            queued["batches"].append(observation_summary(batch))
            case = None if row["execution"] == "reused" else put_evidence(output, row)
            queued["evidence"][key] = dict(worker=saved["worker"], attempts=attempts, case=case, missing_native=[])
            queued["trace"][key].update(status="interrupted", stopped_at=perf_counter())


def _selection(roster, selected, prior):
    cases = {row["id"]: row for row in roster}
    if len(cases) != len(roster):
        raise ValueError("Routine roster has duplicate IDs")
    if selected is None:
        if prior is not None:
            raise ValueError("Routine prior requires a scoped recheck")
        return set(cases), set(), None
    if prior is None:
        raise ValueError("A scoped recheck requires a saved parent")
    chosen = set(selected)
    if not chosen or chosen - cases.keys():
        raise ValueError(f"Invalid routine recheck selection: {sorted(chosen - cases.keys())}")
    previous = prior["mission"]["records"]
    gaps = {key for key in chosen if cases[key]["dispatch_gap"]}
    direct = chosen - gaps
    if gaps:
        prerequisites = {cases[key]["seed"] for key in direct if cases[key]["mode"] != "full"}
        if any(cases[key]["phase"] == "roll" for key in direct):
            prerequisites.update(row["id"] for row in roster if row["w4_nominal"]
                                 or row["primary"] and row["phase"] == "launch")
            prerequisites.update(cases[key]["parent"] for key in direct if cases[key]["phase"] == "roll")
        if unexpected := gaps - prerequisites:
            raise ValueError(f"A declared gap cannot be directly rechecked: {sorted(unexpected)[0]}")
    changes_common = any(cases[key]["w4_nominal"] or cases[key]["primary"] and cases[key]["phase"] == "launch"
                         for key in direct)
    invalidated = {row["id"] for row in roster if row["id"] in previous and row["id"] not in chosen
                   and row["phase"] == "roll" and previous[row["id"]]["execution"] in ("dispatched", "estimate-only")
                   and (changes_common or row["parent"] in chosen)}
    invalidated.update(key for key, record in previous.items() if key not in chosen and (
        record["shared_from"] in chosen or (record.get("profile_derivatives") or {}).get("producer") in chosen
    ))
    retained = {key: record for key, record in previous.items() if key not in chosen | invalidated}
    return chosen, invalidated, dict(prior["mission"], records=retained)


def _restore_unchanged(mission, roster, base, chosen_batches, previous, candidates):
    from .fw_successor_mission import _common, _travel, full_day_guard
    from .fw_successor_reduction import roll_schedule

    if not candidates:
        return {}, set(), {}
    binding = base["identity_data"]
    records = dict(base["records"])
    for batch in chosen_batches:
        records.update(batch["records"])
    contexts = [mission["primary"], *mission.get("variations", ())]
    guards = full_day_guard(contexts, binding["day_stall"], binding["run_id"])
    pending = set(candidates)
    restored = {}
    for key in sorted(candidates):
        row = previous[key]
        producer = records.get(row["shared_from"])
        derivatives = row.get("profile_derivatives")
        if (producer and producer["execution"] == "dispatched"
                and row["observation_hashes"] == producer["observation_hashes"]
                and (derivatives is None or derivatives["producer"] == key
                     or derivatives == records.get(derivatives["producer"], {}).get("profile_derivatives"))):
            restored[key] = records[key] = row
            pending.remove(key)
    travel = _travel(mission)
    quantities = binding["quantities"]
    basis = _common(roster, records, quantities, travel, guards)
    newly_direct = {}
    if "roll" in binding.get("reduction", {}).get("switches", ()):
        band = quantities.get("pitch_trim_throw", {}).get("pitch_trim_band")
        target = quantities.get("helix_angle", {}).get("wingtip_helix_min")
        _, selected = roll_schedule(roster, records, travel, band, target, basis["diagnostic_roll_deg"], signed=True)
        newly_direct = {key: "Signed roll selection changed and now requires direct verification"
                        for key in pending & selected.keys() if previous[key]["execution"] == "estimate-only"}
    for key in sorted(pending.copy()):
        if key in newly_direct:
            continue
        row = previous[key]
        state = row["state"]
        parent = records.get(row.get("parent"))
        if (row["phase"] == "roll" and parent and
                state.get("parent_state_sha256") == parent["observation_hashes"]["full"] and
                state.get("diagnostic_common_roll_deg") == basis["diagnostic_roll_deg"] and
                state.get("authority_basis") == basis["scope"]):
            restored[key] = row
            pending.remove(key)
    return restored, pending, newly_direct


def run_routine(mission, roster, *, opening, design, catalog_dir, avl_command, flow5_worker=None,
                output, run_id, workers, cpu_slots, memory_mib, deadline=None, stopping=None,
                emit=None, options=None, selected=None, prior=None):
    """Run stock direct work and return request-local evidence for service publication."""
    from sys import platform

    if platform != "linux":
        raise RuntimeError("Routine native execution requires a Linux or WSL process supervisor")
    from .fw_m5_pool import RequestPool, memory_capacity_mib
    from .fw_m5_schedule import MEMORY_MIB, run_ready_queue
    from .fw_successor_mission import fingerprint, merge_mission_batches, run_mission
    from .fw_successor_routine_bindings import PROMOTED_CG_SCHEDULER, STATIC_SCHEDULER, require_scheduler
    from .fw_successor_routine_plan import _aliases
    from .fw_successor_runtime_worker import WorkContext, describe_state, init_worker, run_case, run_flow, run_sweep

    mission, roster = json.loads(encoded([mission, roster]))
    options = {**(options or {})}
    configuration = options.pop("configuration", STOCK_CONFIGURATION)
    scheduler = require_scheduler(options.pop("scheduler", STATIC_SCHEDULER), configuration=configuration)
    avl_sha256 = options.pop("avl_sha256", STOCK_AVL_SHA256)
    policy = None
    if configuration != STOCK_CONFIGURATION:
        from .fw_successor_optional import _optional_opening, optional_policy, optional_work_counts
        from .fw_successor_reduction import build_reduction

        policy = optional_policy(configuration)
        proposed_opening = _optional_opening(roster, mission, VSM_ID in opening, policy)
        proposed_aliases = _aliases(roster, proposed_opening)
        if list(opening) != [case for case in proposed_opening if case not in proposed_aliases]:
            raise ValueError("Routine opening differs from the optional plan")
    if options:
        raise ValueError("Unrecognized internal routine execution options")
    switches = policy.switches if policy is not None else ()
    if (any(type(value) is not int for value in (workers, cpu_slots, memory_mib)) or
            not 1 <= workers <= cpu_slots <= len(os.sched_getaffinity(0)) or memory_mib < 1):
        raise ValueError("Invalid routine worker, CPU or memory ceilings")
    if deadline is not None and not isfinite(deadline):
        raise ValueError("Routine deadline must be finite")
    if deadline is not None and perf_counter() >= deadline:
        raise TimeoutError("Routine deadline expired before native dispatch")
    avl = Path(avl_command).resolve()
    if not os.access(avl, os.X_OK) or sha256(avl.read_bytes()).hexdigest() != avl_sha256:
        raise ValueError("Installed AVL does not match the qualified stock-direct-v1 executable")
    flow_worker = Path(flow5_worker).resolve() if flow5_worker is not None else None
    work, invalidated, base = _selection(roster, selected, prior)
    starting_run = base["identity_data"]["run_id"] if base is not None else run_id
    if base is not None and base["identity_data"]["mission"] != fingerprint(mission):
        raise ValueError("Recheck mission differs from the saved parent")
    if base is not None:
        parent_binding = base["identity_data"]["solver"]
        parent_switches = base["identity_data"].get("reduction", {}).get("switches", [])
        if (parent_binding.get("routine_policy") != configuration
                or parent_binding.get("optional_policy") != (policy.binding() if policy is not None else None)
                or parent_switches != list(switches)):
            raise ValueError("Recheck policy differs from the saved parent")
    diagnostics = _diagnostics(mission, flow_worker)
    bound_diagnostics = base["identity_data"]["solver"]["native_diagnostics"] if base is not None else diagnostics
    host_total, host_available = memory_capacity_mib()
    budget = min(memory_mib, host_total)
    active_diagnostics = diagnostics if base is None else dict(diagnostics, vsm=None, flow5=False)
    aliases = _aliases([row for row in roster if row["id"] in work], opening)
    rechecked = work if selected is not None else frozenset()
    allowances = _allowances(roster, active_diagnostics, work, aliases, budget, policy=policy, rechecked=rechecked)
    allowances.update(workers=workers, cpu_slots=cpu_slots, host_total_mib=host_total,
                      initial_host_available_mib=host_available)
    points = [mission.get("cruise"), mission.get("fast"), mission.get("low_speed"), *mission["launch"]]
    speed = next((point["speed_m_s"] for point in points if point and _positive(point.get("speed_m_s"))), 0.)
    output = Path(output).resolve()
    output.mkdir(exist_ok=True)
    for name in ("objects", "worker-events", "workers"):
        (output / name).mkdir(exist_ok=name == "objects")
    journal = WorkerEvents(output / "worker-events")
    ledger = _Ledger(journal, emit)
    stop_reason = None

    def stop_requested():
        nonlocal stop_reason
        if stopping is not None and stopping():
            stop_reason = "Stopped on request before case evidence was complete"
        elif deadline is not None and perf_counter() >= deadline:
            stop_reason = "Work deadline expired before case evidence was complete"
        return stop_reason is not None

    worker_options = dict(output=output, design=Path(design).resolve(), catalog_dir=Path(catalog_dir).resolve(),
                          avl_command=str(avl), flow5_worker=flow_worker, chords=12, anchor_speed=speed,
                          mission_run_id=starting_run, configuration=configuration,
                          rechecked=rechecked, diagnostics=bound_diagnostics)
    if policy is not None:
        worker_options["optional_policy"] = policy.binding()
    with RequestPool(dict(case=run_case, sweep=run_sweep, flow=run_flow), init_worker,
                     (worker_options, mission, roster, journal, deadline), workers=workers,
                     cpu_slots=cpu_slots, memory_mib=budget, cutoff=deadline, work_dir=output) as pool:
        def submit_case(scope, existing, evidence, *, memory_mib):
            return pool.submit(tuple(scope), "case", scope, existing, evidence, switches, memory_mib=memory_mib)

        def submit_sweep():
            return pool.submit(VSM_ID, "sweep", memory_mib=MEMORY_MIB["vsm"])

        def submit_flow(phase, existing, evidence):
            return pool.submit(f"flow5.{phase}", "flow", phase, existing, evidence, memory_mib=MEMORY_MIB["flow5"])

        def settle_gap(key, existing):
            if existing is None:
                context = WorkContext(worker_options, mission, roster, journal, deadline)
                try:
                    result, paths, _ = context.case([key], None, {}, switches)
                    return result, paths
                finally:
                    context.evaluator.close()
            authority = existing["identity_data"]
            evaluator = SimpleNamespace(mission_bindings=authority["solver"], describe_state=describe_state)
            reduction = build_reduction(switches, mission, prior=existing) if policy is not None else None
            result = run_mission(mission, evaluator, roster=roster, scope=[key], prior=existing,
                                 quantities=authority["quantities"], run_id=starting_run, routine=True,
                                 reduction=reduction)
            descriptor = put_evidence(output, result["records"][key])
            return result, {key: dict(case=descriptor, worker=None, attempts={}, missing_native=[])}

        queued = run_ready_queue(
            mission, roster=roster, opening=opening, scope=work, prior=base, routine=True,
            submit_case=submit_case, submit_sweep=submit_sweep, submit_flow=submit_flow,
            workers=workers, memory_mib=budget, switches=switches, emit=ledger.emit, drain=ledger.drain,
            prioritize_cg=scheduler == PROMOTED_CG_SCHEDULER, earlier_cruise_parents=False,
            vsm_enabled=active_diagnostics["vsm"] is not None, flow_enabled=bool(allowances["flow5_phases"]),
            flow_phases=allowances["flow5_phases"], stopping=stop_requested, settle_gap=settle_gap,
            force_direct_cases=rechecked if policy is not None else (),
            recover_roll=policy.recover_roll if policy is not None else False,
        )
        if queued["stopped"]:
            pool.shutdown(cancel=True)
    ledger.drain()
    if queued["stopped"]:
        ledger.account_group_cleanup()
        ledger.recover_cruise(output, queued)
    invalidation_reasons = {}
    if base is not None:
        restored, invalidated, invalidation_reasons = _restore_unchanged(
            mission, roster, base, queued["batches"], prior["mission"]["records"], invalidated,
        )
        base["records"].update(restored)
    batches = ([base] if base is not None else []) + queued["batches"]
    if not batches:
        binding = {"routine_policy": configuration}
        reduction = None
        if policy is not None:
            binding.update(optional_policy=policy.binding(), native_diagnostics=bound_diagnostics)
            reduction = build_reduction(switches, mission)
        batches.append(run_mission(mission, object(), roster=roster, scope=[], routine=True, run_id=starting_run,
                                   quantities=mission["quantities"], bindings=binding, reduction=reduction))
    merged = merge_mission_batches(mission, batches, roster=roster, routine=True, require_complete=False)
    evidence = queued["evidence"]
    counts = _count_work(ledger.events, merged, evidence, allowances, partial=queued["stopped"])
    if policy is not None:
        counts.update(optional_work_counts(merged["records"], evidence, allowances["optional_method_limits"], policy))
    omitted = sorted(work - evidence.keys())
    if omitted and not queued["stopped"]:
        raise ValueError(f"Routine dispatch failed to account for declared work: {omitted}")
    omissions = {key: stop_reason for key in omitted}
    stale = {key: invalidation_reasons.get(key, "Dependent evidence invalidated by direct recheck")
             for key in sorted(invalidated)}
    omissions.update(stale)
    vsm, flow5 = _diagnostic_results(mission, queued, active_diagnostics, allowances, prior)
    if prior and flow5:
        stale.update({f"flow5.{phase}": value["reason"] for phase, value in flow5["selection"].items()
                      if value.get("invalidated_by")})
    return dict(status="partial" if queued["stopped"] else "completed", mission=merged, evidence=evidence,
                vsm=vsm, flow5=flow5, trace=dict(queue=queued["trace"], jobs=queued["jobs"], pool=pool.events,
                                               native_and_observations=ledger.events, peak_rss_bytes=pool.peak_rss_bytes,
                                               idle_peak_rss_bytes=pool.peak_idle_rss_bytes),
                observations=queued["observations"], counts=counts, allowances=allowances, omissions=omissions,
                invalidated=stale,
                bindings=dict(diagnostics=bound_diagnostics, configuration=configuration, avl_sha256=avl_sha256))


def _count_work(events, merged, evidence, allowances, *, partial):
    case_counts = Counter()
    captured = Counter()
    for key, entry in evidence.items():
        row = merged["records"][key]
        case_counts.update(row["counts"])
        operating = row["counts"].get("operating_points", 0)
        if (type(operating) is not int or not 0 <= operating <= allowances["avl_points_by_case"][key]
                or row["counts"].get("process_starts", 0) != operating
                or row["counts"].get("native_invocations", operating) != operating
                or len(entry["attempts"]) != operating):
            raise ValueError(f"Direct case exceeded the fresh-process allowance for {key}")
        if limits := allowances.get("avl_limits_by_case", {}).get(key):
            direct = operating
            derivatives = row.get("profile_derivatives") or {}
            charged = derivatives.get("counts", {}) if derivatives.get("producer") == key else {}
            if charged:
                baseline = derivatives["baseline"]["native_calls"]
                signs = [sample["native_calls"] for sample in derivatives["signs"].values()]
                if (any(type(n) is not int or n not in (0, 1) for n in [baseline, *signs])
                        or charged.get("profile_baseline_points") != baseline
                        or charged.get("profile_signed_points") != sum(signs)):
                    raise ValueError(f"Profile derivative charges differ from saved observations for {key}")
            for name in ("profile_baseline_points", "profile_signed_points"):
                calls = row["counts"].get(name, 0)
                if (type(calls) is not int or not 0 <= calls <= limits[name]
                        or calls != charged.get(name, 0)):
                    raise ValueError(f"{name} differs from saved evidence or allowance for {key}")
                direct -= calls
            if not 0 <= direct <= limits["direct_points"]:
                raise ValueError(f"Direct checks exceeded the separate allowance for {key}")
        for attempt in entry["attempts"].values():
            decks = attempt.get("native", {})
            if not {"commands.txt", "airplane.avl"} <= decks.keys():
                raise ValueError(f"Native attempt lacks bound command or lattice evidence for {key}")
            captured[key, decks["commands.txt"]["sha256"], decks["airplane.avl"]["sha256"]] += 1
    avl = [item for item in events if item.get("method") == "avl"]
    starts = [item for item in avl if item["event"] == "native_started"]
    ends = [item for item in avl if item["event"] == "native_finished"]
    ids = {item["attempt_id"] for item in starts}
    by_case = Counter(event["case_id"] for event in starts)
    if any(count > allowances["avl_points_by_case"].get(key, 0) for key, count in by_case.items()):
        raise ValueError("AVL work exceeded the per-case native allowance")
    if (len(ids) != len(starts) or Counter(item["attempt_id"] for item in ends) != Counter(ids)
            or not partial and len(starts) != case_counts.get("process_starts", 0)):
        raise ValueError("AVL work ledger differs from fresh native process starts and cleanup")
    dispatched = Counter((event["case_id"], event["command_sha256"], event["lattice_sha256"])
                         for event in starts if event["case_id"] in evidence)
    if dispatched != captured:
        raise ValueError("AVL process trace differs from captured command and lattice evidence")
    return dict(avl=dict(case_counts, native_attempts_started=len(starts), native_attempts_reaped=len(ends)),
                vsm=dict(native_invocations=max((event["count"] for event in events if event["event"] == "vsm_progress"),
                                                 default=0)),
                flow5=dict(process_starts=sum(event["event"] == "native_started" and event.get("method") == "flow5"
                                               for event in events)),
                logical_cases_accounted=len(evidence),
                logical_cases_reused=sum(event["event"] == "native_reused" for event in events))


def _diagnostic_results(mission, queued, diagnostics, allowances, prior):
    if prior is not None:
        flow5 = prior.get("flow5")
        if flow5 and flow5.get("enabled"):
            records = prior["mission"]["records"]
            outcomes = {key: row for batch in queued["batches"] for key, row in batch["records"].items()}
            changed = {key for key, row in outcomes.items()
                       if row.get("observation_hashes") != records.get(key, {}).get("observation_hashes")}
            selections = dict(flow5["selection"])
            comparisons = dict(flow5["comparisons"])
            for phase, value in selections.items():
                if affected := changed.intersection(value["considered_cases"]):
                    if f"flow5.{phase}" in diagnostics["gaps"]:
                        continue
                    selections[phase] = dict(value, status="unresolved", selected=None, eligible=[], ties=[],
                                             invalidated_by=sorted(affected),
                                             reason="Powered recheck changed inputs to the saved comparison selection")
                    comparisons.pop(phase, None)
            flow5 = dict(flow5, selection=selections, comparisons=comparisons)
        return prior.get("vsm"), flow5
    vsm = queued["vsm"]
    if vsm is None and mission.get("low_speed") is not None:
        gap = diagnostics["gaps"].get(VSM_ID, "Stopped before VSM evidence was complete")
        vsm = dict(status="unresolved", reason=gap)
    elif vsm and vsm["status"] in ("unresolved", "operating_support_gap") and "reason" not in vsm:
        supported = vsm["counts"]["supported_states"]
        attempted = vsm["counts"]["attempted_states"]
        vsm["reason"] = f"Bare neutral VSM supports {supported} of {attempted} attempted angles"
    if vsm and vsm.get("counts", {}).get("native_calls", 0) > (allowances["vsm"] or {}).get("native_invocations", 0):
        raise ValueError("VSM exceeded its native invocation allowance")
    flow = queued["flow5"]
    if flow["counts"]["native_invocations"] > allowances["flow5_invocations"]:
        raise ValueError("Flow5 exceeded its native invocation allowance")
    for phase, selection in flow["selection"].items():
        key = f"flow5.{phase}"
        if key in diagnostics["gaps"]:
            selection["reason"] = diagnostics["gaps"][key]
        elif selection["status"] == "absent":
            continue
        elif not diagnostics["flow5"]:
            selection["reason"] = ("Qualified flow5 worker unavailable" if mission.get("flow5_geometry_qualified")
                                   else "No qualified flow5 contour translation matches the bound geometry")
        elif selection["status"] == "unresolved":
            selection["reason"] = "No directly supported powered case with complete matched drag evidence"
        elif phase not in flow["comparisons"] and selection["status"] == "selected":
            selection["reason"] = "Stopped before flow5 evidence was complete"
    return vsm, flow
