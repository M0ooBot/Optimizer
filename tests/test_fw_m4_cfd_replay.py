"""Solver-free regression controls for the M4 CFD study."""
import pytest

from tools.fw_m4_cfd_dynamics import study
from tools.fw_m4_cfd_replay import report


def test_archived_b19_warning_and_coverage():
    result = report()
    assert [round(row["total_n"], 5) for row in result["historical"].values()] == [
        1.56438, 1.87759, 2.13515, 2.33546]
    assert [round(row["central_pct"], 2) for row in result["historical"].values()] == [
        23.86, 52.80, 49.54, 49.70]
    assert result["historical_closure_n"]["Replay AVL"] == pytest.approx(-0.00004341657)
    assert result["cfd_grid_delta"]["lift_pct"] == pytest.approx(9.38, abs=.005)
    assert result["cfd_grid_delta"]["central_pp"] == pytest.approx(.16, abs=.005)
    controls = result["controls"]
    assert controls["ll16"]["historical_warning"]
    assert not controls["avl"]["historical_warning"]
    assert not controls["redistribution_warning"]["historical_warning"]
    assert controls["finned"]["status"] == controls["wrong_speed"]["status"] == "incompatible"
    assert controls["missing"]["status"] == "unchecked"
    assert all(delta == 0 for delta in controls["self"]["differences"][0]["common_bin_delta_n"])
    shape, = controls["redistribution_shape"]["differences"]
    assert shape["lift_delta_n"] == pytest.approx(0.)
    assert shape["central_delta_pp"] == pytest.approx(0.)
    assert shape["inner_delta_pp"] < -1.5
    assert max(map(abs, shape["common_bin_delta_n"])) > .007


def test_m3_independent_modes_preserve_actual_cruise_failures():
    result = study()
    assert result["cruise_count"] == 24
    assert result["fail_counts"] == {"W6": 24, "W12": 24}
    for case, expected in zip(result["stability"].values(), (.01811939, .07076468), strict=True):
        assert case["max_root_delta_per_s"] < 1e-5
        assert case["results"]["damping"] == pytest.approx(expected, abs=1e-8)
        assert case["results"]["spiral_double_s"] > 20
        assert case["W6"]["assessment"] == case["W12_assessment"] == "fail"

def test_signed_beta_proposal_keeps_speed_controls_and_geometry_reference():
    from math import hypot
    from tools.fw_m4_cfd_proposal import requests

    cases = requests()["cases"]
    first = cases["directional-first"]
    second = cases["directional-second-grid"]
    assert first == second
    zero, negative, positive = [p["flow_cad_m_s"] for p in first["points"]]
    assert all(hypot(*velocity) == pytest.approx(12.) for velocity in (zero, negative, positive))
    assert negative[0] == -positive[0] and negative[0] < 0
    assert negative[1:] == positive[1:]
    assert zero[0] == 0
    assert first["reference"]["span_m"] == pytest.approx(1.294)
    assert first["reference_point_cad_m"][2] == pytest.approx(-.30994499710195594)
    assert first["symmetric_deg"] == pytest.approx(4.96207)
    assert cases["pitch-power-off"]["symmetric_deg"] == pytest.approx(4.86756)


def test_native_archive_rejects_raw_and_metadata_tampering(tmp_path):
    import json
    import tarfile

    from tools.fw_m4_cfd_replay import PINNED, native_avl, recover_avl

    with tarfile.open(PINNED.parent / "avl-bare4.tar.gz") as archive:
        archive.extractall(tmp_path, filter="data")
    curve, _ = native_avl(tmp_path)
    assert curve.summary()["total_n"] == pytest.approx(1.87759524436504, abs=1e-12)

    record_path = tmp_path / "record.json"
    original = record_path.read_bytes()
    record = json.loads(original)
    record["geometry"]["condition"]["density_kg_m3"] = 1.20
    record_path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="SHA-256 for record.json"):
        native_avl(tmp_path)
    artifacts = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="condition"):
        recover_avl(record, artifacts)
    record_path.write_bytes(original)

    deck = tmp_path / "commands.txt"
    artifacts["commands.txt"] = deck.read_bytes().replace(b"b b 0.0", b"b b 2.0")
    with pytest.raises(ValueError, match="command for b b"):
        recover_avl(json.loads(original), artifacts)
    fsb = tmp_path / "body.txt"
    fsb.write_bytes(fsb.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA-256 for body.txt"):
        native_avl(tmp_path)


def test_archived_metadata_discriminates_flow_and_mesh_identity():
    from copy import deepcopy

    from tools.fw_m4_cfd_replay import load_historical, validate_cfd

    _, _, metadata, _, _ = load_historical()
    baseline = metadata["OpenFOAM, 438k"]
    for field, value in (("density_kg_m3", 1.2), ("beta_deg", 2.)):
        changed = deepcopy(baseline)
        changed["conditions"][field] = value
        with pytest.raises(ValueError, match="CFD flow"):
            validate_cfd(changed)
    changed = deepcopy(baseline)
    changed["input_sha256"]["constant/geometry/wing.stl"] = "different geometry"
    with pytest.raises(ValueError, match="CFD geometry"):
        validate_cfd(changed)
