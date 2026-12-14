"""AVL result contracts exercised through the archived M1 native output."""

from copy import deepcopy
import json
from pathlib import Path
import tarfile
from types import SimpleNamespace

import pytest

from planeopt import fw_successor_native
from planeopt.fw_successor_avl import transfer_body_moment
from tools.fw_m2_avl_verify import STOCK_SHA256, _check_binding, recovered


def test_body_moment_translates_geometry_axes():
    # An aft shift makes the original force act forward of the new station.
    assert transfer_body_moment((0., 0., 0.), (0., 0., -10.), (0., 0., 0.), (.1, 0., 0.)) == [0., 1., 0.]
    moved = transfer_body_moment((.2, .3, .4), (5., 6., 7.), (.2, -.1, .3), (.4, .5, -.6))
    assert transfer_body_moment(moved, (5., 6., 7.), (.4, .5, -.6), (.2, -.1, .3)) == pytest.approx([.2, .3, .4])
    with pytest.raises(ValueError, match="finite XYZ"):
        transfer_body_moment((0., 0., 0.), (0., 0., float("nan")), (0., 0., 0.), (.1, 0., 0.))


@pytest.fixture
def archived_native(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline AVL reader started a native process")

    monkeypatch.setattr(fw_successor_native.subprocess, "Popen", forbidden)
    archive = Path(__file__).parents[1] / "docs/studies/fw-integration/m1/benchmark-evidence.tar.gz"
    with tarfile.open(archive) as bundle:
        bundle.extractall(tmp_path, filter="data")
    design = tmp_path / "flying-wing-1"
    run = next((design / "runs").iterdir())
    index = json.loads((run / "result.json").read_text())
    artifacts = {item["artifact_id"]: (run / "objects" / item["sha256"]).read_bytes()
                 for item in index["raw_artifacts"]
                 if item["artifact_id"] in {"strips.txt", "body.txt", "stability.txt", "totals.txt", "cpoml.dat"}}
    return design, run.name, index, artifacts


def test_offline_reference_and_correct_native_strip_fields(archived_native):
    design, run_id, index, artifacts = archived_native
    saved = recovered(design, run_id)
    reference = saved["reference"]
    assert len(reference["moment"]["strips"]) == 380
    assert reference["stability"]["coefficients"]["CLa"] > 5.
    assert reference["stability"]["coefficients"]["Cld02"] < 0.
    assert reference["induced_drag"]["coefficient"] == pytest.approx(.0087650)
    assert reference["induced_drag"]["force_n"] == pytest.approx(
        reference["induced_drag"]["coefficient"] * reference["induced_drag"]["q_area_n"])
    assert max(map(abs, reference["moment"]["strip_residual_body_nm"])) < reference["moment"]["tolerance_nm"]

    # Read the current adapter against the original raw files without modifying
    # the archived index or reproducing its historical coefficient shift.
    state = saved["loads"]["state"]
    current = fw_successor_native._loads(SimpleNamespace(geometry=index["geometry"], bindings=index["bindings"]),
                                        artifacts, state["q_pa"], state["weight_n"], state["target_cl"])
    strip = current["strips"][0]
    assert strip["cl_local"] == pytest.approx(.2364642613456546)
    assert strip["cl_normal"] == pytest.approx(.2365291704213204)
    assert strip["cd_local"] == pytest.approx(.04788790810474920)
    assert current["totals"]["coefficients"]["CDvis"] == 0.
    assert saved["loads"]["strips"][0]["cd_local"] == 0.
    corrupted = dict(artifacts, **{"strips.txt": artifacts["strips.txt"].replace(b"cl_perp, cl,", b"cl, cl_perp,")})
    with pytest.raises(ValueError, match="STRP field order"):
        fw_successor_native._loads(
            SimpleNamespace(geometry=index["geometry"], bindings=index["bindings"]), corrupted,
            state["q_pa"], state["weight_n"], state["target_cl"]
        )

def test_recovered_rejects_committed_coefficient_tamper(archived_native):
    design, run_id, index, _ = archived_native
    index["cases"][0]["loads"]["totals"]["coefficients"]["CLtot"] += .001
    (design / "runs" / run_id / "result.json").write_text(json.dumps(index))
    with pytest.raises(ValueError, match="inconsistent state totals"):
        recovered(design, run_id)


@pytest.fixture(scope="module")
def paired_stock(tmp_path_factory):
    directory = tmp_path_factory.mktemp("paired-avl")
    archive = Path(__file__).parents[1] / "docs/studies/fw-integration/m2/avl-benchmark-evidence.tar.gz"
    with tarfile.open(archive) as bundle:
        bundle.extractall(directory, filter="data")
    rows = map(json.loads, (directory / "measurements.jsonl").read_text().splitlines())
    trace = next(row for row in rows if row.get("arm") == "stock" and "result" in row)
    design = directory / "stock" / "flying-wing-1"
    run_id = trace["result"]["run_id"]
    return design, run_id, recovered(design, run_id), trace


@pytest.mark.parametrize(("mutation", "reason"), [
    ("arm", "measured arm"),
    ("counts", "numerical work"),
    ("input", "input binding"),
    ("trace", "client trace"),
    ("deck", "command deck"),
    ("force", "differs from raw AVL evidence"),
])
def test_pair_binding_rejects_tamper(paired_stock, mutation, reason):
    design, run_id, baseline, trace_row = paired_stock
    snapshot = baseline["index"]["bindings"]["snapshot_hashes"]
    _check_binding(design, run_id, baseline, trace_row, STOCK_SHA256, snapshot)

    saved, trace = deepcopy(baseline), deepcopy(trace_row)
    expected = STOCK_SHA256
    if mutation == "arm":
        expected = "1" * 64
    elif mutation == "counts":
        saved["counts"]["native_invocations"] = 2
    elif mutation == "input":
        saved["index"]["bindings"]["snapshot_hashes"]["catalog/placeholder"] = "2" * 64
    elif mutation == "trace":
        trace["result"]["cases"][0]["loads"]["totals"]["lift_n"] += .01
    elif mutation == "deck":
        saved["raw"]["commands.txt"] += b"\n"
    elif mutation == "force":
        # A coordinated index/trace edit still disagrees with raw data.
        saved["loads"]["totals"]["force_body_n"][0] += .01
        trace["result"]["cases"][0]["loads"]["totals"]["force_body_n"][0] += .01
        trace["events"][1]["loads"]["totals"]["force_body_n"][0] += .01
    with pytest.raises(ValueError, match=reason):
        _check_binding(design, run_id, saved, trace, expected, snapshot)
