"""Synthetic controls for offline signed-roll classification, admission and cleanup."""

from hashlib import sha256
import json
from math import copysign
import os

import pytest

from audit_signed import (
    audit_settings, bind_observation, check_raw_probe, classify_roll, derive_scope, json_fingerprint,
    native_ledger, sparse_observation, verify_cleanup_receipt, verify_input_snapshot, verify_physical_travel,
    verify_worker_binding, worker_native_records,
)
from native_check import ARMS, read_seals
from signed_admission import GiB, MiB, record_pool_exit, require_case_space, signed_storage_budget


GIT = os.environ.get("FW_FOCUSED_TEST_GIT", "git")


def parent(key, mode, speed, *, supported=True):
    parent_state = dict(
        status="supported" if supported else "unresolved", elevator_deg=18., normal_residual_n=0.,
        pitch_residual_nm=0., reference_dimensions=dict(span_m=2., area_m2=1.),
        loads=dict(totals=dict(lift_n=9., coefficients=dict(CLtot=.5))),
    )
    return dict(id=key, phase="launch", mode=mode, state=parent_state, condition={"speed_m_s": speed},
                observation_hashes={"full": "a" * 64})


def signed_case(upstream, sign, edge):
    speed = upstream["condition"]["speed_m_s"]
    direction = "plus" if sign == 1 else "minus"
    key = f'{upstream["id"]}.roll.{direction}.{edge}'
    offset = {"low": -2., "nominal": 0., "high": 2.}[edge]
    supported = upstream["state"]["status"] == "supported"
    condition = dict(speed_m_s=speed, atmosphere=dict(density_kg_m3=1.25), pitch_setting=edge,
                     pitch_offset_deg=offset, signed_helix_target=sign * .07)
    state = dict(
        status="supported", assessment="fail" if supported else "unresolved", parent_supported=supported,
        parent_state_sha256=upstream["observation_hashes"]["full"], diagnostic_common_roll_deg=0.,
        authority_basis="diagnostic", pitch_deg=18. + offset, band_offset_deg=offset, helix=sign * .07,
        sign=sign, target_cl=.5, parent_lift_n=9., available_roll_range_deg=[0., 0.],
    )
    moment_scale = .5 * condition["atmosphere"]["density_kg_m3"] * speed**2 * 2
    moment = -copysign(.07, sign)
    state.update(travel_margin_deg=-7., endpoint_residuals=[moment, moment], attempts=[dict(
        state_id=123, status="supported", elevator_deg=18. + offset, aileron_deg=0., alpha_deg=0.,
        loads=dict(totals=dict(lift_n=9., moment_body_about_cg_nm=[moment * moment_scale, 0., 0.],
                               coefficients={"pb/2V": sign * .07, "CLtot": .5})),
        avl=dict(stability=dict(coefficients={"Cld02": .01})),
    )])
    return dict(id=key, parent=upstream["id"], phase="roll", sign=sign, edge=edge, condition=condition,
                execution="dispatched", state=state, counts=dict(process_starts=1, direct_evaluations=1),
                observation_hashes={"full": "b" * 64})


@pytest.mark.parametrize("sign", [-1, 1])
def test_supported_native_failure_can_lack_parent_authority(sign):
    upstream = parent("initial.steady", "steady", 8., supported=False)
    case = signed_case(upstream, sign, "high")
    assert case["state"]["assessment"] == "unresolved"
    assert classify_roll(case, 1) == ("native_probe", "native_balance_failure", None)
    case["state"]["endpoint_residuals"][0] *= -1
    with pytest.raises(ValueError, match="invalid_native_balance_failure"):
        classify_roll(case, 1)


def test_analytical_stop_and_unavailable_travel_have_different_bases():
    stop = dict(execution="dispatched", state=dict(status="supported", assessment="unresolved",
                available_roll_range_deg=[.2851, -.2851], travel_margin_deg=-.5702, attempts=[]))
    assert classify_roll(stop, 0) == ("analytical_stop", "empty_interval", None)
    with pytest.raises(ValueError, match="empty_interval_used_native"):
        classify_roll(stop, 1)
    unavailable = dict(execution="dispatched", state=dict(status="unresolved", assessment="unresolved",
                       gap="Signed travel, model band, helix target or common command unavailable"))
    assert classify_roll(unavailable, 0) == ("unprobed", "unresolved", "travel_inputs")


def full_matrix():
    records, requested, native, groups = {}, [], {}, []
    for speed, role in ((8., "initial"), (10., "established")):
        for sign in (-1, 1):
            qualified = []
            unavailable = []
            for mode in ("off", "level", "full", "steady"):
                upstream = parent(f"{role}.{mode}", mode, speed, supported=mode != "steady")
                records[upstream["id"]] = upstream
                for edge in ("low", "nominal", "high"):
                    row = signed_case(upstream, sign, edge)
                    key = row["id"]
                    records[key], native[key] = row, {123: {"point_returned": True}}
                    requested.append(key)
                    if mode == "steady":
                        unavailable.append(key)
                    else:
                        qualified.append(dict(case_id=key, parent=upstream["id"], pitch_setting=edge,
                                              margin_deg=-7., assessment="fail"))
            qualified.sort(key=lambda row: row["case_id"])
            groups.append(dict(speed_m_s=speed, sign=sign, governing=qualified[0], ties=qualified,
                               unavailable_case_ids=unavailable, coverage="partial"))
    common = dict(diagnostic_roll_deg=0., scope="diagnostic")
    report = dict(requested_settings=48, tested_settings=48, signed_governors=groups,
                  governing_direct_setting=[requested[0], -7.])
    return records, requested, native, common, report


def test_reconstructs_both_signs_and_keeps_diagnostic_and_authority_ties():
    fixture = full_matrix()
    rows, groups = audit_settings(*fixture)
    assert len(groups) == 12
    assert {group["sign"] for group in groups} == {-1, 1}
    assert all(len(group["diagnostic_ties"]) == 4 and len(group["qualified_ties"]) == 3 for group in groups)
    assert sum(row["outcome"] == "native_balance_failure" for row in rows.values()) == 48
    assert sum(row["assessment"] == "unresolved" for row in rows.values()) == 12

    fixture[-1]["signed_governors"][0]["governing"] = fixture[-1]["signed_governors"][0]["ties"][1]
    with pytest.raises(ValueError, match="reported_signed_governor"):
        audit_settings(*fixture)


def test_sign_reversal_is_caught_inside_supported_native_probe():
    fixture = full_matrix()
    row = fixture[0][fixture[1][0]]
    row["state"]["attempts"][0]["loads"]["totals"]["coefficients"]["pb/2V"] *= -1
    with pytest.raises(ValueError, match="native_signed_rate"):
        audit_settings(*fixture)


def test_journal_operating_point_can_be_cumulative_while_case_count_is_bounded():
    common = dict(attempt_id="avl:100:21", method="avl", case_id="off.roll.minus.low", pid=100, start_ticks=21,
                  worker_pid=1, operating_point=123, command_sha256="a" * 64, lattice_sha256="b" * 64)
    start = dict(common, event="native_started", at=1.)
    stop = dict(common, event="native_finished", at=2.)
    assert native_ledger([start, stop], {common["case_id"]: 1})[common["case_id"]][123]["point_returned"] is False
    with pytest.raises(ValueError, match="native_start_reap_mismatch"):
        native_ledger([start], {common["case_id"]: 1})
    with pytest.raises(ValueError, match="native_case_allowance"):
        native_ledger([start, stop], {common["case_id"]: 0})


def test_admission_prices_all_five_arms_and_rechecks_protected_space_per_case():
    caps = {f"roll-{i}": 9 for i in range(48)} | {f"trim-{i}": 12 for i in range(24)}
    ceilings = {arm: caps.copy() for arm in ARMS}
    budget = signed_storage_budget(ceilings, largest_attempt_bytes=MiB, largest_case_bytes=MiB, input_bytes=MiB)
    arm_cost = (720 + 72) * 2 * MiB
    assert budget["arms"][ARMS[0]] == dict(starts_bound=720, estimated_bytes=arm_cost)
    assert budget["minimum_free_before_staging"] == 2 * GiB + 2 * MiB + 5 * arm_cost
    needed = require_case_space(3 * GiB, budget, 9)
    assert needed == 2 * GiB + 20 * MiB
    with pytest.raises(ValueError, match="cannot admit"):
        require_case_space(needed - 1, budget, 9)
    ceilings[ARMS[1]]["roll-0"] = 12
    with pytest.raises(ValueError, match="registered matched-role ceiling"):
        signed_storage_budget(ceilings, largest_attempt_bytes=MiB, largest_case_bytes=MiB, input_bytes=MiB)


def test_pool_receipt_survives_exception_and_records_native_cleanup(tmp_path):
    class DummyPool:
        events = []
        peak_rss_bytes = 100
        peak_idle_rss_bytes = 20

        def __enter__(self):
            return self

        def __exit__(self, kind, *_details):
            self.events.append({"event": "pool_cleanup", "interrupted": bool(kind)})

    class DummyLedger:
        events = [{"event": "native_started"}]

        def drain(self):
            pass

        def account_group_cleanup(self):
            self.events.append({"event": "native_finished"})

    destination = tmp_path / "receipt.json"
    with pytest.raises(RuntimeError, match="simulated interruption"):
        with record_pool_exit(DummyPool, DummyLedger(), destination, reservation={"holder_pid": 23}):
            raise RuntimeError("simulated interruption")
    receipt = json.loads(destination.read_bytes())
    assert receipt["cleanup_confirmed"] and receipt["failure"] == "RuntimeError"
    assert receipt["native_events"] == {"native_started": 1, "native_finished": 1}
    assert receipt["pool_events"] == [{"event": "pool_cleanup", "interrupted": True}]


def test_raw_roll_requires_consistent_native_rate_moment_and_derivatives():
    row = signed_case(parent("initial.off", "off", 8.), -1, "high")
    sample = row["state"]["attempts"][0]
    condition = row["condition"] | {
        "cg_xyz_m": [.12, .01, -.02], "reference": {"area_m2": 1., "span_m": 2., "chord_m": .25},
    }
    totals = dict(Alpha=0., pitch=20., roll=0., CLtot=.5, Cltot=.07, Sref=1., Bref=2., Cref=.25,
                  Xref=.12, Yref=.01, Zref=-.02)
    totals["pb/2V"] = -.07
    sample["loads"]["totals"].update(lift_n=20., coefficients=totals.copy())
    sample["avl"].update(
        moment={"body_about_cg_nm": [5.6, 0., 0.]},
        reference={"point_geometry_m": [.12, .01, -.02], "actual_cg_geometry_m": [.12, .01, -.02]},
        stability={"coefficients": {"Cld02": .01, "Cnd02": 0.}},
    )
    raw = ("Standard axis orientation\n" + "\n".join(f"{key} = {value}" for key, value in totals.items())).encode()
    stability = raw + b"\nStability-axis derivatives\nCld02 = .01 Cnd02 = 0.\n"
    check_raw_probe(raw, stability, sample, condition)

    sample["elevator_deg"] = 19.
    with pytest.raises(ValueError, match="raw_signed_probe_pitch"):
        check_raw_probe(raw, stability, sample, condition)
    sample["elevator_deg"] = 20.
    sample["aileron_deg"] = 1.
    with pytest.raises(ValueError, match="raw_signed_probe_roll"):
        check_raw_probe(raw, stability, sample, condition)
    sample["aileron_deg"] = 0.

    sample["loads"]["totals"]["coefficients"]["pb/2V"] = .07
    with pytest.raises(ValueError, match="raw_signed_coefficient"):
        check_raw_probe(raw, stability, sample, condition)
    sample["loads"]["totals"]["coefficients"]["pb/2V"] = -.07

    sample["avl"]["moment"]["body_about_cg_nm"][0] = -5.6
    with pytest.raises(ValueError, match="raw_signed_body_x_moment"):
        check_raw_probe(raw, stability, sample, condition)
    sample["avl"]["moment"]["body_about_cg_nm"][0] = 5.6

    sample["avl"]["stability"]["coefficients"]["Cld02"] = .02
    with pytest.raises(ValueError, match="raw_signed_control_derivative"):
        check_raw_probe(raw, stability, sample, condition)


def make_bound_row(key, phase, mode, condition, state):
    return dict(id=key, phase=phase, mode=mode, condition=condition, execution="dispatched", shared_from=None,
                counts={}, state=state, observation_hashes={
                    "summary": json_fingerprint(sparse_observation(state)), "full": json_fingerprint(state),
                })


def test_roll_sparse_hash_cannot_mask_changed_source_observation():
    state = {"status": "supported", "travel_margin_deg": .25, "loads": {"strips": [1, 2]}}
    dense = make_bound_row("roll", "roll", "roll", {}, state)
    row = dict(dense, state=sparse_observation(state))
    capture = {"roll": {"case": "dense"}}
    bind_observation("roll", {"roll": row}, capture, lambda _: json.dumps(dense).encode(), set())
    forged = dict(row, state=dict(row["state"], travel_margin_deg=-.25))
    with pytest.raises(ValueError, match="signed_sparse_state_hash"):
        bind_observation("roll", {"roll": forged}, capture, lambda _: json.dumps(dense).encode(), set())

    # Even if both indexes carry a recomputed sparse hash, the dense object
    # still describes the previous result.
    new_hashes = dict(row["observation_hashes"], summary=json_fingerprint(forged["state"]))
    dense["observation_hashes"] = forged["observation_hashes"] = new_hashes
    with pytest.raises(ValueError, match="signed_dense_sparse_agreement"):
        bind_observation("roll", {"roll": forged}, capture, lambda _: json.dumps(dense).encode(), set())


def test_aliased_parent_requires_fresh_dense_source_and_matched_physical_inputs():
    condition = dict(speed_m_s=8., mass_kg=1., mass_case="expected", cg_xyz_m=[.1, 0., 0.],
                     atmosphere=dict(density_kg_m3=1.2, pressure_pa=101000., temperature_k=293.))
    dense = make_bound_row("producer", "cruise", "off", condition,
                           {"status": "supported", "elevator_deg": 17., "strips": []})
    producer = dict(dense, state=sparse_observation(dense["state"]))
    alias = dict(producer, id="alias", phase="launch", execution="reused", shared_from="producer")
    records = {"producer": producer, "alias": alias}
    evidence = {"producer": {"case": "dense"}, "alias": {"case": None}}
    load = lambda _: json.dumps(dense).encode()
    bind_observation("alias", records, evidence, load, set())

    alias["condition"] = dict(condition, speed_m_s=10.)
    with pytest.raises(ValueError, match="signed_parent_alias_physical_input"):
        bind_observation("alias", records, evidence, load, set())
    alias["condition"] = condition

    dense["state"] = dict(dense["state"], elevator_deg=18.)
    with pytest.raises(ValueError, match="signed_dense_state_hash"):
        bind_observation("alias", records, evidence, load, set())


def test_physical_signed_bounds_and_common_travel_reject_wrong_stop():
    upstream = parent("initial.off", "off", 8.)
    row = signed_case(upstream, 1, "high")
    records = {row["id"]: row, upstream["id"]: upstream}
    mission = dict(signed_control_stops_deg=dict(left=[-21., 20.], right=[-20., 21.]),
                   quantities=dict(pitch_trim_throw=dict(pitch_trim_band=2.)))
    basis = dict(scope="direct aerodynamic diagnostic", assessment="unresolved", common_roll_deg=None,
                 local_travel_deg={upstream["id"]: 0.}, diagnostic_roll_deg=0., governing_case=upstream["id"])
    verify_physical_travel([row["id"]], records, [upstream["id"]], basis, mission)
    row["state"]["available_roll_range_deg"][1] = .01
    with pytest.raises(ValueError, match="derived_physical_roll_upper_stop"):
        verify_physical_travel([row["id"]], records, [upstream["id"]], basis, mission)


@pytest.mark.parametrize("wing", ("b06", "b19"))
def test_derive_exact_signed_scope_and_ceilings_from_sealed_public_preview(wing):
    _, preview = read_seals(GIT, wing)
    requested, scope, ceilings, common = derive_scope(preview)
    assert len(requested) == 48 and len(scope) == 72 and common == scope - requested
    assert [sum(ceilings[arm].values()) for arm in ARMS] == [720, 720, 594, 720, 594]


def test_supervisor_cleanup_does_not_count_as_observed_native_reap():
    fields = dict(attempt_id="avl:100:21", method="avl", case_id="roll", pid=100, start_ticks=21,
                  worker_pid=1, operating_point=14, command_sha256="a" * 64, lattice_sha256="b" * 64)
    opened = dict(fields, event="native_started", at=1.)
    accounted = dict(fields, event="native_finished", status="cancelled", at=2.,
                     cleanup="process group reaped by request supervisor")
    with pytest.raises(ValueError, match="supervisor_only_native_cleanup"):
        native_ledger([opened, accounted], {"roll": 9})


def test_completed_ledger_requires_same_observed_events_from_worker_journals(tmp_path):
    common = dict(method="avl", case_id="roll", pid=100, start_ticks=21, worker_pid=501,
                  operating_point=8, command_sha256="a" * 64, lattice_sha256="b" * 64)
    observed_start = dict(common, event="avl_start", at=1.)
    observed_end = dict(common, event="avl_reaped", at=2., point_returned=True)
    journal = tmp_path / "501"
    journal.write_text("".join(json.dumps(event) + "\n" for event in (observed_start, observed_end)))
    started = dict(observed_start, event="native_started", attempt_id="avl:100:21")
    finished = dict(observed_end, event="native_finished", attempt_id="avl:100:21")
    native = native_ledger([started, finished], {"roll": 9}, worker_native_records(tmp_path))
    assert native["roll"][8]["point_returned"]
    with pytest.raises(ValueError, match="signed_worker_native_event_disagreement"):
        native_ledger([started, dict(finished, at=3.)], {"roll": 9}, worker_native_records(tmp_path))
    journal.write_text(json.dumps(observed_start))
    with pytest.raises(ValueError, match="signed_incomplete_worker_event"):
        worker_native_records(tmp_path)


def test_worker_package_stock_and_frozen_bindings_are_exact():
    model, stock = "a" * 64, "b" * 64
    inputs = {"intent.yaml": "c" * 64}
    binding = {"model": model, "native": {"avl": {"sha256": stock}}, "input_hashes": inputs}
    preview = {"thresholds": {"pitch_trim_band": 2.}}
    solver = {"model_sha256": model, "solver": {"executable_sha256": stock}, "input_hashes": inputs}
    identity = {"solver": solver, "quantities": preview["thresholds"]}
    verify_worker_binding(identity, binding, preview, model, stock)

    with pytest.raises(ValueError, match="signed_worker_model_digest"):
        verify_worker_binding(identity, binding, preview, "0" * 64, stock)
    with pytest.raises(ValueError, match="signed_worker_avl_digest"):
        verify_worker_binding(identity, binding, preview, model, "0" * 64)
    solver["input_hashes"] = {"intent.yaml": "0" * 64}
    with pytest.raises(ValueError, match="signed_worker_frozen_inputs"):
        verify_worker_binding(identity, binding, preview, model, stock)


def test_staged_snapshot_reopens_exact_file_bytes_and_catalog_identity(tmp_path):
    files = {
        "designs/wing/intent.yaml": b"fixture intent",
        "designs/wing/workbook.xlsx": b"fixture workbook",
        "designs/wing/geometry/example/candidate.json": b"{}",
        "catalog/motor.json": b'{"id":"motor"}',
    }
    snapshot = {path: sha256(data).hexdigest() for path, data in files.items()}
    hashes = {path.rsplit("/", 1)[-1]: digest for path, digest in snapshot.items() if path.startswith("designs/")}
    hashes["catalog"] = json_fingerprint({"motor": {"id": "motor"}})
    binding = {"snapshot": snapshot, "input_hashes": hashes}
    sealed_mission = {"source_hashes": {
        "intent": hashes["intent.yaml"], "workbook": hashes["workbook.xlsx"],
        "candidate_manifest": hashes["candidate.json"], "catalog": hashes["catalog"],
    }}
    request = {"arguments": {"design_folder": "wing", "candidate_revision": "example"}}
    for name, data in files.items():
        path = tmp_path / "inputs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    verify_input_snapshot(tmp_path, binding, request, sealed_mission)

    path.write_bytes(b'{"id":"other"}')
    with pytest.raises(ValueError, match="signed_frozen_input_digest"):
        verify_input_snapshot(tmp_path, binding, request, sealed_mission)
    snapshot["catalog/motor.json"] = sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="signed_frozen_catalog_identity"):
        verify_input_snapshot(tmp_path, binding, request, sealed_mission)
    path.write_bytes(files["catalog/motor.json"])
    snapshot["catalog/motor.json"] = sha256(path.read_bytes()).hexdigest()

    candidate_name = "designs/wing/geometry/example/candidate.json"
    candidate_path = tmp_path / "inputs" / candidate_name
    candidate_path.write_bytes(b'{"revision":"substituted"}')
    substituted = sha256(candidate_path.read_bytes()).hexdigest()
    snapshot[candidate_name] = hashes["candidate.json"] = substituted
    fabricated_mission = {"source_hashes": dict(sealed_mission["source_hashes"], candidate_manifest=substituted)}
    verify_input_snapshot(tmp_path, binding, request, fabricated_mission)
    with pytest.raises(ValueError, match="signed_sealed_source_hashes"):
        verify_input_snapshot(tmp_path, binding, request, sealed_mission)


def test_completed_arm_binds_durable_cleanup_receipt_to_controller_pool_and_native_counts():
    events = [{"event": "pool_cleanup", "interrupted": False}]
    binding = dict(reservation={"holder_pid": 9}, coordinator_pid=8)
    queue = dict(pool=events, peak_rss_bytes=2048)
    receipt = dict(reservation=binding["reservation"], controller_pid=8, pool_created=True, cleanup_confirmed=True,
                   failure=None, drain_failure=None, pool_events=events, peak_rss_bytes=2048,
                   native_events={"native_started": 1, "native_finished": 1})
    verify_cleanup_receipt(receipt, binding, queue, 1)
    with pytest.raises(ValueError, match="signed_arm_pool_cleanup_receipt"):
        verify_cleanup_receipt(dict(receipt, cleanup_confirmed=False), binding, queue, 1)
    with pytest.raises(ValueError, match="signed_arm_cleanup_native_counts"):
        verify_cleanup_receipt(receipt, binding, queue, 2)
