from copy import deepcopy
from hashlib import sha256
import gzip
from io import StringIO
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from planeopt import fw_successor_flow as flow
from planeopt.fw_successor_mission import fingerprint

ROOT = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration"
M3 = ROOT / "m3/expanded/requests/expanded-cold"


@pytest.fixture
def fixture():
    result = json.loads(gzip.decompress((M3 / "result.json.gz").read_bytes()))
    return result["mission"], result["mission_result"]


def test_actual_m3_selectors_and_reversed_order(fixture):
    mission, result = fixture
    expected = flow.select_flow5(result, mission=mission)
    assert expected["cruise"]["selected"]["case_id"] == "warm-expected.cruise.pack_aft.level"
    assert expected["cruise"]["selected"]["value"] == pytest.approx(17.867257775155743)
    assert expected["climb"]["selected"]["case_id"] == "warm-expected.launch.initial.steady"
    assert expected["climb"]["selected"]["value"] == pytest.approx(.5705523608201659)
    result["records"] = dict(reversed(list(result["records"].items())))
    assert flow.select_flow5(result, mission=mission) == expected


def test_ties_partial_coverage_and_absent_phase(fixture):
    mission, result = fixture
    rows = result["records"]
    aft = rows["warm-expected.cruise.pack_aft.level"]
    forward = rows["warm-expected.cruise.pack_forward.level"]
    aft["state"]["electrical_power_w"] = forward["state"]["electrical_power_w"]
    result["records"] = dict(reversed(list(rows.items())))
    cruise = flow.select_flow5(result, mission=mission)["cruise"]
    assert cruise["selected"]["case_id"] == forward["id"]
    assert cruise["ties"] == [forward["id"], aft["id"]]

    del result["records"][forward["id"]]
    selected = flow.select_flow5(result, mission=mission)
    assert selected["cruise"]["coverage"] == "partial"
    assert selected["cruise"]["selected"]["case_id"] == aft["id"]

    aft["state"]["profile"]["coverage"]["complete"] = False
    assert flow.select_flow5(result, mission=mission)["cruise"]["status"] == "unresolved"
    no_launch = dict(mission, launch=[])
    assert flow.select_flow5(result, mission=no_launch)["climb"]["status"] == "absent"


def test_steady_signed_margin_and_scope(fixture):
    mission, result = fixture
    rows = result["records"]
    initial = rows["warm-expected.launch.initial.steady"]
    established = rows["warm-expected.launch.established.steady"]
    initial["state"]["climb_rate_m_s"] = 1.3
    established["state"]["climb_rate_m_s"] = 1.4
    rows["warm-expected.launch.initial.full"]["state"]["climb_rate_m_s"] = -.5
    selected = flow.select_flow5(result, mission=mission)["climb"]
    assert selected["selected"]["case_id"] == initial["id"]
    assert selected["selected"]["value"] == pytest.approx(-.2)
    assert set(selected["considered_cases"]) == {initial["id"], established["id"]}


@pytest.mark.parametrize("mode", ["disabled", "delayed", "missing-mesh", "material", "unsupported-geometry"])
def test_diagnostic_result_cannot_change_primary(fixture, monkeypatch, tmp_path, mode):
    mission, result = fixture
    selected = flow.select_flow5(result, mission=mission)
    suite = result["identity_data"]["solver"]
    selected_records = [result["records"][row["selected"]["case_id"]] for row in selected.values()]
    for row in selected_records:
        row["observation_hashes"]["full"] = fingerprint(row["state"])
    before = deepcopy(result)
    worker = tmp_path / "test-worker"
    worker.write_bytes(b"distinct test identity")
    invoked = []

    def capture(executable, folder):
        assert executable == worker
        invoked.append(folder)
        if mode == "delayed":
            # A completed worker contributes evidence only when its attempt returns.
            assert result == before

    def read(folder, binding, requested):
        if requested == 5:
            return [(dict(alpha_deg=-2. + 2 * index, lift_n=9 + index / 2), None) for index in range(5)]
        return [(dict(alpha_deg=2., lift_n=10., induced_drag_n=.5), None)]

    def qualify(prepared):
        if mode == "unsupported-geometry":
            raise flow.ComparisonGap("Geometry has no qualified B19 flow5 contour translation")

    def compare(folder, binding, point, strips):
        if mode == "missing-mesh":
            return flow.distribution(folder, binding, point, strips)
        return dict(status="compared", axial_tolerance_crossed=(mode == "material"), pitch_difference_nm=-.2)

    monkeypatch.setattr(flow, "bind", lambda record, prepared: dict(lift_n=10., elevator_deg=2., alpha_deg=2.))
    monkeypatch.setattr(flow, "qualified_contour", qualify)
    monkeypatch.setattr(flow, "WORKER_SHA256", sha256(worker.read_bytes()).hexdigest())
    monkeypatch.setattr(flow, "sections", lambda *args: None)
    monkeypatch.setattr(flow, "write_deck", lambda folder, *_: folder.mkdir())
    monkeypatch.setattr(flow, "invoke", capture)
    monkeypatch.setattr(flow, "read_attempt", read)
    monkeypatch.setattr(flow, "compare", compare)
    check = flow.run_flow5(result, mission=mission, prepared=SimpleNamespace(bindings=suite),
                           output=tmp_path / "native", worker=worker, enabled=mode != "disabled")

    assert result == before
    if mode == "disabled":
        assert not invoked and not check["comparisons"]
        assert check["counts"]["native_invocations"] == 0
    elif mode == "unsupported-geometry":
        assert not invoked and check["counts"]["native_invocations"] == 0
        assert {row["status"] for row in check["comparisons"].values()} == {"unresolved"}
    else:
        assert [path.name for path in invoked] == ["bracket", "direct", "bracket", "direct"]
        assert check["counts"] == dict(cases=2, native_invocations=4, operating_points=12, retries=0)
        assert {row["status"] for row in check["comparisons"].values()} == {
            "unresolved" if mode == "missing-mesh" else "compared"
        }


def test_geometry_digest_and_worker_digest_reject_changes(tmp_path, monkeypatch):
    contour = SimpleNamespace(xyz_le=np.array([0., 0., 0.]), chord=.48, twist=0.,
                              airfoil=SimpleNamespace(coordinates=np.array([[1., 0.], [0., 0.]])))
    prepared = SimpleNamespace(
        bindings=dict(fins=True, input_hashes={"sections.json": flow.SECTIONS_SHA256}),
        full_airplane=SimpleNamespace(wings=[SimpleNamespace(xsecs=[contour])]),
        vsm_geometry=SimpleNamespace(hinge_fractions=[None]),
    )
    monkeypatch.setattr(flow, "CONTOUR_SHA256", flow.contour_digest(prepared))
    flow.qualified_contour(prepared)
    contour.chord += .001
    with pytest.raises(flow.ComparisonGap, match="no qualified"):
        flow.qualified_contour(prepared)
    worker = tmp_path / "worker"
    worker.write_bytes(b"qualified")
    monkeypatch.setattr(flow, "WORKER_SHA256", sha256(worker.read_bytes()).hexdigest())
    flow.verify_worker(worker)
    worker.write_bytes(b"replaced")
    with pytest.raises(ValueError, match="qualified production worker"):
        flow.verify_worker(worker)


def test_flow5_angles_must_match_at_native_precision():
    flow.verify_angles([dict(alpha_deg=11.8899)], (11.889862827237419, 11.889862827237419, 1))
    with pytest.raises(flow.ComparisonGap, match="incidence differs"):
        flow.verify_angles([dict(alpha_deg=11.8900)], (11.889862827237419, 11.889862827237419, 1))
    with pytest.raises(flow.ComparisonGap, match="incidence differs"):
        flow.verify_angles([dict(alpha_deg=value) for value in (7., 9., 11.5, 13., 15.)], (7., 15., 2.))


@pytest.mark.parametrize("lifts,target", [([0., 1., 1., 2., 3.], 1.), ([0., 1., 2., 3., 4.], -1.)])
def test_lift_bracket_refuses_unsupported_matches(lifts, target):
    points = [dict(alpha_deg=index, lift_n=lift) for index, lift in enumerate(lifts)]
    with pytest.raises(flow.ComparisonGap, match="bracket"):
        flow.matched_incidence(points, target)


def test_wake_fraction_and_bad_trailing_vector(monkeypatch, tmp_path):
    monkeypatch.setattr(flow, "SPAN", 1)
    rows = np.zeros((2, 19))
    rows[:, 12:15] = [0., 0., -.25]
    rows[:, 15:18] = [0., 0., 1.]
    rows[:, 18] = 1.
    mesh = np.array([[0., -.5, 0., 0., 1., 0.], [0., .5, 0., 0., 1., 0.]])
    np.savetxt(tmp_path / "mesh.csv", mesh, delimiter=",")
    binding = dict(atmosphere=dict(density_kg_m3=1.))
    point = dict(alpha_deg=0., speed_m_s=1., lift_n=2., induced_drag_n=.5)
    picked = flow.distribution(tmp_path, binding, point, rows)
    assert picked["projected_strips"] == [[-1., 0., 1., .25], [0., 1., 1., .25]]
    assert picked["drag_closure_n"] == 0.
    mesh[0, 4] *= -1.
    np.savetxt(tmp_path / "mesh.csv", mesh, delimiter=",")
    with pytest.raises(flow.ComparisonGap, match="fail closure"):
        flow.distribution(tmp_path, binding, point, rows)


@pytest.mark.skipif(not Path("/bin/sh").exists(), reason="Native flow5 work runs on WSL")
@pytest.mark.parametrize("action,expected", [("exit 1", subprocess.CalledProcessError),
                                            ("while true; do :; done", subprocess.TimeoutExpired)])
def test_worker_crash_and_hang_propagate(monkeypatch, tmp_path, action, expected):
    worker = tmp_path / "test-worker"
    worker.write_text(f"#!/bin/sh\n{action}\n")
    worker.chmod(0o755)
    monkeypatch.setattr(flow, "TIMEOUT_S", .1)
    with pytest.raises(expected):
        flow.invoke(worker, tmp_path)
    assert not (tmp_path / "result.json").exists()


@pytest.mark.skipif(not Path("/proc/pressure/cpu").exists(), reason="Native flow5 work runs on WSL")
def test_cleanup_failure_prevents_publication(monkeypatch, tmp_path):
    from tools import fw_m4_flow

    def capture(primary, *, output, **kwargs):
        output.mkdir()
        (output / "mock-native.txt").write_text("completed native work")
        return {}

    actual_remove = fw_m4_flow.shutil.rmtree

    def fail_native_cleanup(path, *args, **kwargs):
        if Path(path).name == "native":
            raise OSError("injected cleanup failure")
        return actual_remove(path, *args, **kwargs)

    destination = tmp_path / "published"
    monkeypatch.setattr(fw_m4_flow.sys, "stdin", StringIO(json.dumps(dict(output=str(destination), enabled=True))))
    monkeypatch.setattr(fw_m4_flow, "prepare_native", lambda *args, **kwargs: None)
    monkeypatch.setattr(fw_m4_flow, "run_flow5", capture)
    monkeypatch.setattr(fw_m4_flow.shutil, "rmtree", fail_native_cleanup)
    opts = SimpleNamespace(reference=M3, inputs=tmp_path, avl=tmp_path / "avl", worker=tmp_path / "flow5")
    with pytest.raises(OSError, match="cleanup failure"):
        fw_m4_flow.server(opts)
    assert not destination.exists()
