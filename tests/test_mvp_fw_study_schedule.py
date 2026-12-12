"""The overlapped flying-wing schedule gives the in-order result on every compute setting."""

from collections import Counter
import os

import pytest

from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime
from tests import fw_study_doubles as doubles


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
