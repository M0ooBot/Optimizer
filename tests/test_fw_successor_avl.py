"""AVL result contracts exercised through the archived M1 native output."""

import json
from pathlib import Path
import tarfile

import pytest

from planeopt import fw_successor_native
from planeopt.fw_successor_avl import enrich_avl, transfer_body_moment
from tools.fw_m2_avl_verify import recovered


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
    from types import SimpleNamespace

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
