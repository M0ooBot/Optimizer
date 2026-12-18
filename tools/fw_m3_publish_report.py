"""Create case, timing and interpretation reports from completed M3 records."""

from collections import Counter, defaultdict
import csv

from tools.fw_m3_publish_archive import read_json, write_json


def state_fields(row):
    state = row["state"]
    profile = state.get("profile") or {}
    coverage = profile.get("coverage", {})
    budget = profile.get("drag_budget", {})
    power = state.get("power") or {}
    available = state.get("available_power") or {}
    attempted = state.get("attempted_power") or {}
    probes = state.get("attempts", ())
    aerodynamic = state
    if row["phase"] == "roll" and state.get("required_roll_deg") is not None and probes:
        aerodynamic = min(probes, key=lambda probe: abs(probe["aileron_deg"]-state["required_roll_deg"]))
    coefficients = aerodynamic.get("avl", {}).get("stability", {}).get("coefficients", {})
    condition = row["condition"]
    checks = row["checks"]
    fields = dict(
        id=row["id"], phase=row["phase"], mode=row["mode"], day=condition["day"],
        mass_case=condition["mass_case"], placement=condition["placement"], mass_kg=condition["mass_kg"],
        cg_xyz_m=condition["cg_xyz_m"], speed_m_s=condition["speed_m_s"], execution=row["execution"],
        shared_from=row["shared_from"], status=state.get("status"), aero_status=state.get("aero_status"),
        gap=state.get("gap"), attempts=len(state.get("attempts", [])),
        allowance=0 if row["phase"] == "static" else 9 if row["phase"] == "roll" else 12,
        exhausted="exhausted" in (state.get("gap") or "").lower(),
        supported_strips=coverage.get("supported_strips"), total_strips=coverage.get("total_strips"),
        supported_area_fraction=coverage.get("area_fraction"), missing_strip_ids=coverage.get("missing_strip_ids"),
        known_profile_drag_n=budget.get("known_profile_drag_n"), profile_drag_n=budget.get("profile_drag_n"),
        induced_drag_n=budget.get("trefftz_induced_drag_n"), total_drag_n=budget.get("total_drag_n"),
        drag_budget_gaps=budget.get("reasons"), CDff=(aerodynamic.get("loads") or {}).get("totals", {})
        .get("coefficients", {}).get("CDff"), CLa=coefficients.get("CLa"), Cma=coefficients.get("Cma"),
        Cld02=coefficients.get("Cld02"), normal_residual_n=state.get("normal_residual_n"),
        pitch_residual_nm=state.get("pitch_residual_nm"), axial_excess_n=state.get("axial_excess_n"),
        electrical_violations=power.get("violations"),
        electrical_limit_margins=power.get("margins"), electrical_limiting_constraints=power.get("limiting_constraints"),
        chemical_power_w=power.get("chemical_power_w"), propeller_table=power.get("propeller_table"),
        attempted_electrical_violations=attempted.get("violations"), available_thrust_n=available.get("thrust_n"),
        pack_current_a=power.get("pack_current_a"), pack_voltage_v=power.get("pack_voltage_v"),
        motor_current_a=power.get("motor_current_a"), propeller_rpm=power.get("rpm"),
        climb_target_m_s=condition.get("climb_target_m_s"), parent=row.get("parent"), sign=row.get("sign"),
        pitch_band_edge=row.get("edge"), observation_sha256=row["observation_hashes"]["full"],
        stall_eligibility=(row.get("stall_eligibility") or {}).get("status"), elapsed_s=row["elapsed_s"],
    )
    for name in ("state_id", "alpha_deg", "elevator_deg", "aileron_deg", "gamma_deg", "lift_n",
                 "force_body_n", "modeled_force_body_n", "moment_body_nm", "thrust_body_n",
                 "thrust_moment_body_nm", "thrust_n", "electrical_power_w", "throttle", "thrust_to_weight",
                 "climb_rate_m_s", "helix", "pitch_deg", "roll_residual", "required_roll_deg",
                 "available_roll_range_deg", "travel_margin_deg", "assessment", "authority_gap"):
        fields[name] = state.get(name, aerodynamic.get(name))
    for name in ("W2", "W3", "W6", "W11", "W12", "static", "climb"):
        for key in ("assessment", "conditional", "value", "worst_margin", "best_margin", "margin", "reason"):
            fields[f"{name}_{key}"] = checks.get(name, {}).get(key)
    for name in ("direct_evaluations", "native_invocations", "operating_points", "trim_iterations",
                 "process_starts", "retries", "electrical_solves", "native_s"):
        fields[name] = row["counts"].get(name, 0)
    return fields


def csv_rows(path, rows):
    import json

    with path.open("w", encoding="utf-8", newline="") as stream:
        if rows:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(
                {key: json.dumps(value, separators=(",", ":")) if isinstance(value, (list, dict)) else value
                 for key, value in row.items()} for row in rows
            )


def timing_report(result, client, events, provenance):
    origin = result["server_started"]
    submit = client["submitted_monotonic"]
    jobs = result["jobs"]
    cases = {event["case_id"]: event for event in events if event["event"] == "case"}
    workers = defaultdict(list)
    for job in jobs:
        workers[job["worker"]].append((job["started"], job["finished"]))
    sweep = result["vsm"]
    sweep_done = None
    if sweep:
        sweep_done = sweep["finished"] + sweep["writes_s"]
        workers[sweep["worker"]].append((sweep["started"], sweep_done))

    def delay(event):
        return event["received_s"] - (event["at"] - submit)

    def first(matcher):
        return next((event["received_s"] for event in events if matcher(event)), None)

    critical = {}
    for name, interval in sorted(result["scope_intervals"].items(), key=lambda item: item[1]["started_s"]):
        start = origin + interval["started_s"]
        end = origin + interval["finished_s"]
        members = [job for job in jobs if start <= job["started"] <= job["finished"] <= end]
        if not members:
            raise ValueError(f"No worker jobs for observed wave {name}")
        last = max(members, key=lambda job: job["finished"])
        earlier = [(a, b) for a, b in workers[last["worker"]] if b <= last["started"]]
        demand = sum(max(0., b-max(start, a)) for a, b in earlier)
        critical[name] = dict(
            start_s=start-submit, finish_s=end-submit, wall_s=end-start, gate_worker=last["worker"],
            gate_cases=last["scope"], gate_queue_and_preparation_s=last["started"]-start,
            gate_same_worker_prior_jobs_s=demand,
            gate_job_s=last["finished"]-last["started"], gate_collect_s=end-last["finished"],
            gate_reduction_s=last["reduction_s"],
            gate_case_s=sum(cases[key]["at"]-cases[key]["started"] for key in last["scope"]),
            gate_evidence_write_worker_s=sum(cases[key]["writes_s"] for key in last["scope"]),
            batch_count=len(members),
        )
    latest_wave = max(interval["finish_s"] for interval in critical.values())
    vsm_event = next((event for event in events if event["event"] == "vsm"), None)
    publication = events[-1]["publication_s"]
    occupancy = {worker: sum(end-start for start, end in intervals) for worker, intervals in workers.items()}
    preparation = {event["worker"]: {"wall_s": event["elapsed_s"], "ready_s": event["at"]-submit,
                                    "received_s": event["received_s"], "affinity": event["affinity"]}
                   for event in events if event["event"] == "worker-prepared"}
    receipts = dict(geometry=first(lambda e: e["event"] == "geometry"), first_case=client["first_case_s"],
                    first_aerodynamic=client["first_aerodynamic_s"],
                    first_supported_aerodynamic=first(
                        lambda e: e["event"] == "case" and e["status"] == "supported"
                        and e["values"].get("lift_n") is not None),
                    first_cruise=first(lambda e: e.get("phase") == "cruise"),
                    first_launch=first(lambda e: e.get("phase") == "launch"),
                    first_vsm=vsm_event["received_s"] if vsm_event else None, complete=client["receipt_s"])
    return dict(
        receipts_s=receipts, startup_s=client["startup_s"], lock_wait_s=client["lock_wait_s"],
        server_accept_s=origin-submit, geometry_construction_upper_s=next(
            e["at"]-origin for e in events if e["event"] == "geometry"),
        worker_preparation=preparation, serial_waves=critical,
        case_phase_intervals=result["phase_intervals"], wave_order=list(critical),
        available_cpus=provenance.get("affinity"), math_library_threads=provenance.get("threads"),
        occupied_worker_s=occupancy, available_worker_s=client["receipt_s"]*provenance["workers"],
        max_case_receipt_delay_s=max(map(delay, cases.values())),
        vsm_work_s=(sweep["finished"]-sweep["started"] if sweep else None),
        vsm_evidence_write_s=sweep["writes_s"] if sweep else None,
        vsm_job_s=sweep_done-sweep["started"] if sweep else None,
        vsm_tail_after_direct_waves_s=max(0., sweep_done-submit-latest_wave) if sweep else 0.,
        cleanup_s=result["cleanup_s"], verification_s=result["verification_s"],
        partition_s=result["partition_s"], mission_reduction_s=result["mission_result"]["reduction_s"],
        publication_s=publication,
        post_direct_wave_to_receipt_s=client["receipt_s"]-latest_wave,
        resources=client["resources"], before_load=provenance["before_load"], after_load=client["after_load"],
    )


def historical_rows(primary, sensitivity, history):
    historical = history["launch"]
    modes = {"steady-cap": "steady", "steady-level": "level"}
    old_sources = [("primary", old, primary) for old in historical["primary"]["cases"]]
    if sensitivity:
        old_sources.append(("plus9", historical["sensitivity"]["level"], sensitivity))
    comparisons = []
    roll = []
    for arm, old, current in old_sources:
        mode = modes.get(old["mode"], old["mode"])
        row = next((row for row in current if row["phase"] == "launch" and row["day"] == "warm"
                    and row["mass_case"] == "expected" and row["speed_m_s"] == old["speed_ms"]
                    and row["mode"] == mode), None)
        if row is None:
            continue
        pairs = {
            "alpha_deg": (old["alpha_deg"], row["alpha_deg"]),
            "pitch_deg": (old["pitch_deg"], row["elevator_deg"]),
            "thrust_n": (old["thrust_n"], row["thrust_n"]),
            "path_deg": (old["path_deg"], row["gamma_deg"]),
            "axial_n": (old["axial_error_n"], row["axial_excess_n"]),
            "profile_drag_n": (old["profile_drag_n"], row["profile_drag_n"]),
        }
        comparisons.append(dict(
            arm=arm, historical_id=old["state_id"], direct_id=row["id"],
            historical_status=old["status"], direct_status=row["status"],
            historical_coverage=old["coverage"], direct_coverage=[row["supported_strips"], row["total_strips"]],
            **{f"{prefix}_{key}": value for key, (before, after) in pairs.items()
               for prefix, value in (("historical", before), ("direct", after),
                                     ("delta", None if before is None or after is None else after-before))},
        ))
        for sample in old["local_roll"]:
            setting = sample["setting"]
            check = sample.get("result") or {}
            direct = next((item for item in current if item["parent"] == row["id"]
                           and item["sign"] == (1 if setting[2] > 0 else -1)
                           and item["pitch_band_edge"] == {0: "nominal", -2: "low", 2: "high"}[setting[0]]), None)
            if direct is not None:
                roll.append(dict(
                    arm=arm, historical_parent=old["state_id"], direct_id=direct["id"],
                    helix=setting[2], band_offset_deg=setting[0], historical_available=sample["available"],
                    historical_roll_deg=check.get("required_roll_deg"), direct_roll_deg=direct["required_roll_deg"],
                    historical_margin_deg=check.get("travel_margin_deg"), direct_margin_deg=direct["travel_margin_deg"],
                    historical_residual=check.get("roll_residual"), direct_residual=direct["roll_residual"],
                    direct_assessment=direct["assessment"], direct_gap=direct["gap"] or direct["authority_gap"],
                ))
    return comparisons, roll


def number(value):
    return "—" if value is None else f"{value:.4g}" if isinstance(value, (int, float)) else str(value)


def table(columns, rows):
    return ["| " + " | ".join(columns) + " |", "| " + " | ".join(("---",)*len(columns)) + " |",
            *("| " + " | ".join(number(value).replace("|", r"\|") for value in row) + " |" for row in rows)]


def report_run(label, result, client, events, provenance, target):
    report = result["mission_result"]["report"]
    records = result["mission_result"]["records"]
    rows = [state_fields(row) for _, row in sorted(records.items())]
    timing = timing_report(result, client, events, provenance)
    csv_rows(target / (label + "-cases.csv"), rows)
    write_json(target / (label + "-timing.json"), timing)
    output = dict(schema="fw-m3-mission-release-v1", identity=result["mission_result"]["identity"],
                  requirements=report, case_counts=result["counts"], flow5_candidates=result["flow5_candidates"],
                  phases=result["mission_result"]["phases"], selected_case_ids=result["scope"],
                  omitted_case_ids=result["mission_result"]["omitted"],
                  exhausted_case_ids=[row["id"] for row in rows if row["exhausted"]],
                  execution_counts=dict(Counter(row["execution"] for row in rows)),
                  status_counts=dict(Counter(row["status"] for row in rows)),
                  vsm=result["vsm"])
    output["solver"] = result["mission_result"]["identity_data"]["solver"]
    write_json(target / (label + "-mission.json"), output)
    return rows, output, timing


def control_comparison(primary, sensitivity):
    reference = {row["id"]: row for row in primary}
    columns = ("status", "supported_strips", "total_strips", "alpha_deg", "elevator_deg", "thrust_n",
               "electrical_power_w", "axial_excess_n", "required_roll_deg", "roll_residual",
               "travel_margin_deg", "assessment", "authority_gap")
    output = []
    for after in sensitivity:
        before = reference[after["id"]]
        row = dict(id=after["id"])
        for key in columns:
            a, b = before[key], after[key]
            row["primary_" + key] = a
            row["plus9_" + key] = b
            row["delta_" + key] = b-a if type(a) in (int, float) and type(b) in (int, float) else None
        output.append(row)
    return output


def render(target, runs, history):
    derived = {label: report_run(label, *data, target) for label, data in runs.items()}
    primary = derived["expanded-cold"]
    sensitivity = derived.get("sensitivity-plus9")
    comparisons, roll = historical_rows(primary[0], sensitivity[0] if sensitivity else [], history)
    csv_rows(target / "historical-launch-comparison.csv", comparisons)
    csv_rows(target / "historical-roll-comparison.csv", roll)
    if sensitivity:
        csv_rows(target / "plus9-comparison.csv", control_comparison(primary[0], sensitivity[0]))
    lines = ["# M3 expanded direct results", "",
             "The reference uses uncut B19, stock AVL 3.52, 12 chordwise panels, and the primary −7° to +8° section lookup. "
             "The timing covers this direct development workload and the guarded bare neutral VSM sweep. "
             "Full-routine timing and flow5 checks remain for later milestones.", "",
             "## Numerical support and model limits", "",
             "The native decks and captured loads support numerical replay, force and moment closure and signed roll checks. "
             "The separate fresh-state parity and mesh evidence check repeatability and numerical sensitivity. "
             "The historical launch comparison also uses AVL and NeuralFoil. It varies hinge and lookup details and gives a cross-check within the shared model family.", "",
             "At the 15° path cap, a supported steady state gives 8 sin(15°) = 2.071 m/s at 8 m/s, "
             "or 10 sin(15°) = 2.588 m/s at 10 m/s. The physical prediction is that the modeled aircraft can balance forces "
             "and pitch moment at that prescribed speed and path within installed thrust and electrical limits. "
             "Maximum climb rate and aircraft flight performance remain unverified. Held-path full-thrust axial excess is a separate observation.", "",
             "The M2 clean MH45 comparison met the 15% drag target at six of ten cruise points. All four misses underpredicted section drag. "
             "Keep that uncertainty on drag-dependent power, endurance and climb feasibility. All 380 matched rows are required for total drag. "
             "The loads omit propeller slipstream, propeller torque, and profile and installation drag moments. "
             "Bare neutral VSM lost complete operating support above 6° in M2. Fixed-speed direct dispatch proceeds while W7 stays open. "
             "Stall, release, the cutout and full-aircraft authority remain unverified.", "",
             "## Geometry and installation", ""]
    installation = primary[1]["requirements"]["installation"]
    lines += table(("Item", "Bound value"), (
        ("Motor XYZ (m)", installation["motor_xyz_m"]),
        ("Thrust application XYZ (m)", installation["thrust_point_xyz_m"]),
        ("Thrust axis", installation["thrust_axis"]),
        ("Disc center XYZ (m)", installation["disc_center_xyz_m"]),
        ("Disc diameter (m)", installation["disc_diameter_m"]),
        ("Interference", installation["interference"]), ("Required cutout", installation["required_cutout"]),
        ("Required post-cut disc clearance (m)", installation["final_disc_clearance_m"]),
    ))
    lines += ["", "Both geometry and mass model use the uncut airframe. Keep W9 open until the final CAD clearance check. "
              "The case tables record the bound day, mass, battery placement and actual CG.", ""]
    lines += ["## Warm expected launch", ""]
    lines += table(("Speed (m/s)", "Mode", "Support", "Profile strips", "Pitch (°)", "Thrust (N)",
                    "Electrical power (W)", "Axial excess or residual (N)", "Climb rate (m/s)", "Climb margin (m/s)"), (
        (row["speed_m_s"], row["mode"], row["status"],
         f"{row['supported_strips']}/{row['total_strips']}" if row["total_strips"] is not None else None,
         row["elevator_deg"], row["thrust_n"], row["electrical_power_w"], row["axial_excess_n"],
         row["climb_rate_m_s"], row["climb_margin"])
        for row in sorted(primary[0], key=lambda row: (row["speed_m_s"] or 0, row["mode"]))
        if row["phase"] == "launch" and row["day"] == "warm" and row["mass_case"] == "expected"))
    lines += ["", "The electrical power shown for held full thrust describes the installed operating point. "
              "When strips are missing, the axial excess remains open. A level attempt with unresolved balance "
              "does not supply accepted electrical demand.", ""]
    for label, (rows, summary, timing) in derived.items():
        request = "requests/" + label
        lines += [f"## {label}", "",
                  f"[Case table]({label}-cases.csv) · [Mission assessment and scope]({label}-mission.json) · "
                  f"[Timing ledger]({label}-timing.json) · [Request hashes]({request}/release.json)", "",
                  f"Completed {len(rows)} case records with {len(summary['omitted_case_ids'])} roster omissions "
                  f"and {len(summary['exhausted_case_ids'])} observed bounded exhaustions. "
                  "The scope ledger lists every selected and omitted ID. Declared gaps count as recorded cases. "
                  "The 12-state longitudinal and nine-state roll allowances apply per dispatched case. "
                  "Static thrust consumes zero AVL states.", ""]
        lines += table(("Phase", "Cases", "Dispatches", "Reuse", "Unresolved", "AVL points", "Starts", "Internal iterations",
                        "Retries", "Evidence writes worker-s", "Phase span s"), (
            (name, phase["cases"], phase["dispatched"], phase["reused"], phase["unresolved"],
             phase["counts"].get("operating_points", 0), phase["counts"].get("process_starts", 0),
             phase["counts"].get("trim_iterations", 0), phase["counts"].get("retries", 0),
             timing["case_phase_intervals"][name]["artifact_write_worker_s"],
             timing["case_phase_intervals"][name]["last_finished_s"]-
             timing["case_phase_intervals"][name]["first_started_s"])
            for name, phase in summary["phases"].items()))
        lines += ["", "Phase spans between first and last worker observations can overlap. "
                  "Worker-seconds include simultaneous work. These elapsed observations establish no warm-pair speedup.", ""]
        lines += table(("Wave", "Elapsed s", "Gating worker", "Queue and prep s", "Gating job s", "Collect s", "Gating cases"), (
            (name, wave["wall_s"], wave["gate_worker"], wave["gate_queue_and_preparation_s"], wave["gate_job_s"],
             wave["gate_collect_s"], ", ".join(wave["gate_cases"]))
            for name, wave in timing["serial_waves"].items()))
        receipts = timing["receipts_s"]
        occupancy = sum(timing["occupied_worker_s"].values()) / timing["available_worker_s"]
        rss = timing["resources"]["peak_sampled_tree_rss_bytes"]/1024**2
        lines += ["", f"Server startup {number(timing['startup_s'])} s and lock wait {number(timing['lock_wait_s'])} s. "
                  f"The client received geometry at {number(receipts['geometry'])} s and its first aerodynamic value "
                  f"at {number(receipts['first_aerodynamic'])} s. The first supported aerodynamic value arrived "
                  f"at {number(receipts['first_supported_aerodynamic'])} s. Final receipt was at {number(receipts['complete'])} s. "
                  f"The direct benchmark observed {occupancy:.1%} worker job occupancy across the request and a sampled "
                  f"process-tree peak of {rss:.1f} MiB. The ledger gives actual affinity, CPU utilization, "
                  "memory pressure, worker readiness and client receipt delays. Phase-resolved peak memory was not recorded.", "",
                  f"After the final direct wave, {number(timing['post_direct_wave_to_receipt_s'])} s elapsed to receipt. "
                  f"Recorded reduction took {number(timing['mission_reduction_s'])} s, verification "
                  f"{number(timing['verification_s'])} s, evidence partitioning {number(timing['partition_s'])} s, "
                  f"cleanup {number(timing['cleanup_s'])} s and result publication {number(timing['publication_s'])} s. "
                  "Queue and preparation include preceding jobs on the same worker, isolated in the timing ledger.", ""]
        vsm = summary["vsm"]
        if vsm:
            lines += ["The VSM work overlaps direct tasks and its measured tail is in the timing ledger.", ""]
        else:
            lines += ["This request omitted VSM.", ""]
        if label == "expanded-cold":
            lines += [f"First aerodynamic observation {'missed' if receipts['first_aerodynamic'] > 60 else 'met'} "
                      "the 60 s target. The 300 s routine ceiling provides context for the expanded direct receipt. "
                      "The exhaustive grid and roll waves are individually timed, and this campaign omits the full routine roster.", ""]
            if vsm:
                count = vsm["counts"]
                lines += [f"Bare neutral VSM returned {vsm['status']} from {count['requested_states']} requested angles, "
                          f"{count['refinements']} refinements, {count['native_calls']} native solves and "
                          f"{count['retries']} retries. {count['supported_states']} states had operating support. "
                          "The active allowance reserves 104 native solves across at most 13 angles. "
                          "The retained VSM events record local and wing-peak support gaps.", ""]
        m = summary["requirements"]
        lines += table(("Requirement", "Assessment", "Governing"), (
            (key, check["assessment"], check.get("governing_case", check.get("governing_direct_setting")))
            for key, check in m["requirements"].items()))
        w4 = m["requirements"]["W4"]
        lines += ["", f"Provisional mechanical roll travel from aerodynamic trims {number(w4['diagnostic_roll_deg'])}° "
                  f"with governing surface {number(w4['governing_surface'])} and edge {number(w4['governing_edge'])}. "
                  "The mission ledger lists every contributing state, missing pitch prerequisite and blocked day. "
                  "A full-day result requires qualified same-run W7 samples at low, expected and high mass.", ""]
        if label == "expanded-cold":
            lines += ["Expected-mass launch roll rows cover the warm day only. The low- and high-mass full-thrust and "
                      "steady launch rows are explicit gaps.", ""]
        lines += table(("M4 input", "Governing eligible case", "Selection metric", "Value"), (
            (kind, (entry["selected"] or {}).get("case_id"), entry["metric"], (entry["selected"] or {}).get("value"))
            for kind, entry in summary["flow5_candidates"].items()))
        lines += [""]
        if label == "sensitivity-plus9":
            lines += ["This isolated control changes the polar window and retrims the 8 m/s warm expected level case and six roll settings. "
                      "Its scope omits the low- and high-mass launch rows. Provisional travel comes only from the scoped records. "
                      "Signed travel margins may therefore change "
                      "with the available common-travel evidence as well as the polar lookup. "
                      "[Matched cases and numerical deltas](plus9-comparison.csv)", ""]
    lines += ["## Archived launch comparison", "",
              "The historical reference uses the inboard-rib hinge, a separate polar grid and 190 symmetric profile entries for "
              "380 native strip-force rows. The M3 reference uses the straight-hinge policy and all 380 entries. "
              "The tables compare numerical observations by speed, mode, lookup arm, roll sign and pitch band. "
              "Blank drag and axial values identify incomplete coverage. Local aerodynamic roll evidence from an incomplete "
              "level parent carries no supported powered authority.", "",
              "[Launch trim and coverage comparison](historical-launch-comparison.csv) · "
              "[Signed roll comparison](historical-roll-comparison.csv) · [Archived replay](../history.md)", "",
              "## Offline replay and raw retrieval", "",
              "Keep every file in a request directory together. Replay uses the hash-verified frozen Python code "
              "and a project Python environment. The initial installation of project libraries can require internet access. "
              "Evidence replay starts no native solver.", "",
              "```sh",
              "python -m tools.fw_m3_publish replay docs/studies/fw-integration/m3/expanded/requests/expanded-cold",
              "python -m tools.fw_m3_publish extract docs/studies/fw-integration/m3/expanded/requests/expanded-cold CASE_ID /tmp/m3-case",
              "```", "",
              "Use an exact case ID from the table. Extraction resolves reused rows to their source case and saves every indexed "
              "native attempt, intermediate state and digest. Original request file digests and transformed blob digests are "
              "listed in each release manifest. Native solver artifact bytes retain their original identities.", ""]
    (target / "expanded-results.md").write_text("\n".join(lines), encoding="utf-8")
