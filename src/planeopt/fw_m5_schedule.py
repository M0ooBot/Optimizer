"""Dependency-driven dispatch for the experimental full mission request."""

from concurrent.futures import FIRST_COMPLETED, wait
from time import perf_counter
from types import SimpleNamespace

from .fw_successor_flow import PHASES, run_flow5, select_flow5
from .fw_successor_mission import (
    _common, _state_key, _travel, build_roster, full_day_guard, run_mission,
)
from .fw_successor_reduction import build_reduction, estimate_roll, roll_schedule


# The twelve-panel stock AVL process reaches 1.16 GiB RSS before Python overhead.
MEMORY_MIB = dict(static=64, off=1792, powered=1792, roll=1792, vsm=1536, flow5=384)


def case_memory(row, *, reused=False):
    mode = row["mode"]
    return 64 if reused or row["dispatch_gap"] else MEMORY_MIB.get(mode, MEMORY_MIB["powered"])


def _grid_endpoints(grid):
    def position(row):
        cg = row["condition"]["cg_xyz_m"]
        return cg[0] if cg is not None else None

    valid = [row for row in grid if position(row) is not None]
    if len(valid) < 2:
        return [row["id"] for row in grid[:1] + grid[-1:]] if len(grid) > 1 else [row["id"] for row in grid]
    ordered = sorted(valid, key=position)
    return [ordered[0]["id"], ordered[-1]["id"]]


def _priority(row, endpoints, forward):
    phase, mode = row["phase"], row["mode"]
    if row["dispatch_gap"] or phase == "static":
        return 9
    if row["primary"]:
        if phase == "cruise" and mode == "off":
            return 0 if row["condition"]["placement"] == forward else 1
        if phase == "launch":
            return {"off": 2, "full": 4, "steady": 5, "level": 6}[mode]
        if endpoints and row["id"] == endpoints[-1]:
            return 3
        if phase == "grid":
            return 8
        if phase == "roll":
            return 10
        return 7
    return 11 if row["w4_nominal"] else 12


def dispatch_key(priority, phase, ready_at, cg_streak, *, prioritize_cg=False, cruise_parent=False):
    """Protect opening work and alternate boosted work with the oldest waiting phase."""
    if not prioritize_cg or priority <= 4:
        return priority, 0.
    if phase == "launch" and priority <= 6:
        return 4.125, priority
    if cruise_parent:
        return 4.375, ready_at
    if phase in ("cruise", "grid"):
        return 4.5, priority
    if cg_streak >= 3 and phase is not None:
        return 4.25, ready_at
    return priority, 0.

def _observation(grid, cruise, records):
    def grid_outcome(key):
        row = records.get(key)
        if row is None:
            return dict(status="pending")
        return dict(status=row["state"]["status"], execution=row["execution"],
                    W2=row["checks"].get("W2"), reason=row["state"].get("gap"))

    def cruise_outcome(key):
        row = records.get(key)
        if row is None:
            return dict(status="pending")
        results = {}
        reasons = {}
        for check in ("W6", "W12"):
            evidence = row["checks"].get(check, {})
            results[check] = evidence.get("assessment", "unresolved")
            if results[check] == "unresolved":
                reasons[check] = evidence.get("reason") or row["state"].get("gap") or "No direct assessment"
        if reasons:
            results["reasons"] = reasons
        return results

    return dict(grid={row["id"]: grid_outcome(row["id"]) for row in grid},
                cruise={row["id"]: cruise_outcome(row["id"]) for row in cruise})


def cruise_parent_ids(roster):
    cruise = {row["id"] for row in roster if row["phase"] == "cruise" and not row["dispatch_gap"]}
    return {row["seed"] for row in roster if row["id"] in cruise and row["mode"] != "off" and row["seed"] in cruise}


def routine_producer_order(roster, opening):
    """When both are pending, let cruise produce the trim and derivatives for a grid alias."""
    priority = {key: index for index, key in enumerate(opening)}
    return sorted(roster, key=lambda row: (row["phase"] != "cruise", priority.get(row["id"], len(opening))))


def run_ready_queue(mission, *, submit_case, submit_sweep, submit_flow, workers, memory_mib,
                    switches, emit, drain, flow_enabled=True, verify_alias=None, immediate_alias=True,
                    prioritize_cg=False, earlier_cruise_parents=False, roster=None, opening=(), scope=None,
                    prior=None, routine=False, vsm_enabled=True, stopping=None, flow_phases=None,
                    settle_gap=None, force_direct_cases=(), recover_roll=False):
    """Use bounded submission and consume completed batches before dispatching dependants."""
    if workers < 1 or memory_mib < 1:
        raise ValueError("Worker and memory budgets must be positive")
    if set(switches) - {"powered", "roll"}:
        raise ValueError("The M5 ready queue requires direct variation and grid coverage")
    roster = build_roster(mission) if roster is None else roster
    case_ids = {row["id"] for row in roster}
    scoped = case_ids if scope is None else set(scope)
    opening_priority = {key: index - len(opening) for index, key in enumerate(opening)}
    sweep_id = "low-speed.vsm" if routine else "vsm"
    phases = {row["id"]: row["phase"] for row in roster}
    if earlier_cruise_parents and not prioritize_cg:
        raise ValueError("Earlier cruise dispatch requires the promoted CG scheduler")
    cruise_parents = cruise_parent_ids(roster) if earlier_cruise_parents else set()
    grid = [row for row in roster if row["phase"] == "grid"]
    cruise = [row for row in roster if row["phase"] == "cruise"]
    endpoints = _grid_endpoints(grid)
    aft_grid = endpoints[-1] if endpoints else None
    common_parents = {row["id"] for row in roster if row["w4_nominal"]
                      or row["primary"] and row["phase"] == "launch"}
    roll_rows = [row for row in roster if row["phase"] == "roll"]
    experimental_roll = None
    if routine and "roll" in switches and prior is None:
        from .fw_successor_optional import RollEstimateStream

        experimental_roll = RollEstimateStream(roll_rows)
    roll_recovery_rank = {}
    roll_groups = {row["id"]: (row["condition"]["speed_m_s"], row["sign"], row["edge"])
                   for row in roll_rows if not row["dispatch_gap"]} if recover_roll else {}
    roll_parents_by_speed = {}
    for row in roll_rows:
        roll_parents_by_speed.setdefault(row["condition"]["speed_m_s"], set()).add(row["parent"])
    flow_candidates = {phase: tuple(row["id"] for row in roster if row["primary"]
                                    and row["phase"] == kind and row["mode"] == mode)
                       for phase, kind, mode, _, _ in PHASES}
    records = dict(prior["records"]) if prior is not None else {}
    if scoped - case_ids or scoped & records.keys():
        raise ValueError("Ready queue scope contains an unknown or already observed case")
    evidence, batches, jobs, observations = {}, [], [], {}
    flow_parts, nodes, in_flight, trace = {}, {}, {}, {}
    local_case_events, aliases = [], {}
    active_memory = 0
    cg_streak = 0
    previous_roll = None
    vsm = None

    def add(key, kind, dependencies, priority, cost):
        nodes[key] = (kind, frozenset(dependencies), priority, cost)
        trace[key] = dict(kind=kind, dependencies=sorted(dependencies), priority=priority, memory_mib=cost)

    producers = {}
    ordered_roster = routine_producer_order(roster, opening) if routine else roster
    for row in ordered_roster:
        key = row["id"]
        if key not in scoped:
            continue
        dependencies = set()
        reused = False
        if not row["dispatch_gap"]:
            full_direct = routine and row["mode"] == "full" and (
                "powered" not in switches or key in force_direct_cases
            )
            if row["seed"] and not full_direct:
                dependencies.add(row["seed"])
            if row["phase"] == "roll":
                dependencies.update(common_parents)
            else:
                producer = producers.setdefault(_state_key(row, routine=routine), key)
                if producer != key:
                    dependencies.add(producer)
                    # A grid trim alone does not provide the cruise perturbation pairs.
                    reused = row["phase"] != "cruise" or phases[producer] == "cruise"
                    # Cruise checks may depend on installed inertia and reserve energy.
                    # The other phases assess shared state using declared inputs alone.
                    if immediate_alias and (routine or row["phase"] != "cruise"):
                        aliases[key] = producer
                        dependencies = {producer}
        kind = "alias" if key in aliases else "gap" if routine and row["dispatch_gap"] and settle_gap else "case"
        add(key, kind, dependencies,
            opening_priority.get(key, _priority(row, endpoints, mission["forward"])),
            0 if kind in ("alias", "gap") else case_memory(row, reused=reused))
        if earlier_cruise_parents:
            trace[key]["cruise_parent"] = key in cruise_parents
    if vsm_enabled and mission.get("low_speed") is not None:
        add(sweep_id, "sweep", (), opening_priority.get(sweep_id, 2), MEMORY_MIB["vsm"])
    for phase, candidates in flow_candidates.items():
        if flow_enabled and candidates and (flow_phases is None or phase in flow_phases):
            add(f"flow5.{phase}", "flow", candidates, 20, MEMORY_MIB["flow5"])
    pending = dict(nodes)
    settled = set(records)
    stopped = False

    def prior_evidence():
        authority = batches[0] if batches else prior
        if authority is None:
            return None
        return dict(identity=authority["identity"], identity_data=authority["identity_data"],
                    records=dict(records))

    def milestone(name, source_ids, *, provisional=False, **data):
        if name not in observations:
            event = dict(event="observation", observation_id=name, milestone=name, source_ids=source_ids,
                         provisional=provisional, at=perf_counter(), data=data)
            observations[name] = event
            emit(**event)

    def publish_observations(completed_key):
        nonlocal previous_roll, roll_recovery_rank
        for name, required in (
            ("provisional_cg_stability", endpoints),
            ("preliminary_cg_stability", [row["id"] for row in [*grid, *cruise]]),
        ):
            if required and name not in observations and records.keys() >= set(required):
                if routine:
                    label = "provisional_cg" if name == "provisional_cg_stability" else "complete_cg"
                    source_ids = [row["id"] for row in [*grid, *cruise] if row["id"] in records]
                    milestone(label, source_ids, provisional=label == "provisional_cg", **_observation(grid, cruise, records))
                    continue
                event = dict(event=name, at=perf_counter(), **_observation(grid, cruise, records))
                observations[name] = event
                emit(**event)
        refresh_recovery = recover_roll and (completed_key is None or completed_key in roll_groups)
        if ((routine and experimental_roll is None and not recover_roll) or not roll_rows
                or (completed_key not in common_parents and not refresh_recovery)):
            return
        identity = prior_evidence()["identity_data"]
        quantities = identity["quantities"]
        travel = _travel(mission)
        guards = full_day_guard([mission["primary"], *mission.get("variations", ())],
                                identity["day_stall"], identity["run_id"])
        common = _common(roster, records, quantities, travel, guards)
        basis = (common["diagnostic_roll_deg"], common["scope"])
        cap, authority = basis
        band = quantities.get("pitch_trim_throw", {}).get("pitch_trim_band")
        target = quantities.get("helix_angle", {}).get("wingtip_helix_min")
        estimate_options = {"recover": True} if recover_roll else {}
        estimates = {
            row["id"]: estimate_roll(row, records[row["parent"]]["state"], travel, band, target, cap,
                                     **estimate_options)
            for row in roll_rows if row["parent"] in records
        }
        if not estimates:
            return
        ready_roll = [row for row in roll_rows if roll_parents_by_speed[row["condition"]["speed_m_s"]]
                      <= records.keys()]
        _, candidates = roll_schedule(ready_roll, records, travel, band, target, cap,
                                      signed=routine, recover=recover_roll,
                                      authority=authority) if "roll" in switches else ({}, {})
        if recover_roll:
            roll_recovery_rank = {key: rank for rank, key in enumerate(candidates)}
            if experimental_roll is None:
                return
        if experimental_roll is not None:
            experimental_roll.update(records=records, estimates=estimates, direct=candidates, common_deg=cap,
                                     authority=authority, at=perf_counter(), emit=emit)
            return
        if previous_roll == (basis, estimates, candidates):
            return
        if previous_roll is not None:
            prior_basis, prior_estimates, prior_candidates = previous_roll
            stale = [key for key in prior_estimates
                     if prior_basis != basis or prior_estimates[key] != estimates.get(key)]
            displaced = [key for key in prior_candidates if key not in candidates]
            if stale or displaced:
                emit(event="provisional_roll_invalidated", at=perf_counter(), case_ids=stale,
                     displaced_candidates=displaced, previous_common_deg=prior_basis[0], common_deg=cap)
        previous_roll = (basis, estimates, candidates)
        emit(event="provisional_roll", at=perf_counter(), common_deg=cap, authority=authority,
             status="provisional", estimates=estimates, direct_candidates=list(candidates))

    def record_case(key, batch, paths):
        if set(batch["records"]) != {key} or set(paths) != {key} or key in records:
            raise ValueError(f"Unexpected or duplicate ready queue case result for {key}")
        if batches and batch["identity"] != batches[0]["identity"]:
            raise ValueError(f"Ready queue case result uses different bindings for {key}")
        batches.append(batch)
        records.update(batch["records"])
        evidence.update(paths)
        settled.add(key)
        if routine:
            row = records[key]
            if row["execution"] == "reused":
                emit(event="native_reused", at=perf_counter(), case_id=key, work_id=row["shared_from"],
                     source_id=row["shared_from"], source_operating_point=row["state"].get("state_id"))
            final_estimate = None
            if experimental_roll is not None and row["phase"] == "roll":
                if row["execution"] == "estimate-only":
                    final_estimate = experimental_roll.final_observation(key)
                else:
                    experimental_roll.retract(key, reason="Direct roll evidence superseded a provisional estimate",
                                              at=perf_counter(), emit=emit, finalize=True)
            from .fw_successor_routine_report import derivative_gap

            gap = derivative_gap(row)
            emit(event="case_accounted", at=perf_counter(), case_id=key, phase=row["phase"],
                 status=row["state"]["status"], execution=row["execution"], counts=row["counts"],
                 reason=row["state"].get("gap") or gap, **({"support": "unresolved"} if gap else {}),
                 **({"estimate_observation_id": final_estimate} if final_estimate is not None else {}),
                 **({"observation_sha256": row["observation_hashes"]["full"]}
                    if experimental_roll is not None and row["phase"] == "launch" else {}))
            state = row["state"]
            scalars = {name: state[name] for name in ("lift_n", "elevator_deg", "thrust_n", "climb_rate_m_s")
                       if name in state}
            if state.get("loads") and (state.get("aero_status", state["status"]) == "supported"):
                milestone("aerodynamic", [key], **scalars)
            if row["phase"] == "launch" and state["status"] == "supported":
                milestone("launch", [key], **scalars)

    def forward_alias(key):
        started = perf_counter()
        producer = aliases[key]
        # With a prior grid result the cruise worker owns the signs but shares the trim.
        trim_id = records[producer]["shared_from"] or producer
        source = records[trim_id]
        local_prior = dict(prior_evidence(), records={trim_id: source, producer: records[producer]})
        if source["execution"] != "dispatched":
            raise ValueError(f"Exact alias has no dispatched source: {key}")
        if verify_alias is not None:
            # Let the verifier reject empty current evidence. Never replace it with an older copy.
            paths = evidence if trim_id in evidence else (prior or {}).get("evidence", {})
            if trim_id not in paths:
                raise ValueError(f"Missing source artifacts for exact alias verification: {trim_id}")
            verify_alias(source, paths[trim_id])
        binding = local_prior["identity_data"]
        evaluator = SimpleNamespace(mission_bindings=binding["solver"])
        reduction = build_reduction(
            switches, mission, prior=local_prior,
            previous_roll_common_deg=binding.get("reduction", {}).get("previous_roll_common_deg"),
        ) if switches else None
        batch = run_mission(mission, evaluator, scope=[key], prior=local_prior, quantities=binding["quantities"],
                            day_stall=binding["day_stall"], run_id=binding["run_id"], reduction=reduction,
                            roster=roster if routine else None, routine=routine,
                            inertia=(lambda condition: condition.get("inertia_kg_m2")) if routine else None)
        row = batch["records"][key]
        if row["execution"] != "reused" or row["shared_from"] != trim_id or row["counts"]:
            raise ValueError(f"Exact alias did not reuse its source: {key}")
        record_case(key, batch, {key: dict(worker=None, case=None, attempts={}, missing_native=[])})
        del pending[key]
        completed = perf_counter()
        trace[key].update(ready_at=started, completed_at=completed, status="settled",
                          shared_from=trim_id, interval_source="coordinator publication")
        state = row["state"]
        event = dict(event="case", at=completed, started=started, writes_s=0., case_id=key, phase=row["phase"],
                     worker=None, status=state["status"], execution="reused", counts={},
                     method="bound exact observation",
                     values={name: state[name] for name in ("lift_n", "elevator_deg", "thrust_n",
                                                            "electrical_power_w", "climb_rate_m_s") if name in state})
        local_case_events.append(event)
        emit(**event)
        publish_observations(key)

    aliases_by_producer = {}
    for key, producer in aliases.items():
        aliases_by_producer.setdefault(producer, []).append(key)
    if recover_roll and prior is not None:
        publish_observations(None)
    while pending or in_flight:
        settled_before = len(settled)
        if stopping is not None and stopping():
            stopped = True
        ready = [] if stopped else [(key, *job) for key, job in pending.items() if job[1] <= settled]
        for key, _, _, _, _ in ready:
            trace[key].setdefault("ready_at", perf_counter())
        if not prioritize_cg:
            ready.sort(key=lambda job: (job[3], roll_recovery_rank.get(job[0], 0)))
        active_roll_groups = {roll_groups[key] for key in in_flight.values() if key in roll_groups}
        while ready:
            if stopping is not None and stopping():
                stopped = True
                break
            if prioritize_cg:
                ready.sort(key=lambda job: dispatch_key(job[3], phases.get(job[0]), trace[job[0]]["ready_at"],
                                                       cg_streak, prioritize_cg=True,
                                                       cruise_parent=earlier_cruise_parents and job[0] in cruise_parents)
                           + (roll_recovery_rank.get(job[0], 0),))
            key, kind, _, priority, cost = ready.pop(0)
            roll_group = roll_groups.get(key)
            if roll_group in active_roll_groups:
                continue
            if kind == "gap":
                if prior_evidence() is None and in_flight:
                    continue
                began = perf_counter()
                batch, paths = settle_gap(key, prior_evidence())
                record_case(key, batch, paths)
                del pending[key]
                trace[key].update(completed_at=perf_counter(), started_at=began, status="settled",
                                  interval_source="coordinator declaration")
                publish_observations(key)
                continue
            if kind == "flow":
                phase = key.removeprefix("flow5.")
                if select_flow5(prior_evidence(), mission=mission, roster=roster)[phase]["selected"] is None:
                    trace[key].update(completed_at=perf_counter(), status="unsupported")
                    del pending[key]
                    settled.add(key)
                    if routine:
                        emit(event="case_accounted", at=perf_counter(), case_id=key, phase="flow5",
                             status="unresolved", outcome="no-eligible-direct-point")
                    continue
            if cost > memory_mib:
                trace[key]["status"] = "cannot-fit-alone"
                emit(event="work_cannot_fit", at=perf_counter(), case_id=key,
                     required_mib=cost, budget_mib=memory_mib)
                raise ValueError(f"{key} cannot fit alone: {cost} MiB requested, {memory_mib} MiB available")
            if len(in_flight) >= workers or active_memory + cost > memory_mib:
                trace[key].setdefault("first_contention_at", perf_counter())
                continue
            submitted = perf_counter()
            try:
                if kind == "case":
                    future = submit_case([key], prior_evidence(), dict(evidence), memory_mib=cost)
                elif kind == "sweep":
                    future = submit_sweep()
                else:
                    future = submit_flow(phase, prior_evidence(), dict(evidence))
            except TimeoutError:
                if not (routine and stopping is not None and stopping()):
                    raise
                stopped = True
                break
            if routine:
                emit(event="case_dispatched", at=submitted, case_id=key, phase=phases.get(key, kind))
            trace[key]["submitted_at"] = submitted
            if prioritize_cg and priority > 4:
                cg_streak = cg_streak + 1 if phases.get(key) in ("cruise", "grid") else 0
            in_flight[future] = key
            if roll_group is not None:
                active_roll_groups.add(roll_group)
            active_memory += cost
            del pending[key]

        if not in_flight:
            if stopped:
                break
            if pending and len(settled) > settled_before:
                continue
            if pending:
                raise RuntimeError(f"Unresolved ready-queue dependencies: {list(pending)}")
            break
        completed, _ = wait(in_flight, timeout=0. if stopped else .2, return_when=FIRST_COMPLETED)
        drain()
        # Preserve roster order when results become visible in the same poll.
        for future in [future for future in in_flight if future in completed]:
            key = in_flight.pop(future)
            kind, _, _, cost = nodes[key]
            active_memory -= cost
            try:
                value = future.result()
            except (RuntimeError, TimeoutError) as error:
                timed_out = isinstance(error, TimeoutError) or "NativeCutoff:" in str(error)
                if not (routine and timed_out and stopping is not None and stopping()):
                    raise
                stopped = True
                trace[key].update(status="stopped", stopped_at=perf_counter())
                continue
            received = perf_counter()
            trace[key].update(completed_at=received, status="settled")
            if kind == "case":
                batch, paths, job = value
                record_case(key, batch, paths)
                jobs.append(dict(job, wave="ready", submitted=trace[key]["submitted_at"], received=received))
                trace[key].update(started_at=job["started"], worker_finished_at=job["finished"])
                publish_observations(key)
                for alias in aliases_by_producer.get(key, ()):
                    forward_alias(alias)
            elif kind == "sweep":
                vsm = value
                trace[key].update(started_at=vsm["started"], worker_finished_at=vsm["finished"])
                if routine:
                    emit(event="case_accounted", at=received, case_id=key, phase="vsm",
                         status=vsm["status"], execution="dispatched", counts=vsm["counts"])
                    if vsm["counts"].get("supported_states", 0):
                        milestone("low_speed", [key], counts=vsm["counts"])
            else:
                flow_parts[key.removeprefix("flow5.")] = value
                if routine:
                    item = value["comparisons"][key.removeprefix("flow5.")]
                    emit(event="case_accounted", at=received, case_id=key, phase="flow5",
                         status=item["status"], execution="dispatched", counts=item["counts"])
            settled.add(key)
        if stopped:
            break

    drain()
    if stopped and experimental_roll is not None:
        experimental_roll.retract_unfinished(at=perf_counter(), emit=emit)
    final_evidence = prior_evidence() or dict(identity=None, records={})
    flow = run_flow5(final_evidence, prepared=None, worker=None, output=None, enabled=False, mission=mission,
                     roster=roster)
    flow["enabled"] = flow_enabled
    for phase, part in sorted(flow_parts.items()):
        if (part["selection"] != {phase: flow["selection"][phase]}
                or part["mission_identity"] != flow["mission_identity"]
                or set(part["comparisons"]) != {phase}):
            raise ValueError(f"Flow5 result disagrees with settled mission evidence for {phase}")
        flow["comparisons"].update(part["comparisons"])
        if "worker_sha256" in part:
            flow["worker_sha256"] = part["worker_sha256"]
        for name, count in part["counts"].items():
            flow["counts"][name] += count
    return dict(batches=batches, evidence=evidence, jobs=jobs, vsm=vsm, flow5=flow,
                trace=trace, observations=observations, local_case_events=local_case_events,
                **({"stopped": stopped} if routine else {}))
