"""Compute limits must apply to independent jobs and loaded native math pools."""

import os
from threading import Barrier

import numpy as np
import pytest
from threadpoolctl import threadpool_info

from planeopt.mvp_runtime import ComputeSettings, EvaluationRuntime, map_cases, stage


@pytest.mark.parametrize("compute", [{"cpu_limit": 2}, {"mode": "custom", "cpu_limit": 0},
                                     {"mode": "all", "use_accelerators": False}])
def test_invalid_compute_settings(compute):
    with pytest.raises(ValueError):
        ComputeSettings(**compute)


@pytest.mark.parametrize("limit", [1, 2])
def test_native_threads_share_the_case_worker_budget(limit):
    np.linalg.solve(np.eye(2), np.ones(2))
    before = {pool["filepath"]: pool["num_threads"] for pool in threadpool_info()}
    variables = {name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")}
    runtime = EvaluationRuntime(ComputeSettings("custom", limit, False))
    barrier = Barrier(runtime.cpu_limit)

    def case(number):
        with stage("test_solver", case=number):
            assert os.environ["OMP_NUM_THREADS"] == os.environ["OPENBLAS_NUM_THREADS"] == "1"
            assert all(pool["num_threads"] == 1 for pool in threadpool_info())
            barrier.wait(timeout=10)
            return float(np.linalg.solve(np.eye(2), np.full(2, number)).sum())

    with runtime.scope(), stage("test_scan", day="cold"):
        assert map_cases(case, range(runtime.cpu_limit)) == [2. * n for n in range(runtime.cpu_limit)]

    report = runtime.report()
    assert report["peak_concurrent_workers"] == runtime.cpu_limit <= limit
    assert report["accelerated_stages"] == []
    assert sum(row["calls"] for row in report["stages"] if row["stage"] == "test_solver") == runtime.cpu_limit
    assert all(row["labels"]["day"] == "cold" for row in report["stages"])
    assert all(os.environ.get(name) == value for name, value in variables.items())
    assert before == {pool["filepath"]: pool["num_threads"] for pool in threadpool_info()}
