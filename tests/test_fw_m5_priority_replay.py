import pytest

from tools.fw_m5_priority_replay import simulate


def job(phase, priority, *, dependencies=(), alias=False, endpoint=False, duration=1., memory=1):
    return dict(dependencies=set(dependencies), memory_mib=memory, priority=priority, duration=duration,
                kind="case", phase=phase, alias=alias, local=False, execution="reused" if alias else "dispatched",
                aerodynamic=True, endpoint=endpoint)


def test_independent_priority_and_alias_replay_preserves_case_inventory():
    jobs = {"opening": job("cruise", 0),
            "alias": job("grid", 8, dependencies=("opening",), alias=True, endpoint=True),
            "alternate": job("launch", 10, dependencies=("opening",)),
            **{f"variation-{i}": job("cruise", 11, dependencies=("opening",)) for i in range(4)},
            "aft": job("grid", 3, endpoint=True)}
    control = simulate(jobs, workers=1, memory_mib=1, start=0, tail=0,
                       prioritize_cg=False, immediate_alias=False)
    priority = simulate(jobs, workers=1, memory_mib=1, start=0, tail=0,
                        prioritize_cg=True, immediate_alias=False)
    combined = simulate(jobs, workers=1, memory_mib=1, start=0, tail=0,
                        prioritize_cg=True, immediate_alias=True)
    assert priority["max_promotion_streak_with_fitting_non_cg_ready"] == 3
    assert combined["worker_jobs"] == priority["worker_jobs"] - 1
    assert priority["first_aero_s"] == control["first_aero_s"]
    assert combined["provisional_cg_s"] < control["provisional_cg_s"]
    assert combined["native_case_executions"] == control["native_case_executions"]
    assert combined["settled_cases"] == control["settled_cases"] == len(jobs)


def test_replay_rejects_job_that_cannot_fit_with_blocked_descendants():
    jobs = {"opening": job("cruise", 0, memory=2), "aft": job("grid", 3, dependencies=("opening",))}
    with pytest.raises(ValueError, match="No remaining ready replay job fits"):
        simulate(jobs, workers=1, memory_mib=1, start=0, tail=0,
                 prioritize_cg=True, immediate_alias=True)
