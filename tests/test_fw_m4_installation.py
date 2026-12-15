import gzip
import json
from pathlib import Path

import pytest


ARCHIVED_M3 = (
    Path(__file__).resolve().parents[1]
    / "docs/studies/fw-integration/m3/expanded/requests/expanded-cold/result.json.gz"
)


@pytest.fixture(scope="module")
def qt():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_archived_b19_installation_in_plane_ui(qt):
    from PySide6.QtWidgets import QLabel, QWidget
    from planeopt.gui.views import DetailView

    original = ARCHIVED_M3.read_bytes()
    detail = DetailView()
    detail.resize(700, 450)
    detail.show()
    qt.processEvents()
    detail.show_mission_result(ARCHIVED_M3)
    qt.processEvents()
    panel = detail.findChild(QWidget, "savedInstallation")
    assert panel is not None
    labels = "\n".join(label.text() for label in panel.findChildren(QLabel))
    for expected in (
        "B19 · Uncut wing model", "Motor station  (394.7, 0.0, 16.0) mm",
        "Thrust point  (427.0, 0.0, 16.0) mm", "Disc station  (427.0, 0.0, 16.0) mm",
        "254 mm · nominal zero-thickness disc", "Motor envelope 378.9–404.9 mm",
        "Root chord 0.0–480.0 mm", "Disc sweep 427.0 mm",
        "Motor possible overlap · Disc possible overlap",
        "Motor relief and propeller cutout are unresolved",
        "15 mm disc clearance in final CAD after cutting", "W9 open · W10 open",
    ):
        assert expected in labels
    assert detail.horizontalScrollBar().maximum() == 0
    assert detail.verticalScrollBar().maximum() > 0
    assert panel.height() >= panel.layout().heightForWidth(panel.width())
    assert ARCHIVED_M3.read_bytes() == original


@pytest.mark.parametrize("summary", [False, True])
def test_standalone_installation_with_partial_data(qt, tmp_path, summary):
    from PySide6.QtWidgets import QLabel, QWidget
    from planeopt.gui.runindex import RunSummary
    from planeopt.gui.views import DetailView

    archived = json.loads(gzip.decompress(ARCHIVED_M3.read_bytes()))
    solver = archived["mission_result"]["identity_data"]["solver"]
    solver["installation"]["motor"] = ["invalid"]
    solver["installation"]["propeller_disc"]["sweep_x_bounds_m"] = [float("nan"), 0.427]
    solver["installation"]["cutout"]["required_disc_clearance_mm"] = True
    data = {"identity_data": {"solver": solver}}
    detail = DetailView()
    if summary:
        (tmp_path / "run.json").write_text(json.dumps(data), encoding="utf-8")
        detail.show_run(RunSummary(path=tmp_path, stamp="B19"))
    else:
        path = tmp_path / "result.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        detail.show_mission_result(path)
    panel = detail.findChild(QWidget, "savedInstallation")
    assert panel is not None
    labels = "\n".join(label.text() for label in panel.findChildren(QLabel))
    assert "Motor station  Unavailable" in labels
    assert "Disc station  (427.0, 0.0, 16.0) mm" in labels
    assert "Disc sweep Unavailable" in labels
    assert "disc clearance in final CAD" not in labels


@pytest.mark.parametrize("data", [
    {"aircraft": "another-aircraft", "geometry": {"motor_station_xyz_m": [1, 2, 3]}},
    {"mission_result": {"identity_data": {"solver": {"installation": ["bad record"]}}}},
    {"mission_result": {"identity_data": {"solver": {"installation": {"motor": "bad record"}}}}},
])
def test_missing_or_invalid_installation_has_no_section(qt, tmp_path, data):
    from PySide6.QtWidgets import QWidget
    from planeopt.gui.views import DetailView

    path = tmp_path / "result.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    detail = DetailView()
    detail.show_mission_result(path)
    assert detail.findChild(QWidget, "savedInstallation") is None
