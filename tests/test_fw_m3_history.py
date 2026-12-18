"""Offline checks for M3 recovery and cross-lookup isolation."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from planeopt import fw_successor_profile as profile
from planeopt.fw_successor_mission import merge_mission_batches, observation_summary, run_mission
from test_fw_successor_mission import Direct, FIXTURE
from test_fw_successor_profile import native_case


@pytest.fixture
def historical_replay(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    from tools import fw_m3_history_replay

    return fw_m3_history_replay


@pytest.fixture
def offline_report(historical_replay):
    report = historical_replay.replay()
    committed = historical_replay.STUDY / "fw-integration/m3/history-replay.json"
    assert report == json.loads(committed.read_bytes())
    return report


def test_historical_strp_uses_raw_and_missing_raw_has_no_coefficients(historical_replay, offline_report):
    cases = offline_report["m1"]
    assert len(cases) == 2
    for case in cases:
        assert case["status"] == "recovered"
        assert len(case["strips"]) == 380
        row = case["strips"][0]
        assert row["cl_local"] == pytest.approx(.2364642613456546)
        assert row["cl_normal"] == pytest.approx(.2365291704213204)
        assert row["cd_local"] == pytest.approx(.0478879081047492)
        original = deepcopy(row)
        unavailable, = historical_replay.recover_strips([row], None)
        assert unavailable == dict(original, cl_local=None, cl_normal=None, cd_local=None)
        assert row == original


@pytest.mark.parametrize("mapping", ["m1", "missing"])
def test_unrecovered_demands_fail_before_profile_and_dependent_power(native_case, monkeypatch, mapping, historical_replay):
    prepared, native, _ = native_case

    def unexpected_match(*args, **kwargs):
        pytest.fail("Invalid historical strip data reached profile drag matching")

    monkeypatch.setattr(profile, "_match_sections", unexpected_match)
    if mapping == "m1":
        for row in native.loads["strips"]:
            row.update(cl_normal=row["cl_local"], cl_local=row["cd_local"], cd_local=0.)
    else:
        native.loads["strips"] = historical_replay.recover_strips(native.loads["strips"], None)
    with pytest.raises(ValueError, match="machine-readable AVL strip geometry or coefficient fields"):
        profile.run_profile(prepared, native)


def test_launch_archive_keeps_original_roll_matrix_with_incomplete_parents(offline_report):
    evidence = offline_report["launch"]
    originals = evidence["primary"]["cases"]
    sensitivity = evidence["sensitivity"]
    assert sum(len(case["local_roll"]) for case in originals) == 48
    level = next(row for row in originals if row["speed_ms"] == 8 and row["mode"] == "steady-level")
    assert level["status"] == "unresolved" and len(level["local_roll"]) == 6
    assert sensitivity["level"]["local_roll"] != level["local_roll"]
    assert sensitivity["level"]["status"] == "numerical equilibrium"
    assert sensitivity["full"]["axial_error_n"] == pytest.approx(4.187458934)


def test_mission_prior_and_reducer_reject_other_polar_for_launch():
    mission = json.loads(FIXTURE.read_bytes())
    active = Direct()
    primary = {"profile": profile._policy(profile.PRIMARY_WINDOW)}
    sensitivity = {"profile": profile._policy(profile.SENSITIVITY_WINDOW)}
    full = "warm-expected.launch.initial.full"
    level = "warm-expected.launch.initial.level"
    roll = f"{level}.roll.plus.high"
    prior = run_mission(mission, active, scope={full}, bindings=primary)
    supplement = run_mission(mission, Direct(), scope={level, roll}, bindings=sensitivity)
    assert set(supplement["records"]) == {level, roll}
    with pytest.raises(ValueError, match="incompatible bindings"):
        run_mission(mission, active, scope={level, roll}, prior=prior, bindings=sensitivity)
    assert len(active.calls) == 1
    with pytest.raises(ValueError, match="Incompatible solver"):
        merge_mission_batches(mission, [prior, supplement], require_complete=False)


def test_explicit_primary_binding_cannot_disguise_sensitivity_evaluator():
    mission = json.loads(FIXTURE.read_bytes())
    primary = Direct()
    primary.mission_bindings = {"profile": profile._policy(profile.PRIMARY_WINDOW)}
    sensitivity = Direct()
    sensitivity.mission_bindings = {"profile": profile._policy(profile.SENSITIVITY_WINDOW)}
    full = "warm-expected.launch.initial.full"
    level = "warm-expected.launch.initial.level"
    prior = run_mission(mission, primary, scope={full}, bindings=deepcopy(primary.mission_bindings))
    with pytest.raises(ValueError, match="disagree with the evaluator"):
        run_mission(mission, sensitivity, scope={level}, prior=prior, bindings=prior["identity_data"]["solver"])
    assert sensitivity.calls == []


@pytest.mark.parametrize("use_roll", [True, False], ids=["roll", "reuse"])
def test_sparse_mission_priors_reject_changed_observations_before_dispatch(use_roll):
    mission = json.loads(FIXTURE.read_bytes())
    if use_roll:
        source = "warm-expected.launch.initial.off"
        dependent = f"{source}.roll.plus.nominal"
    else:
        placements = mission["primary"]["placements"]
        forward = next(p for p in placements if p["id"] == mission["forward"])
        grid = next(p for p in placements if p["id"] == mission["grid"][0])
        grid.update({key: value for key, value in forward.items() if key != "id"})
        source = "warm-expected.cruise.pack_forward.off"
        dependent = f'warm-expected.grid.{grid["id"]}.off'
    prior = observation_summary(run_mission(mission, Direct(), scope={source}))
    valid = run_mission(mission, Direct(), scope={dependent}, prior=prior)
    assert valid["records"][dependent]["execution"] == ("dispatched" if use_roll else "reused")
    prior["records"][source]["state"]["alpha_deg"] += .001

    class NoDispatch(Direct):
        def trim(self, *args, **kwargs):
            pytest.fail("Tampered prior was accepted before trim")

        def evaluate(self, *args, **kwargs):
            pytest.fail("Tampered prior was accepted before a roll evaluation")

    with pytest.raises(ValueError, match="Prior mission observation evidence does not match its digest"):
        run_mission(mission, NoDispatch(), scope={dependent}, prior=prior,
                    bindings=prior["identity_data"]["solver"])


@pytest.mark.parametrize("altered", ["condition", "mode", "id", "key"])
def test_prior_rejects_mislabeled_case_declarations_before_dispatch(altered):
    mission = json.loads(FIXTURE.read_bytes())
    parent = "warm-expected.launch.initial.off"
    first = run_mission(mission, Direct(), scope={parent})
    prior = observation_summary(first)
    record = prior["records"][parent]
    if altered == "condition":
        record["condition"]["speed_m_s"] = 10
    elif altered == "mode":
        record["mode"] = "full"
    elif altered == "id":
        record["id"] = "warm-expected.launch.initial.full"
    else:
        prior["records"]["undeclared-case"] = prior["records"].pop(parent)

    class NoDispatch(Direct):
        def evaluate(self, *args, **kwargs):
            pytest.fail("Mislabeled prior was accepted before a roll evaluation")

    message = "contains undeclared cases" if altered == "key" else "case declarations differ"
    with pytest.raises(ValueError, match=message):
        run_mission(mission, NoDispatch(), scope={f"{parent}.roll.plus.nominal"},
                    prior=prior, bindings=first["identity_data"]["solver"])
