"""Scoped and dependency-driven development evidence using a bound light candidate."""

import json
import shutil
from collections import Counter
from dataclasses import replace
from time import perf_counter
from types import SimpleNamespace

import pytest

from planeopt import mvp_fw_development as development, mvp_fw_screen as screen
from planeopt.mvp_candidate import content_hash
from planeopt.mvp_evaluate import prepare_flying_wing_screen
from planeopt.mvp_fw_checks import open_row, roll_setting
from planeopt.mvp_fw_development_catalog import CATEGORIES, investigation_catalog, validate_selections
from planeopt.mvp_fw_development_plan import DevelopmentGraph
from planeopt.mvp_power import catalog_parts
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, WorkDeadline
from planeopt.mvp_screen_history import cumulative_development, development_comparison
from test_fw_bundle_contract import EXAMPLE
from test_mvp_fw_candidate import _light_evidence
from test_mvp_service import CATALOG, REPO


@pytest.fixture(scope="module")
def prepared(tmp_path_factory):
    from planeopt import mvp_evaluate

    # The calculation entry points are replaced individually below. Retain
    # real input loading, catalog bindings, mass setup and installed geometry.
    fw_design = tmp_path_factory.mktemp("fw-development") / "flying-wing-1"
    (fw_design / "geometry").mkdir(parents=True)
    for name in ("intent.yaml", "workbook.xlsx"):
        shutil.copy2(REPO / "designs" / fw_design.name / name, fw_design / name)
    shutil.copytree(EXAMPLE, fw_design / "geometry" / EXAMPLE.name)
    _light_evidence(fw_design / "geometry" / EXAMPLE.name,
                    content_hash((fw_design / "workbook.xlsx").read_bytes()),
                    content_hash(json.dumps(catalog_parts(CATALOG), sort_keys=True).encode()))
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(mvp_evaluate, "_bound_avl", lambda: ("available-for-fixture", "solver-digest"))
        monkeypatch.setattr(mvp_evaluate.fingerprint, "solver_versions", lambda *_: {"avl": "3.52-fixture"})
        return prepare_flying_wing_screen(fw_design, EXAMPLE.name, CATALOG)


@pytest.fixture
def flight_doubles(monkeypatch):
    calls = Counter()
    config = {"stall_errors": set(), "stall_speed": 8., "stall_speeds_by_level": {},
              "powered": True, "full": True, "on_cnb": .13, "roll_slope": .025, "roll_margins": {},
              "installed_pitch": {}, "grid_static_margin": 0.}
    derivatives = dict(alpha=3., CYb=-.3, CYp=0., CYr=.1, Clb=-.08, Clp=-.6, Clr=.01,
                       Cnb=.13, Cnp=-.04, Cnr=-.25)

    def stall(task):
        day, level, _, _, _, _, factor = task
        calls["stall", day, level] += 1
        if (day, level) in config["stall_errors"]:
            raise ValueError(f"stall failure {day} {level}")
        return level, dict(
            v_stall_ms=config["stall_speeds_by_level"].get(level, config["stall_speed"]),
            cl_at_first_section_stall={"low": .8, "expected": .7, "high": .6}[level],
            critical_y=.2, critical_station={"airfoil": "fixture"}, critical_semispan_fraction=.35,
            elevon_section_lift_fraction=.67, section_factor=factor,
        )

    def trim(shared, task):
        study, models = shared
        day, phase, case, mode, mass, speed, seed = task
        calls["trim", day, phase, case, mode] += 1
        pitch = config["installed_pitch"].get((day, phase, mode), 1.)
        sample = dict(speed_ms=speed, mass_kg=mass.mass_kg, cg_xyz_m=mass.cg_xyz_m,
                      deflection_deg=pitch, static_margin=0., alpha_deg=3., aircraft_cl=.35, avl=derivatives)
        if mode != "off":
            assert seed and "deflection_deg" in seed
        if mode == "on":
            if not config["powered"]:
                raise ValueError("fixture powered equilibrium unavailable")
            sample["power"] = {"chemical_power_w": 70.}
            sample["avl"] = {**derivatives, "Cnb": config["on_cnb"]}
        if mode == "full" and not config["full"]:
            raise ValueError("fixture full-throttle trim unavailable")
        return sample, study.trim_rows(models[day], sample, phase)

    def probe(_, task):
        day, sample, helix = task
        calls["probe", day, helix] += 1
        return dict(helix=helix, pitch_deg=sample["deflection_deg"], differential_command_deg=0.,
                    matched_lift_coefficient=sample["aircraft_cl"], rolling_moment_coefficient=-helix / 2,
                    rolling_moment_nm=-helix, roll_derivative_per_deg=config["roll_slope"])

    def roll(_, task):
        day, _, (offset, pitch, helix, low, high) = task
        calls["roll", day, offset, helix] += 1
        margin = config["roll_margins"].get((offset, helix), min(-low, high))
        if margin is None:
            return False, open_row("Fixture could not resolve the rolling moment")
        return True, dict(helix=helix, pitch_deg=pitch, band_offset_deg=offset, available_roll_range_deg=[low, high],
                          required_roll_deg=0., roll_residual=0., travel_margin_deg=margin)

    def static(_, task):
        day, _ = task
        calls["static", day] += 1
        return dict(status="pass", reason="static fixture", value=.6, margin=.1, units="ratio")

    def grid(shared, task):
        study, model, _, _ = shared
        day, phase, speed, mass, xyz, mode = task
        calls["grid"] += 1
        sample = dict(speed_ms=speed, mass_kg=mass, cg_xyz_m=xyz,
                      deflection_deg=1., static_margin=config["grid_static_margin"])
        return dict(sample=sample, rows=study.trim_rows(model, sample, phase), error=None)

    monkeypatch.setattr(development, "_stall_estimate", stall)
    monkeypatch.setattr(screen, "_stall_estimate", stall)
    monkeypatch.setattr(development.checks, "trim", trim)
    monkeypatch.setattr(development.checks, "zero_roll", probe)
    monkeypatch.setattr(development.checks, "direct_roll", roll)
    monkeypatch.setattr(development.checks, "launch_static", static)
    monkeypatch.setattr(screen, "_cg_station_task", grid)
    return calls, config


def _run(prepared, requests=None, *, deadline=None):
    runtime = EvaluationRuntime(ComputeSettings("custom", 1, False), screening=True, deadline=deadline)
    with runtime.scope(limit_native=False):
        return development.run_development(prepared, requests=requests)


def _category(result, name):
    return next(row for row in result["categories"] if row["id"] == name)


def _case(prepared, investigation, day, *, phase=None, mode=None):
    return next(row["id"] for item in investigation_catalog(prepared) if item["id"] == investigation
                for row in item["cases"] if row["day"] == day and (phase is None or row["phase"] == phase)
                and (mode is None or row["power_mode"] == mode))


def test_initial_coverages_keep_usable_failed_pitch_and_independent_power(prepared, flight_doubles):
    calls, _ = flight_doubles
    result = _run(prepared)
    assert [row["id"] for row in result["categories"]] == list(CATEGORIES)
    assert _category(result, "static_margin")["outcome"] == "fail"
    assert len(_category(result, "static_margin")["evidence"]) == 2
    assert _category(result, "control_mixing")["coverage"] == "screened"
    assert all(row["row"]["local_only"] and "full_roll_deg" not in row["row"]
               for row in _category(result, "control_mixing")["evidence"])
    roll = _category(result, "roll_authority")
    assert roll["outcome"] == "open" and roll["coverage"] == "screened"
    assert len({row["condition"]["helix"] for row in roll["evidence"]}) == 2
    assert all(row["row"]["roll_derivative_per_deg"] == .025 for row in roll["evidence"])
    assert _category(result, "lateral_directional")["outcome"] == "pass"
    lift, = _category(result, "cruise_lift_margin")["evidence"]
    assert lift["outcome"] == "open" and lift["coverage"] == "partial"
    assert lift["row"]["expected_fraction"] == pytest.approx(.5)
    assert lift["row"]["expected_margin"] == pytest.approx(.2)
    assert lift["row"]["missing_mass_levels"] == ["low", "high"]
    assert calls["stall", "warm", "expected"] == 1
    assert calls["static", "warm"] == 1
    assert not any(key[0] == "roll" for key in calls)
    assert result["stall_day_outcomes"]["warm"]["state"] == "scoped"
    assert result["cg_screen"]["stall_guard"]["state"] == "valid"


def test_missing_power_inertia_and_stall_are_scoped_independently(prepared, flight_doubles):
    calls, config = flight_doubles
    config["powered"] = False
    mass = prepared.setup.mass
    setup = replace(prepared.setup, mass=lambda *args: replace(mass(*args), inertia_kg_m2=None))
    result = _run(replace(prepared, setup=setup))
    lateral, = _category(result, "lateral_directional")["evidence"]
    assert lateral["outcome"] == "pass" and lateral["condition"]["power_mode"] == "off"
    assert lateral["condition"]["trim_basis"].startswith("power-off")
    assert "inertia tensor" in _category(result, "lateral_modes")["evidence"][0]["row"]["reason"]
    assert "powered equilibrium unavailable" in _category(result, "endurance")["evidence"][0]["row"]["reason"]
    assert _category(result, "cruise_lift_margin")["evidence"][0]["row"].get("expected_fraction") is None
    config["stall_errors"].add(("warm", "expected"))
    result = _run(prepared)
    static, launch_speed, climb = _category(result, "hand_launch")["evidence"]
    assert static["row"]["value"] == .6 and calls["static", "warm"] == 2
    assert launch_speed["state"] == "unavailable" and climb["state"] == "unrequested"
    assert result["stall_day_outcomes"]["warm"]["state"] == "unavailable"
    assert result["cg_screen"]["stall_guard"]["state"] == "unavailable"
    assert result["cg_screen"]["proposed_station_mm"] is None


def test_missing_powered_directional_derivative_selects_one_off_lateral_basis(prepared, flight_doubles):
    _, config = flight_doubles
    config["on_cnb"] = None
    mass = prepared.setup.mass
    inertia = ((.028, 0., .001), (0., .012, 0.), (.001, 0., .037))
    setup = replace(prepared.setup, mass=lambda *args: replace(mass(*args), inertia_kg_m2=inertia))
    prepared = replace(prepared, setup=setup)
    case = _case(prepared, "cruise", "warm")
    requests = [{"id": "cruise", "cases": [case]}]
    result = _run(prepared, requests)
    directional, = _category(result, "lateral_directional")["evidence"]
    modes, = _category(result, "lateral_modes")["evidence"]
    endurance, = _category(result, "endurance")["evidence"]
    lift, = _category(result, "cruise_lift_margin")["evidence"]

    assert directional["row"]["Cn_beta_per_rad"] == pytest.approx(.13)
    assert modes["row"]["derivatives"]["Cnb"] == pytest.approx(.13)
    assert directional["condition"]["power_mode"] == modes["condition"]["power_mode"] == "off"
    assert directional["condition"]["trim_basis"] == modes["condition"]["trim_basis"]
    assert endurance["condition"]["power_mode"] == lift["condition"]["power_mode"] == "on"
    assert endurance["row"]["power"]["chemical_power_w"] == 70.
    assert lift["row"]["expected_fraction"] == pytest.approx(.5)

    config["on_cnb"] = -.05
    result = _run(prepared, requests)
    directional, = _category(result, "lateral_directional")["evidence"]
    assert directional["condition"]["power_mode"] == "on"
    assert directional["outcome"] == "fail"


def test_substall_declared_cruise_skips_grid_but_leaves_launch_and_packaging(prepared, flight_doubles):
    calls, config = flight_doubles
    config["stall_speed"] = prepared.setup.study["cruise_speed_ms"]
    result = _run(prepared)
    grid = result["cg_screen"]
    assert grid["stall_guard"]["state"] == "invalid"
    assert not grid["limiting_evidence"] and not grid["ranking"]
    assert calls["grid"] == 0
    assert grid["grid_counts"]["skipped"] == grid["grid_counts"]["planned"]
    assert calls["static", "warm"] == 1
    assert any(key[0] == "probe" for key in calls)
    assert _category(result, "geometry_mass")["coverage"] == "screened"


def test_selection_validation_rejects_the_entire_malformed_union(prepared):
    catalog = investigation_catalog(prepared)
    with pytest.raises(ValueError, match=r"unknown investigation.*out-of-scope.*nonempty case ID"):
        validate_selections(catalog, [
            {"id": "unlisted", "cases": ["future"]},
            {"id": "stall", "cases": ["warmer/high", {}]},
        ])
    selection = validate_selections(catalog, [
        {"id": "stall", "cases": ["cold/high", "warm/low"]},
        {"id": "launch", "cases": ["cold"]},
        {"id": "stall", "cases": ["warm/low", "warm/high"]},
    ])
    assert selection == [{"id": "stall", "cases": ["cold/high", "warm/low", "warm/high"]},
                         {"id": "launch", "cases": ["cold"]}]


def test_cruise_and_two_stall_selections_share_the_complete_day_band(prepared, flight_doubles):
    calls, _ = flight_doubles
    case = _case(prepared, "cruise", "warm")
    result = _run(prepared, [{"id": "cruise", "cases": [case]}, {"id": "stall", "cases": ["warm/high", "warm/low"]}])
    assert [entry["id"] for entry in result["selected_outcomes"]] == ["cruise", "stall"]
    assert result["stall_day_outcomes"]["warm"]["state"] == "complete"
    lift, = _category(result, "cruise_lift_margin")["evidence"]
    assert lift["row"]["fractions"] == pytest.approx({"low": .35/.8, "expected": .35/.7, "high": .35/.6})
    assert lift["row"]["worst_margin"] == pytest.approx(.7 - .35/.6)
    assert lift["row"]["best_margin"] == pytest.approx(.7 - .35/.8)
    assert lift["coverage"] == "screened"
    assert sum(count for key, count in calls.items() if key[0] == "stall") == 3
    assert sum(count for key, count in calls.items() if key[0] == "trim") == 2
    assert not any(key[0] in {"grid", "roll", "probe", "static"} for key in calls)


def test_full_day_failure_never_supplies_provisional_cruise_and_other_day_finishes(prepared, flight_doubles):
    calls, config = flight_doubles
    config["stall_errors"].update({("warm", "low"), ("warm", "high")})
    case = _case(prepared, "cruise", "warm")
    result = _run(prepared, [
        {"id": "stall", "cases": ["warm/expected", "warm/high", "cold/low", "warm/low"]},
        {"id": "cruise", "cases": [case]},
    ])
    assert "warm low" in result["stall_day_outcomes"]["warm"]["reason"]
    assert result["stall_day_outcomes"]["cold"]["state"] == "scoped"
    assert result["stall_day_outcomes"]["cold"]["mass_levels"] == ["low"]
    stall_entries = _category(result, "stall")["evidence"]
    assert any(row["case_id"] == "warm/expected" and row["row"].get("value") == 8. for row in stall_entries)
    assert not any(key[0] == "trim" for key in calls)
    assert _category(result, "cruise_lift_margin")["evidence"][0]["outcome"] == "open"


def test_full_day_stall_band_governs_over_individual_mass_evidence_and_history(prepared, flight_doubles):
    _, config = flight_doubles
    config["stall_speeds_by_level"] = {"low": 7., "expected": 7.5, "high": 8.5}
    result = _run(prepared, [{"id": "stall", "cases": ["warm/low", "warm/expected", "warm/high"]}])
    stall = _category(result, "stall")
    speed_rows = {row["case_id"]: row for row in stall["evidence"] if row["criterion"] == "stall_speed"}
    assert speed_rows["warm/high"]["outcome"] == "fail"
    assert speed_rows["warm/all"]["outcome"] == "open"
    assert speed_rows["warm/all"]["row"]["best_margin"] == pytest.approx(1.)
    assert speed_rows["warm/all"]["row"]["worst_margin"] == pytest.approx(-.5)
    assert stall["outcome"] == "open"
    assert stall["coverage"] == "screened"
    result["cumulative"] = cumulative_development(result, "full-day", None)

    child = _run(prepared, [{"id": "stall", "cases": ["warm/high"]}])
    assert _category(child, "stall")["outcome"] == "fail"
    cumulative = cumulative_development(child, "high-only", result)
    assert _category(cumulative, "stall")["outcome"] == "open"
    high = next(row for row in cumulative["evidence"] if row["criterion"] == "stall_speed" and row["case_id"] == "warm/high")
    assert high["source_run_id"] == "high-only"
    assert high["outcome"] == "fail"


def test_roll_waits_for_w4_and_keeps_other_selection_when_roster_has_a_gap(prepared, flight_doubles):
    calls, config = flight_doubles
    case = _case(prepared, "roll", "cold", mode="off")
    result = _run(prepared, [{"id": "roll", "cases": [case]}])
    assert sum(count for key, count in calls.items() if key[0] == "trim") == 16
    assert sum(count for key, count in calls.items() if key[0] == "roll") == 6
    assert all(row["row"].get("full_roll_deg") is not None for row in _category(result, "control_mixing")["evidence"])
    assert _category(result, "roll_authority")["outcome"] == "pass"
    assert result["cg_screen"] is None
    calls.clear()
    config["stall_errors"].add(("cold", "expected"))
    result = _run(prepared, [{"id": "roll", "cases": [case]}, {"id": "stall", "cases": ["warm/low"]}])
    assert "complete nominal pitch roster is unavailable" in _category(result, "roll_authority")["evidence"][-1]["row"]["reason"]
    assert _category(result, "roll_authority")["outcome"] == "open"
    assert calls["stall", "warm", "low"] == 1 and not any(key[0] == "roll" for key in calls)


def test_roll_band_governs_over_setting_evidence_and_history(prepared, flight_doubles):
    _, config = flight_doubles
    target = prepared.setup.quantities["helix_angle"]["wingtip_helix_min"]
    band = prepared.setup.quantities["pitch_trim_throw"]["pitch_trim_band"]
    config["roll_margins"] = {(offset, sign * target): .2 for offset in (-band, 0., band) for sign in (-1, 1)}
    config["roll_margins"][-band, -target] = -.1
    case = _case(prepared, "roll", "warm", mode="off")
    requests = [{"id": "roll", "cases": [case]}]
    result = _run(prepared, requests)
    roll = _category(result, "roll_authority")
    aggregate = next(row for row in roll["evidence"] if row["case_id"] == case)

    assert any(row["outcome"] == "fail" for row in roll["evidence"])
    assert aggregate["row"]["best_margin"] == pytest.approx(.2)
    assert aggregate["row"]["worst_margin"] == pytest.approx(-.1)
    assert aggregate["outcome"] == roll["outcome"] == "open"
    assert roll["coverage_counts"] == {"screened": 6, "direct": 6, "planned": 6}
    assert aggregate["condition"]["nominal_pitch_deg"] == 1.
    assert aggregate["condition"]["matched_lift_coefficient"] == .35
    direct, *_ = [row for row in roll["evidence"] if row["evidence_role"] == "observation"]
    assert direct["condition"]["pitch_deg"] == 1. - band
    assert direct["condition"]["matched_lift_coefficient"] == .35
    cumulative = cumulative_development(result, "open-band", None)
    assert _category(cumulative, "roll_authority")["outcome"] == "open"
    assert _category(cumulative, "roll_authority")["coverage_counts"] == roll["coverage_counts"]


@pytest.mark.parametrize("resolved_count, coverage, state", [(0, "unassessed", "unavailable"), (5, "partial", "partial")])
def test_unresolved_roll_settings_do_not_count_as_direct(prepared, flight_doubles, resolved_count, coverage, state):
    _, config = flight_doubles
    target = prepared.setup.quantities["helix_angle"]["wingtip_helix_min"]
    band = prepared.setup.quantities["pitch_trim_throw"]["pitch_trim_band"]
    settings = [(offset, sign * target) for offset in (-band, 0., band) for sign in (-1, 1)]
    config["roll_margins"] = dict.fromkeys(settings[:6 - resolved_count])
    case = _case(prepared, "roll", "warm", mode="off")
    result = _run(prepared, [{"id": "roll", "cases": [case]}])
    roll = _category(result, "roll_authority")
    aggregate = next(row for row in roll["evidence"] if row["case_id"] == case)

    assert roll["outcome"] == "open"
    assert roll["coverage"] == aggregate["coverage"] == coverage
    assert aggregate["detail"]["direct_settings"] == resolved_count
    assert roll["coverage_counts"] == {"screened": resolved_count, "direct": resolved_count, "planned": 6}
    assert sum(row["state"] == "unavailable" for row in roll["evidence"] if row["evidence_role"] == "observation") == (
        6 - resolved_count
    )
    assert result["selected_outcomes"][0]["cases"][0]["state"] == state


def test_deadline_cuts_off_each_local_graph_step_and_discards_overrun():
    calls = []
    execute = SimpleNamespace(check=lambda: None, deadline=SimpleNamespace(expired=lambda: "interrupted" in calls))
    graph = DevelopmentGraph(execute)
    for name in ("completed", "interrupted", "unstarted"):
        graph.add(name, lambda name=name: calls.append(name) or name)
    graph.run()

    assert calls == ["completed", "interrupted"]
    assert graph.results["completed"].value == "completed"
    assert graph.results["interrupted"].status == "interrupted" and graph.results["interrupted"].value is None
    assert graph.results["unstarted"].status == "unstarted" and graph.results["unstarted"].value is None


def test_completed_initial_trim_cannot_start_local_w4_after_cutoff(prepared, flight_doubles, monkeypatch):
    case = _case(prepared, "trim", "warm", phase="cruise", mode="off")
    trim = f"trim/{case}"
    travel = f"w4-local/{case}"

    def cutoff_after_trim(graph):
        return trim in graph.results and graph.results[trim].status == "completed"

    def unexpected(*_):
        pytest.fail("Local W4 travel must stay unstarted after the cutoff")

    monkeypatch.setattr(DevelopmentGraph, "_expired", cutoff_after_trim)
    monkeypatch.setattr(development, "full_roll_travel", unexpected)
    result = _run(prepared)
    tasks = {task["id"]: task["state"] for task in result["tasks"]}
    local, = [row for row in _category(result, "control_mixing")["evidence"] if row["case_id"] == case]

    assert tasks[trim] == "completed" and tasks[travel] == "unstarted"
    assert travel in result["remaining_checks"] and result["status"] == "inconclusive"
    assert local["row"]["pitch_deg"] == 1.
    assert local["row"]["signed_available_deg"] is None
    assert local["state"] == "unstarted" and local["coverage"] == "unassessed"


@pytest.mark.parametrize("initial", [True, False])
def test_expired_work_publishes_partial_geometry_and_roll_without_starting_steps(
        prepared, flight_doubles, monkeypatch, initial):
    calls, _ = flight_doubles

    def unexpected(*_):
        pytest.fail("Cutoff must prevent local evidence steps")

    monkeypatch.setattr(development._Development, "_installation_report", unexpected)
    monkeypatch.setattr(development, "full_roll_travel", unexpected)
    case = _case(prepared, "roll", "cold", mode="off")
    requests = None if initial else [{"id": "roll", "cases": [case]}]
    deadline = WorkDeadline.from_time_limit(1., started_at=perf_counter() - 2.)
    result = _run(prepared, requests, deadline=deadline)

    assert result["status"] == "inconclusive" and not result["coverage_complete"]
    assert not calls
    if initial:
        installed = next(row for row in _category(result, "geometry_mass")["evidence"]
                         if row["criterion"] == "installed_geometry_mass")
        assert installed["state"] == "unstarted" and installed["coverage"] == "unassessed"
        assert "geometry/installed" in result["remaining_checks"]
    else:
        mixing = _category(result, "control_mixing")
        assert mixing["coverage"] == "unassessed" and len(mixing["evidence"]) == 16
        assert all(row["state"] == "unstarted" for row in mixing["evidence"])
        assert result["selected_outcomes"][0]["cases"][0]["state"] == "interrupted"


def test_later_warm_stall_gap_supersedes_cold_w4_and_w5_but_preserves_cold_trim(prepared, flight_doubles):
    _, config = flight_doubles
    roll = _case(prepared, "roll", "cold", mode="off")
    trim = _case(prepared, "trim", "cold", phase="launch", mode="off")
    parent = _run(prepared, [{"id": "roll", "cases": [roll]}, {"id": "trim", "cases": [trim]}])
    parent["cumulative"] = cumulative_development(parent, "valid-roster", None)
    config["stall_errors"].add(("warm", "high"))
    child = _run(prepared, [{"id": "stall", "cases": ["warm/low", "warm/expected", "warm/high"]}])
    view = cumulative_development(child, "warm-gap", parent)

    dependents = [row for row in view["evidence"] if row["category"] in {"control_mixing", "roll_authority"}]
    assert {row["condition"]["day"] for row in dependents} == {"cold", "warm"}
    for row in dependents:
        assert row["state"] == "superseded" and row["superseded_by"] == "warm-gap"
        assert "warm-day W7 prerequisite" in row["superseded_reason"]
        assert row["previous"][-1]["source_run_id"] == "valid-roster"
        assert row["previous"][-1]["margin"] is not None
    retained = [row for row in view["evidence"] if row["category"] in {"static_margin", "pitch_trim"}]
    assert all(row["state"] == "direct" and row["source_run_id"] == "valid-roster" for row in retained)
    states = {row["id"]: row["state"] for row in view["selected_outcomes"]}
    assert states["roll"] == "superseded" and states["trim"] == "completed"
    assert _category(parent["cumulative"], "roll_authority")["outcome"] == "pass"


@pytest.mark.parametrize("mode, failure", [("on", "powered"), ("full", "full")])
def test_off_prerequisite_does_not_complete_unavailable_requested_trim(prepared, flight_doubles, mode, failure):
    _, config = flight_doubles
    config[failure] = False
    case = _case(prepared, "trim", "warm", phase="cruise", mode=mode)
    result = _run(prepared, [{"id": "trim", "cases": [case]}])
    selected, = result["selected_outcomes"][0]["cases"]
    pitch = _category(result, "pitch_trim")["evidence"]

    assert selected["state"] == "unavailable"
    assert any(row["condition"]["power_mode"] == "off" and row["state"] == "direct" for row in pitch)
    assert any(row["case_id"] == case and row["state"] == "unavailable" for row in pitch)


def test_guarded_grid_with_resolved_band_overlap_is_screened_and_open(prepared, flight_doubles):
    _, config = flight_doubles
    config["grid_static_margin"] = .06
    result = _run(prepared, [{"id": "cg_grid", "cases": ["all"]}])
    cg = _category(result, "cg")
    grid = result["cg_screen"]

    assert grid["status"] == "inconclusive" and grid["stall_guard"]["state"] == "valid"
    assert grid["grid_counts"]["completed"] == grid["grid_counts"]["planned"] > 0
    assert all(row["checks"]["static_margin_window"]["evidence_resolved"] for row in grid["grid"])
    assert cg["outcome"] == "open" and cg["coverage"] == "screened"
    assert result["selected_outcomes"][0]["cases"][0]["state"] == "completed"


def test_empty_signed_roll_ranges_resolve_travel_without_direct_moments(prepared, flight_doubles, monkeypatch):
    _, config = flight_doubles
    config["installed_pitch"]["cold", "launch", "off"] = 23.

    def travel_only(_, task):
        _, sample, setting = task
        assert setting[-2] > setting[-1]
        return roll_setting(None, sample, setting)

    monkeypatch.setattr(development.checks, "direct_roll", travel_only)
    case = _case(prepared, "roll", "cold", mode="off")
    result = _run(prepared, [{"id": "roll", "cases": [case]}])
    roll = _category(result, "roll_authority")
    aggregate = next(row for row in roll["evidence"] if row["case_id"] == case)
    settings = [row for row in roll["evidence"] if row["evidence_role"] == "observation"]

    assert roll["outcome"] == "fail" and roll["coverage"] == "screened"
    assert roll["coverage_counts"] == {"screened": 6, "direct": 0, "planned": 6}
    assert aggregate["detail"]["direct_settings"] == 0
    assert aggregate["detail"]["travel_only_settings"] == 6
    assert all(row["state"] == "calculated" and row["row"]["roll_residual"] is None for row in settings)
    assert all(row["outcome"] == "fail" and "No signed differential travel" in row["row"]["reason"] for row in settings)


def test_local_direct_roll_measurements_compare_only_at_matching_pitch_and_lift(prepared, flight_doubles):
    _, config = flight_doubles

    def record(identifier):
        return dict(_run(prepared), run_id=identifier, design_folder="flying-wing-1", revision=identifier,
                    snapshot_hashes={}, policy_version=1, cg_policy_version=1, provenance=prepared.provenance)

    old = record("earlier")
    config["roll_slope"] = .012
    change = development_comparison(record("later"), old)
    probes = [row for row in change["rows"] if row["category"] == "roll_authority"]
    assert len(probes) == 2
    for probe in probes:
        assert probe["comparable"] and probe["signed_margin_change"] is None
        assert probe["previous"]["roll_derivative_per_deg"] == .025
        assert probe["current"]["roll_derivative_per_deg"] == .012
        assert probe["current"]["outcome"] == "open"
        assert probe["current"]["condition"]["matched_lift_coefficient"] == .35
        assert probe["current"]["condition"]["pitch_deg"] == 1.

    config["installed_pitch"]["warm", "launch", "off"] = 2.
    changed_pitch = development_comparison(record("changed-pitch"), old)
    for row in changed_pitch["rows"]:
        if row["category"] == "roll_authority":
            assert not row["comparable"]
            assert row["current"]["condition"]["pitch_deg"] == 2.
