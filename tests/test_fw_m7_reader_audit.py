"""Independent faults at the saved-reader comparison boundary."""

import json
from pathlib import Path

import pytest

from planeopt.fw_results import inspect_saved
from planeopt.fw_successor_store import save_successor_run
from test_fw_successor_store import _strip


_HASHES = {"sections.json": "a" * 64}


def save_observation(design, run_id, *, fault=None):
    intervals = [(-.5, 0., "wing left"), (0., .5, "wing right")]
    strips = [
        dict(_strip(index), surface=surface, force_wind_n=[0., 0., -.5],
             edge_start_xyz_m=[0., lo, 0.], edge_end_xyz_m=[0., hi, 0.])
        for index, (lo, hi, surface) in enumerate(intervals, start=1)
    ]
    loads = dict(
        support="available", condition=dict(speed_ms=8., power_mode="off", thrust_n=0., fins=False,
                                            pressure_pa=100000., temperature_k=295., density_kg_m3=1.2),
        axes=dict(wind=["along velocity", "right at zero sideslip", "down normal to velocity"],
                  geometry=["aft", "right", "up"]),
        state=dict(alpha_deg=3., pitch_deg=1., roll_deg=0., cg_xyz_m=[.2, 0., 0.]),
        totals=dict(lift_n=1., coefficients=dict(CLtot=.3, Beta=0.)),
        closure=dict(wind_strip_residual_n=[0., 0., 0.], tolerance_n=.0001),
        solver=dict(method="stock AVL direct trim"), strips=strips,
    )
    if fault == "missing-lift":
        del loads["totals"]["lift_n"]
    elif fault == "vector-length":
        loads["state"]["cg_xyz_m"] = [.2, 0.]
    elif fault == "vector-basis":
        loads["axes"]["wind"] = ["along velocity", "right at zero sideslip", "up normal to velocity"]
    result = save_successor_run(
        design, dict(
            kind="fw_successor", run_id=run_id, revision="real-wing",
            geometry=dict(reference_dimensions=dict(area_m2=.2, span_m=1., chord_m=.2),
                          surfaces=[{"name": name} for _, _, name in intervals]),
            bindings=dict(input_hashes=_HASHES),
            cases=[dict(case_id="cruise", status="completed", loads=loads)],
        ), inputs=None, artifacts=None, check=lambda: None, run_id=run_id,
    )
    if fault == "units":
        index = Path(result["result_path"])
        data = json.loads(index.read_bytes())
        curve, = data["cases"][0]["curves"]
        curve["columns"]["force_wind_n"] = "lbf"
        index.write_text(json.dumps(data), encoding="utf8")


@pytest.mark.parametrize(("left", "right", "field", "reason"), [
    (None, None, None, None),
    (None, "missing-lift", "lift_n", "missing_condition"),
    ("missing-lift", "missing-lift", "lift_n", "missing_condition"),
    (None, "vector-length", "axes_reference", "missing_condition"),
    (None, "vector-basis", "reference_frame", "missing_condition"),
    (None, "units", None, "incompatible_force_quantity"),
])
def test_saved_native_load_comparison_rejects_incomplete_or_incompatible_inputs(tmp_path, left, right, field, reason):
    design = tmp_path / "wing"
    design.mkdir()
    save_observation(design, "before", fault=left)
    save_observation(design, "after", fault=right)
    actual = inspect_saved(
        design, "after", "compare_distributions", case_id="cruise", evidence_id="cruise:native-strips",
        other_run_id="before", other_case_id="cruise", other_evidence_id="cruise:native-strips",
        basis="matched_lift",
    )
    if reason is None:
        assert actual["overlay_allowed"]
        assert actual["center_share_delta_pp"] == 0.
        return
    assert not actual["overlay_allowed"]
    assert actual["center_share_delta_pp"] is None
    assert any(gap["reason"] == reason and (field is None or gap.get("field") == field) for gap in actual["gaps"])


@pytest.mark.parametrize("thrust", [0., .554452])
def test_readback_checks_applied_thrust_against_aerodynamic_inputs(thrust):
    from tools.fw_m7_ui_readback import distinct_propulsion

    mode = "level" if thrust else "off"
    aerodynamic = {"speed_ms": 12., "model": "inviscid AVL without propulsion"}
    state = dict(
        aerodynamic_input=aerodynamic, loads={"condition": aerodynamic},
        installed_propulsion={"mode": mode, "thrust_n": thrust, "thrust_body_n": [thrust, 0., 0.]},
        thrust_n=thrust, thrust_body_n=[thrust, 0., 0.],
    )
    point = {"point": {"state": state}}
    assert distinct_propulsion(point)["thrust_n"] == thrust
    aerodynamic.update(power_mode="off", thrust_n=0.)
    with pytest.raises(ValueError, match="Inviscid aerodynamic metadata claims installed thrust or mode"):
        distinct_propulsion(point)
