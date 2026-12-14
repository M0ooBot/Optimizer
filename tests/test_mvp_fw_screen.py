"""CG screens preserve direct evidence, even when it cannot govern a decision."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from planeopt import mvp_fw_screen
from planeopt.mvp_fw_cg import station_grid
from planeopt.mvp_fw_checks import pitch_trim_check, static_margin_check
from planeopt.mvp_fw_screen import (
    CGScreenPlan, CGStation, WARM_STALL_ID, finish_cg_screen, make_stall_guard, run_cg_screen,
)
from planeopt.mvp_fw_study import InstalledCG, installed_cg_at
from planeopt.mvp_runtime import TaskResult, _memory_unavailable


def _plan():
    atmosphere = SimpleNamespace(provenance=lambda: {"temperature_k": 300.})
    cases = ("fore", "middle", "aft")
    positions = (.125, .125244140625, .12548828125)
    tracks = {level: tuple(SimpleNamespace(mass_kg=mass, cg_xyz_m=(x, .01 * i, .02 * i))
                           for i, x in enumerate(positions))
              for level, mass in (("low", .9), ("expected", 1.), ("high", 1.1))}
    installed = InstalledCG(.12, .3, positions[0], positions[-1], cases, tracks, {})
    stations = tuple(CGStation(i, x, cg, mass) for i, x in enumerate(installed.grid())
                     for mass, cg in (installed_cg_at(x, tracks["expected"]),))
    assert len(stations) == 3
    stall = ("warm", "expected", None, 1., atmosphere, (0., 1.), .9)
    return CGScreenPlan("warm", atmosphere, 12., installed, stations, stall, None, None,
                        {"static_margin_window": "SM", "pitch_trim_throw": "PT"}, None, "request")


def _prepared():
    return SimpleNamespace(setup=None, avl_command="avl", input_hashes={"workbook.xlsx": "hash"}, provenance={
        "model_sha256": "model", "avl_executable_sha256": "solver", "solver_versions": {"AVL": "3.52"},
        "model_settings": {"stall": {"method": "critical section"}},
    })


def _stall(plan, prepared, speed):
    return TaskResult("completed", value={"sample": {"v_stall_ms": speed},
                                          "binding": mvp_fw_screen._stall_binding(plan, prepared)})


def _trim(margin=.09, pitch=0.):
    sample = dict(static_margin=margin, deflection_deg=pitch)
    rows = dict(
        static_margin_window=static_margin_check(sample, dict(static_margin_min=.04, static_margin_max=.14,
                                                               static_margin_band=.025), avl_authoritative=True),
        pitch_trim_throw=pitch_trim_check(sample, dict(trim_throw_max=.5, pitch_trim_band=2.), {
            "elevon_right": {"min": -18., "max": 14.}, "elevon_left": {"min": -14., "max": 18.},
        }, avl_authoritative=True),
    )
    return TaskResult("completed", value=dict(sample=sample, rows=rows, error=None))


def _outcomes(plan, *rows):
    return dict(zip((station.id for station in plan.stations), rows, strict=True))


@pytest.mark.parametrize("speed, state", [(13., "invalid"), (12., "invalid"), (11.99999999, "valid"),
                                            (0., "unavailable"), (float("nan"), "unavailable"),
                                            (True, "unavailable"), ("11.2", "unavailable")])
def test_stall_guard_speed_is_strict_and_requires_bound_finite_evidence(speed, state):
    plan, prepared = _plan(), _prepared()
    guard = make_stall_guard(plan, prepared, _stall(plan, prepared, speed))
    assert guard["state"] == state
    assert guard["source_task"] == WARM_STALL_ID
    assert guard["mass_kg"] == 1.
    wrong_revision = replace(plan, request_binding="prior request")
    stale = make_stall_guard(plan, prepared, _stall(wrong_revision, prepared, 11.))
    assert stale["reason_code"] == "stall_binding_mismatch"


def test_pending_grid_is_reduced_again_for_valid_and_invalid_guards():
    plan, prepared = _plan(), _prepared()
    outcomes = _outcomes(plan, _trim(margin=-.04), _trim(), _trim(pitch=6.))
    pending = finish_cg_screen(plan, make_stall_guard(plan, prepared, None), outcomes)
    valid = finish_cg_screen(plan, make_stall_guard(plan, prepared, _stall(plan, prepared, 10.)), outcomes)
    invalid = finish_cg_screen(plan, make_stall_guard(plan, prepared, _stall(plan, prepared, 12.)), outcomes)

    assert pending["status"] == "inconclusive"
    assert pending["conditional"]["blocked"] == [0]
    assert pending["conditional"]["survivor"] == [1]
    assert pending["conditional"]["unresolved"] == [2]
    assert pending["conditional"]["conditional_station_mm"] == valid["proposed_station_mm"]
    assert pending["proposed_station_mm"] is None
    assert valid["status"] == "candidate"
    assert valid["grid_counts"]["unresolved"] == 1
    assert valid["grid"][2]["checks"]["pitch_trim_throw"]["required_range_deg"] == [-7., 7.]
    assert valid["grid"][0]["skipped_later_reason"] == "direct_required_check_failed"
    assert valid["limiting_evidence"]
    assert all(row["normalized_margin"] == pytest.approx(1.) for row in valid["limiting_evidence"])
    assert invalid["status"] == "inconclusive"
    assert invalid["affected_grid_indices"] == [0, 1, 2]
    assert invalid["proposed_station"] is None and invalid["conditional"] is None
    assert invalid["limiting_evidence"] == invalid["blockers"] == invalid["ranking"] == []
    assert invalid["grid"][0]["sample"] == pending["grid"][0]["sample"]
    assert all(not row["admissible"] and row["score"] is None for row in invalid["grid"])


def test_completed_grid_can_block_from_different_checks_at_each_point():
    plan, prepared = _plan(), _prepared()
    guard = make_stall_guard(plan, prepared, _stall(plan, prepared, 11.))
    outcomes = _outcomes(plan, _trim(margin=-.1), _trim(pitch=12.), _trim(margin=.3, pitch=12.))
    result = finish_cg_screen(plan, guard, outcomes)

    assert result["status"] == "grid_blocked"
    assert result["grid_counts"]["completed"] == result["grid_counts"]["blocked"] == 3
    assert [row["check"] for row in result["blockers"]] == [
        "static_margin_window", "pitch_trim_throw", "static_margin_window", "pitch_trim_throw",
    ]


def test_equal_score_and_symmetric_grid_indices_prefer_lower_index():
    plan, prepared = _plan(), _prepared()
    low, high = .110, .112
    installed = replace(plan.installed, root_le=.080, pack_low=low, pack_high=high,
                        cases=("fore", "aft"), tracks={
                            level: tuple(SimpleNamespace(mass_kg=track[0].mass_kg, cg_xyz_m=(x, 0., 0.))
                                         for x in (low, high))
                            for level, track in plan.installed.tracks.items()
                        })
    stations = tuple(CGStation(i, x, (x, 0., 0.), 1.) for i, x in enumerate(installed.grid()))
    assert len(stations) == 7
    plan = replace(plan, installed=installed, stations=stations)
    guard = make_stall_guard(plan, prepared, _stall(plan, prepared, 11.))
    outcomes = {station.id: _trim(margin=.09 if station.index in {1, 5} else -.1) for station in stations}
    result = finish_cg_screen(plan, guard, outcomes)

    assert [row["grid_index"] for row in result["ranking"]] == [1, 5]
    assert result["proposed_station"]["grid_index"] == 1


def test_partial_work_preserves_later_completed_rows_without_a_proposal():
    plan, prepared = _plan(), _prepared()
    guard = make_stall_guard(plan, prepared, _stall(plan, prepared, 11.))
    outcomes = _outcomes(plan, TaskResult("interrupted"), _trim(), _trim(pitch=20.))
    result = finish_cg_screen(plan, guard, dict(reversed(list(outcomes.items()))))

    assert result["status"] == "inconclusive" and result["reason_code"] == "grid_incomplete"
    assert result["grid_counts"]["completed"] == 2
    assert result["grid_counts"]["interrupted"] == 1
    assert [row["grid_index"] for row in result["grid"]] == [0, 1, 2]
    assert result["grid"][1]["raw_outcome"] == "survivor"
    assert result["proposed_station_mm"] is None


def test_unstarted_memory_refusal_preserves_its_resource_omission():
    plan, prepared = _plan(), _prepared()
    guard = make_stall_guard(plan, prepared, _stall(plan, prepared, 11.))
    resource = _memory_unavailable(512 * 1024**2, 256 * 1024**2)
    outcomes = _outcomes(plan, resource, TaskResult("unstarted"), _trim())
    result = finish_cg_screen(plan, guard, outcomes)

    memory, deadline, completed = result["grid"]
    assert memory["work"] == deadline["work"] == "unstarted"
    assert memory["omission"] == memory["error"] == resource.reason
    assert deadline["omission"] == "deadline" and deadline["error"] is None
    assert completed["omission"] is None


def test_invalid_track_and_empty_overlap_have_distinct_outcomes():
    plan, prepared = _plan(), _prepared()
    missing = replace(plan, stations=(), installed=None, domain_error="Unordered high-mass track")
    empty = replace(plan, stations=(), installed=replace(plan.installed, pack_low=.18, pack_high=.16))
    for item, expected in ((missing, "inconclusive"), (empty, "no_common_domain")):
        result = finish_cg_screen(item, make_stall_guard(item, prepared, None, requested=False), {})
        assert result["status"] == expected
        assert result["grid_counts"]["planned"] == 0


def test_piecewise_xyz_uses_containing_track_segment():
    positions = (.13, .132, .135)
    track = tuple(SimpleNamespace(mass_kg=1., cg_xyz_m=(x, y, z))
                  for x, y, z in zip(positions, (.0, .01, .005), (.01, .07, .02), strict=True))
    assert installed_cg_at(.132, track) == (1., track[1].cg_xyz_m)
    assert installed_cg_at(.133, track)[1] == pytest.approx((.133, .008333333333, .053333333333))
    grid = station_grid(.13, .135)
    assert grid[0] == .13 and grid[-1] == .135
    assert max(b - a for a, b in zip(grid, grid[1:])) <= .0005 + 1e-15


@pytest.mark.parametrize("cpu_limit", [1, 4])
def test_substall_control_stops_unstarted_dependent_tasks(monkeypatch, cpu_limit):
    plan, prepared = _plan(), _prepared()
    calls = []
    raw = {WARM_STALL_ID: _stall(plan, prepared, 12.)}

    def submit_grid(*_):
        calls.append("grid submit")
        first = plan.stations[0].id
        raw[first] = _trim()
        return tuple(station.id for station in plan.stations)

    def skip_tasks(ids, *, reason):
        calls.append("grid skip")
        for task_id in ids[1:]:
            raw[task_id] = TaskResult("skipped", reason=reason)

    runtime = SimpleNamespace(cpu_limit=cpu_limit, skip_tasks=skip_tasks,
                              wait_tasks=lambda ids: {task_id: raw[task_id] for task_id in ids})
    monkeypatch.setattr(mvp_fw_screen, "_Study", lambda *args, **kwargs: None)
    monkeypatch.setattr(mvp_fw_screen, "plan_cg_screen", lambda _: plan)
    monkeypatch.setattr(mvp_fw_screen, "submit_warm_stall", lambda *_: (WARM_STALL_ID,))
    monkeypatch.setattr(mvp_fw_screen, "submit_cg_stations", submit_grid)
    monkeypatch.setattr(mvp_fw_screen, "active_runtime", lambda: runtime)

    result = run_cg_screen(prepared, check_stall=True)

    assert result["status"] == "inconclusive"
    assert result["grid_counts"]["skipped"] == (3 if cpu_limit == 1 else 2)
    assert calls == ([] if cpu_limit == 1 else ["grid submit", "grid skip"])
