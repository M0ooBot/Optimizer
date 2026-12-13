"""The overlapped flying-wing schedule gives the in-order result on every compute setting."""

from collections import Counter
from dataclasses import replace
import os

import pytest

from planeopt import mvp_fw_study
from planeopt.mvp_fw_study import pitch_cross_check
from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime
from tests import fw_study_doubles as doubles
from tools.benchmark_mvp import without_cross_check


def _evaluate(setup, compute):
    runtime = EvaluationRuntime(compute) if compute else None
    if runtime is None:
        return doubles.Study(setup).run(), None
    with runtime.scope():
        return doubles.Study(setup).run(), runtime


def _solver_states(runtime):
    """Solver states by kind, leaving out work whose result nobody read."""
    states = Counter()
    for (name, labels), (calls, *_) in runtime.counts.items():
        labels = dict(labels)
        if name == "fixture_solver_state" and labels.get("case_outcome") != "unused":
            states[labels["kind"]] += calls
    return states


def _record(result):
    return dict(checks=result.checks, flights=result.flights, recommended_cg=result.recommended_cg,
                tracked=result.tracked, library_checks=result.library_checks)


@pytest.mark.parametrize("finned", [True, False])
@pytest.mark.parametrize("gap", [None, "fast", "roll"])
def test_spawned_schedule_matches_the_in_order_study(monkeypatch, finned, gap):
    doubles.install(monkeypatch)
    if gap:
        monkeypatch.setenv(doubles.GAP, gap)
    setup = doubles.setup(finned=finned)
    serial, _ = _evaluate(setup, None)
    one, one_runtime = _evaluate(setup, ComputeSettings("custom", 1, False))
    # Every solver call of the multi-CPU run happens in a spawned case worker.
    monkeypatch.setenv(doubles.MAIN_PID, str(os.getpid()))
    spawned, runtime = _evaluate(setup, ComputeSettings("custom", 3, False))

    assert _record(spawned) == _record(one) == _record(serial)
    if gap is None:
        assert spawned.recommended_cg["status"] == "bounded"
    else:
        assert spawned.recommended_cg["status"] == "open"
    # Work whose result the in-order study would not read is counted apart.
    assert _solver_states(runtime) == _solver_states(one_runtime)
    if finned and gap == "roll":
        # Each of the four W5 launch rows stops at its first setting's neutral roll state.
        assert _solver_states(runtime)["roll"] == 4
    unused = {dict(labels)["kind"] for (name, labels), _ in runtime.counts.items()
              if name == "fixture_solver_state" and dict(labels).get("case_outcome") == "unused"}
    assert unused <= {"trim", "roll"}
    assert 1 < runtime.peak_workers <= runtime.cpu_limit
    batches = {dict(labels).get("worker_backend") for name, labels in runtime.counts if name == "case_batch"}
    assert batches == {"spawned_processes"}
    named = {name for name, _ in runtime.counts}
    assert {"nominal_trims", "full_throttle_trims", "cruise_evidence", "hand_launch_screens"} <= named
    if finned:
        assert "nominal_ll_diagnostics" in named
        # W4 needs every nominal trim before the W5 settings start.
        assert ("roll_authority" in named) is (gap != "fast")
    if gap is None:
        assert "cg_station_pair" in named

    # A case worker returned a copy of each powered cruise sample. The endurance row
    # holds the reported sample itself, which also carries that case's LL reports.
    for row in spawned.checks["cruise_endurance"]["cases"]:
        day, case, _ = row["case"].split()
        sample = spawned.flights[day]["cases"][f"{case} cruise"]["on"]
        assert row["trim"] is sample
        assert [mesh["strips_per_interval"] for mesh in sample["ll_full"]["meshes"]] == [8, 16]
        assert [mesh["strips_per_interval"] for mesh in sample["ll_main"]["meshes"]] == [8]


def _with_cross_check(setup, requested):
    return replace(setup, pitch_cross_check=pitch_cross_check(requested, setup.candidate))


@pytest.mark.parametrize("gap", [None, "fast", "roll"])
@pytest.mark.parametrize("compute", [None, ComputeSettings("custom", 1, False), ComputeSettings("custom", 3, False)])
def test_skipping_the_cross_check_changes_only_its_own_reports(monkeypatch, compute, gap):
    doubles.install(monkeypatch)
    if gap:
        monkeypatch.setenv(doubles.GAP, gap)
    setup = doubles.setup()
    full, _ = _evaluate(_with_cross_check(setup, "on"), compute)
    skipped, runtime = _evaluate(_with_cross_check(setup, "off"), compute)

    # Verdicts, margins, the W4 command, W5, the recommended CG, library checks and tracked evidence.
    assert without_cross_check(_record(skipped)) == without_cross_check(_record(full))
    assert _record(skipped) != _record(full)
    reason = "Turned off for this evaluation"
    assert skipped.tracked["pitch_authority"]["lifting_line"] == f"not run: {reason}"
    assert full.tracked["pitch_authority"]["lifting_line"] == (
        f"Ran on {14 if gap == 'fast' else 16} pitch trims, all with a valid comparison")
    samples = [(pair[mode], full.flights[day]["cases"][case][mode]) for day, flight in skipped.flights.items()
               for case, pair in flight["cases"].items() for mode in ("off", "on")]
    assert len(samples) == 16
    for sample, reference in samples:
        for report in ("ll_full", "ll_main"):
            # A trim that was not solved has no comparison under either setting.
            assert (report in sample) == (report in reference) == ("deflection_deg" in sample)
            if report in sample:
                assert sample[report] == dict(status="not run", reason=reason)
    if runtime:
        assert not [kind for kind in _solver_states(runtime) if kind.startswith("ll ")]
        assert "nominal_ll_diagnostics" not in {name for name, _ in runtime.counts}


@pytest.mark.parametrize("compute", [None, ComputeSettings("custom", 3, False)])
def test_a_wing_without_avl_pitch_authority_always_runs_the_lifting_line(monkeypatch, compute):
    doubles.install(monkeypatch)
    setup = doubles.setup(finned=False)
    decision = pitch_cross_check("off", setup.candidate)
    assert decision["requested"] == "off" and decision["effective"] == "on"
    assert "wing without tip fins" in decision["reason"]
    reference, _ = _evaluate(setup, compute)
    # The study keeps the evidence its checks read even if a caller passes it the wrong decision.
    for setting in (decision, {**decision, "effective": "off"}):
        result, runtime = _evaluate(replace(setup, pitch_cross_check=setting), compute)
        assert _record(result) == _record(reference)
        assert result.checks["static_margin_window"]["evidence_resolved"]
        if runtime:
            assert _solver_states(runtime)["ll full 16"] > 16


@pytest.mark.parametrize(("finned", "setting"), [(True, "on"), (True, "off"), (False, "off")])
def test_each_batch_reserves_for_its_own_meshes_and_avl(monkeypatch, finned, setting):
    doubles.install(monkeypatch)
    setup = doubles.setup(finned=finned)
    bare = setup.candidate.bare_airplane
    needs = []

    def memory(airplane, strips, avl_airplane=None):
        """Stand in for the reservation with a few bytes that identify what it covers."""
        geometry = None if airplane is None else "bare" if airplane is bare else "finned"
        need = geometry, strips, avl_airplane is not None
        if need not in needs:
            needs.append(need)
        return 1 + needs.index(need)

    monkeypatch.setattr(mvp_fw_study, "_case_worker_memory", memory)
    reserved, priorities = {}, {}
    submit, map_cases = mvp_fw_study.submit_cases, mvp_fw_study.map_process_cases

    def record(fn, tasks, *, worker_memory_bytes, name, **kwargs):
        reserved[name] = needs[worker_memory_bytes - 1]
        priorities[name] = kwargs.get("priority", 0)
        return submit(fn, tasks, worker_memory_bytes=worker_memory_bytes, name=name, **kwargs)

    def record_stations(fn, tasks, *, worker_memory_bytes, **kwargs):
        # A coarse or reported station labels its pairs. A boundary station runs its own batch without one.
        pairs = (pair for chunk in tasks for pair in chunk) if fn is mvp_fw_study._station_chunk_task else tasks
        label_kinds = {cg_mm is None for cg_mm, _, _ in pairs}
        assert len(label_kinds) == 1
        name = "isolated_cg_pairs" if label_kinds == {True} else "shared_cg_pairs"
        reserved.setdefault(name, set()).add(needs[worker_memory_bytes - 1])
        return map_cases(fn, tasks, worker_memory_bytes=worker_memory_bytes, **kwargs)

    monkeypatch.setattr(mvp_fw_study, "submit_cases", record)
    monkeypatch.setattr(mvp_fw_study, "map_process_cases", record_stations)
    _evaluate(_with_cross_check(setup, setting), ComputeSettings("custom", 3, False))
    # A finned trim solves the bare wing for drag. A wing without fins also compares both full meshes in its trims.
    trim = "bare", 8 if finned else 16, True
    avl = None, None, True
    expected = {"nominal_trims": trim, "full_throttle_trims": avl, "hand_launch_screens": trim,
                "cruise_evidence": ("bare", 16, False), "shared_cg_pairs": {trim}, "isolated_cg_pairs": {trim}}
    if finned:
        expected["roll_authority"] = avl
    if finned and setting == "on":
        expected["nominal_ll_diagnostics"] = "finned", 16, False
    assert reserved == expected
    assert priorities["nominal_trims"] < priorities["hand_launch_screens"]
    assert list(reserved).index("hand_launch_screens") < list(reserved).index("full_throttle_trims")


class _UnexpectedCruise(doubles.Study):
    def cruise(self, day, case, model, mass, off, on):
        if (day, case) == ("warm", "aft"):
            raise LookupError("warm aft cruise evidence")
        super().cruise(day, case, model, mass, off, on)


class _UnexpectedScan(_UnexpectedCruise):
    def recommend_cg(self):
        raise KeyError("CG scan")


@pytest.mark.parametrize("compute", [None, ComputeSettings("custom", 3, False)])
def test_unexpected_errors_keep_the_in_order_precedence(monkeypatch, compute):
    doubles.install(monkeypatch)
    setup = doubles.setup()
    # The cruise evidence ran beside the CG scan, yet its error came first in the in-order study.
    for study in (_UnexpectedCruise, _UnexpectedScan):
        runtime = EvaluationRuntime(compute) if compute else None
        with pytest.raises(LookupError, match="^'?warm aft cruise evidence'?$"):
            if runtime is None:
                study(setup).run()
            else:
                with runtime.scope():
                    study(setup).run()
