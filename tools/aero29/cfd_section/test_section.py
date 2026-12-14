"""Check the physical bindings and the coefficient screening calculations."""

import pytest

from tools.aero29.cfd_section.reduce import assess_grid_pair, force_window, interpolate
from tools.aero29.cfd_section.run import ANCHOR, RAW, contour_text, drag_row, source_hash


def test_primary_measurement_follows_the_drag_block():
    rows = [drag_row(sample) for sample in (5, ANCHOR, 7)]
    assert {(row["source_run"], row["reynolds"]) for row in rows} == {("JG00116.DAT", "201900")}
    assert [(float(row["alpha_deg"]), float(row["observed_cl"])) for row in rows] == [
        (3.22, .492), (4.68, .650), (6.14, .803)]
    point = rows[1]
    assert float(point["observed_cd"]) == .0130
    assert [float(point[f"wake{i}_cd"]) for i in range(1, 5)] == [.0136, .012, .0132, .0133]


def test_shape_is_bound_to_measured_coordinates_and_frozen_fit():
    assert source_hash(RAW) == "288b6bfe500406ec4ed81fae4b438e0f40abc30fc4861cee38ca2ab8b1e7a738"
    raw = contour_text("raw").splitlines()[1:]
    assert len(raw) == 86
    assert tuple(map(float, raw[0].split())) == tuple(map(float, raw[-1].split())) == (1., 0.)
    fitted = [tuple(map(float, row.split())) for row in contour_text("kulfan").splitlines()[1:]]
    assert len(fitted) == 85
    assert fitted[0][0] == fitted[-1][0] == 1.
    assert fitted[0][1] - fitted[-1][1] == pytest.approx(.002226539016)
    assert min(range(len(fitted)), key=lambda index: fitted[index][0]) == 42


def test_measured_branch_interpolation_excludes_extrapolation_and_reverse_slope():
    rows = [(0.492, .0115), (.65, .013), (.803, .0151)]
    assert interpolate(rows, .65) == .013
    assert interpolate(rows, .803) == .0151
    assert interpolate(rows, .7265) == pytest.approx(.01405)
    assert interpolate(rows, .482) is None
    assert interpolate(rows, .81) is None
    with pytest.raises(ValueError, match="increasing"):
        interpolate(rows[::-1], .72)


def test_screening_requires_convergence_before_measured_accuracy_verdict():
    near = force_window([.017] * 100, [.018] * 100, .0025)
    assert near["mean_minus_previous_window"] == pytest.approx(-.001)
    assert near["settling_gate_pass"]
    moving = force_window([.017] * 50 + [.0175] * 50, [.018] * 100, .0025)
    assert not moving["settling_gate_pass"]
    case = {"cd": near, "cl": {**near, "mean": .64}, "residual_and_mass_gates_pass": True,
            "fixed_incidence_cd_error": .004, "fixed_incidence_cl_error": -.01}
    scores = assess_grid_pair(case, case)
    assert (scores["cl"]["verdict"], scores["cd"]["verdict"]) == ("pass", "fail")
    rejected = assess_grid_pair(case, {**case, "residual_and_mass_gates_pass": False})
    assert tuple(value["verdict"] for value in rejected.values()) == ("inconclusive", "inconclusive")


def test_duplicates_and_mismatched_sources_cannot_be_screened(tmp_path, monkeypatch):
    from tools.aero29.cfd_section import run
    from tools.aero29.cfd_section.reduce import compare

    monkeypatch.setattr(run, "CFD_SOURCES", {"different.txt": "expected-hash"})
    (tmp_path / "different.txt").write_text("different file", encoding="ascii")
    with pytest.raises(ValueError, match="differs from CFD revision"):
        run.load_benchmark(tmp_path)
    case = {"model": "SpalartAllmaras", "grid": "coarse", "tunnel_row": {"source_sample": "6"}}
    with pytest.raises(ValueError, match="one result per model"):
        compare({"pilot": case, "continuation": case})


def test_wall_units_can_start_writing_at_the_terminal_iteration(tmp_path):
    from tools.aero29.cfd_section.reduce import wall_y_plus_snapshot

    wall = tmp_path / "postProcessing/wallUnits"
    for tick in (1800, 2700):
        out = wall / str(tick)
        out.mkdir(parents=True)
        (out / "yPlus.dat").write_text(f"# Time  patch  min  max  mean\n{tick} section 0.2 1.4 0.4\n")
    assert wall_y_plus_snapshot(tmp_path, 2700) == [0.2, 1.4, 0.4]
    with pytest.raises(ValueError, match="one terminal section"):
        wall_y_plus_snapshot(tmp_path, 1801)


def test_second_continuation_restarts_from_its_predecessor(tmp_path):
    import json
    from types import SimpleNamespace

    from tools.aero29.cfd_section.run import continue_case

    source, output = tmp_path / "predecessor", tmp_path / "continuation"
    for name in ("2700", "system", "constant", "0", "postProcessing", "initial-system-1800"):
        (source / name).mkdir(parents=True)
    (source / "run.json").write_text(json.dumps({"model": "SpalartAllmaras", "relaxation": "stronger",
                                                 "setup": {"stopping": {"iteration_limit": 2700}}}))
    segments = [{"start": 0, "log": "log.foamRun.0"}, {"start": 1800, "log": "log.foamRun.1"}]
    (source / "run-segments.json").write_text(json.dumps(segments))
    for segment in segments:
        (source / segment["log"]).write_text("Build  : 14-test\n")
    for name in ("mh45-c-grid-input.dat", "log.checkMesh"):
        (source / name).touch()
    (source / "system/controlDict").write_text("startTime 1800;\nendTime 2700;\nwriteInterval 2700;\n")
    (source / "system/functions").write_text("writeTimes (2700);\n")

    def simulate(case, command):
        assert command == "foamRun"
        assert (case / "system/controlDict").read_text() == "startTime 2700;\nendTime 3600;\nwriteInterval 3600;\n"
        assert (case / "system/functions").read_text() == "writeTimes (3600);\n"
        (case / "log.foamRun").write_text("Build  : 14-test\n")

    continue_case(SimpleNamespace(run_tool=simulate), source, output, 3600, "keep")
    assert (output / "initial-system-2700/controlDict").read_text().startswith("startTime 1800;")
    assert json.loads((output / "run-segments.json").read_text()) == [
        *segments, {"start": 2700, "log": "log.foamRun.2"}]
    assert json.loads((output / "run.json").read_text())["relaxation"] == "stronger"
