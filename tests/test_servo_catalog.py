"""The SG90 catalog entry: provenance, simplified geometry and the flying wing's flat servos."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import yaml
from scipy.spatial.transform import Rotation

from planeopt.mvp_inputs import read_workbook

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data/catalog"
ENTRY = json.loads((CATALOG / "sg90.json").read_text(encoding="utf-8"))


def _box(name):
    box = ENTRY["geometry_mm"][name]
    return np.asarray(box["min"]), np.asarray(box["max"])


def test_sg90_source_step_is_committed_with_its_recorded_digest():
    source = ENTRY["geometry_source"]
    step = CATALOG / source["file"]
    assert hashlib.sha256(step.read_bytes()).hexdigest() == source["sha256"]
    assert source["derivation"] == "tools/derive_servo_geometry.py"
    assert (ROOT / source["derivation"]).is_file()


def test_sg90_geometry_is_plain_numbers_that_span_its_envelope():
    geometry = ENTRY["geometry_mm"]
    assert geometry["units"] == "mm"
    low, high = _box("envelope")
    assert high - low == pytest.approx((11.8, 29.92, 32.))
    parts = [_box(name) for name in ("case", "mounting_tabs", "gear_tower")]
    shaft = geometry["output_shaft"]
    radius = shaft["radius"]
    base, tip = np.asarray(shaft["base"]), np.asarray(shaft["tip"])
    assert shaft["direction"] == [0., 1., 0.] and tip[1] > base[1]
    parts.append((base - [radius, 0, radius], tip + [radius, 0, radius]))
    assert np.min([part[0] for part in parts], axis=0) == pytest.approx(low)
    assert np.max([part[1] for part in parts], axis=0) == pytest.approx(high)
    case_low, case_high = _box("case")
    assert (case_low + case_high) / 2 == pytest.approx(0.)  # the frame's origin is the case centre
    assert tip[1] == pytest.approx(high[1]) and base[2] > 0  # shaft at the top, toward +z


def test_sg90_step_derivation_reproduces_the_catalog_numbers():
    pytest.importorskip("cadquery")
    import importlib.util

    spec = importlib.util.spec_from_file_location("derive", ROOT / "tools/derive_servo_geometry.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    measured = module.measure(CATALOG / ENTRY["geometry_source"]["file"])
    assert measured == {key: value for key, value in ENTRY["geometry_mm"].items() if key != "frame"}


def test_flying_wing_servos_are_flat_sg90s_with_their_shafts_outboard():
    design = ROOT / "designs/flying-wing-1"
    intent = yaml.safe_load((design / "intent.yaml").read_text(encoding="utf-8"))
    parts = read_workbook(design / "workbook.xlsx", intent).parts
    shaft_end = np.asarray(ENTRY["geometry_mm"]["output_shaft"]["base"])
    for side, sign in (("left", -1), ("right", 1)):
        servo = parts[f"servo_elevon_{side}"]
        assert servo.mass_model == "catalog" and servo.catalog_id == "sg90"
        assert servo.envelope_xyz_m is None and servo.mass_kg is None
        assert servo.station_xyz_m == pytest.approx((.213, sign * .052, 0.))
        # Workbook axes: x aft, y right, z up; extrinsic rotations about x, then y, then z.
        turn = Rotation.from_euler("xyz", servo.rotation_xyz_deg, degrees=True).as_matrix()
        width, shaft, length = turn.T
        assert abs(width) == pytest.approx((0, 0, 1), abs=1e-12)  # 11.8 mm width vertical
        assert shaft == pytest.approx((0, sign, 0), abs=1e-12)  # output shaft outboard along the span
        assert turn @ shaft_end == pytest.approx((shaft_end[2], sign * shaft_end[1], 0), abs=1e-12)  # shaft aft
    assert ENTRY["mass_kg"]["expected"] == .009
