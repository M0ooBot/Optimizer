from argparse import Namespace
from copy import deepcopy
import json

import pytest

from tools.fw_m3_benchmark import DEFAULT_MISSION, SOURCE_AVL_SHA256
from tools.fw_m3_mesh import ORDER, local_paths, portable, portable_stamp, timing_cases, verify_state
from tools.fw_m3_mesh_compare import fixed_command, mesh_roster, points, retrims, verdict


def test_b19_mesh_roster_and_timing_controls():
    mission = json.loads(DEFAULT_MISSION.read_bytes())
    rows = mesh_roster(mission)
    assert len(rows) == 21
    assert [key for key, row in rows.items() if row["withheld"]] == [
        "warm-expected.fast.off", "warm-expected.fast.level", "warm-expected.grid.grid-4.off",
    ]
    rolls = [row for row in rows.values() if row["phase"] == "roll"]
    assert {(row["condition"]["speed_m_s"], row["sign"], row["edge"]) for row in rolls} == {
        (speed, sign, edge) for speed in (8, 10) for sign in (-1, 1) for edge in ("low", "nominal", "high")
    }
    timing = timing_cases(mission)
    assert len(timing) == 4
    assert {(row["command"]["aileron_deg"], row["command"]["p_rad_s"]) for row in timing.values()} == {
        (0., 0.), (-4., -1.2), (4., 1.2),
    }
    assert [arms for _, arms in ORDER] == [(12, 6), (12, 6), (6, 12), (12, 6)]


def state():
    return dict(
        status="supported", alpha_deg=4., elevator_deg=2., aileron_deg=0., gamma_deg=0.,
        thrust_n=1., electrical_power_w=100., lift_n=9., moment_body_nm=[0., 0., 0.],
        loads=dict(
            totals=dict(coefficients={"CDff": .01}),
            strips=[dict(strip_id=i, surface="wing", area_m2=.01, chord_m=.1, span_width_m=.1,
                         leading_edge_xyz_m=[0., i/100, 0.], cl_local=.4, cl_normal=.5,
                         force_wind_n=[0., 0., -.1]) for i in range(1, 381)],
        ),
        avl=dict(moment=dict(body_about_cg_nm=[0., 0., 0.]),
                 reference=dict(dimensions=dict(span_m=1.2)),
                 stability=dict(coefficients=dict(CLa=4., Cma=-.5, Cld02=.01))),
        profile=dict(status="unsupported", coverage=dict(missing_strip_ids=[7])),
    )


def test_mesh_bounds_and_support_do_not_cancel_signed_differences():
    reference, sensitivity = state(), state()
    sensitivity["loads"]["strips"][0]["cl_local"] += .2
    sensitivity["loads"]["strips"][1]["cl_local"] -= .2
    sensitivity["avl"]["stability"]["coefficients"]["Cld02"] *= -1
    sensitivity["profile"]["coverage"]["missing_strip_ids"] = [8]
    comparison = points(reference, sensitivity)
    assert comparison["eligibility"] == "fail"
    assert comparison["strips"]["cl_rms"] == pytest.approx(.2 * (2/380)**.5)
    assert comparison["checks"]["Cld02"]["error"] == 2.
    assert comparison["checks"]["support"]["result"] == "fail"
    assert points(reference, deepcopy(reference))["eligibility"] == "pass"
    sensitivity["loads"]["strips"][0]["area_m2"] = .02
    assert points(reference, sensitivity)["strips"]["geometry_matches"] is False
    assert verdict(0., .01, .05, relative=True)["result"] == "unavailable"
    assert verdict(.5, .625, .25, relative=True)["result"] == "pass"


def test_roll_fixed_uses_printed_balanced_observation_and_actual_roll_rate():
    first, balanced = state(), state()
    balanced["aileron_deg"] = 2.34567
    roll = dict(id="roll", phase="roll", mode="roll", checks={}, condition=dict(speed_m_s=8.),
                state=dict(status="supported", assessment="pass", helix=.04,
                           required_roll_deg=2.345672, attempts=[first, balanced]))
    assert fixed_command(roll) == dict(alpha_deg=4., elevator_deg=2., aileron_deg=2.34567,
                                       gamma_deg=0., thrust_n=1., p_rad_s=pytest.approx(.533333333))
    failed = deepcopy(roll)
    failed["state"].update(required_roll_deg=None, assessment="fail")
    assert retrims(roll, failed)["eligibility"] == "fail"


def test_fixed_replay_binds_native_rates_conditions_and_process():
    mission = json.loads(DEFAULT_MISSION.read_bytes())
    key, request = next((key, value) for key, value in timing_cases(mission).items()
                        if ".roll.minus." in key)
    condition = request["condition"]
    command = request["command"]
    captured = state()
    captured.update(counts=dict(process_starts=1, operating_points=1), thrust_n=0.,
                    condition=dict(condition["atmosphere"], speed_ms=8, phase="launch", day="warm",
                                   workbook_case="pack_forward", mass_level="expected"))
    captured["loads"]["state"] = dict(cg_xyz_m=condition["cg_xyz_m"], weight_n=condition["mass_kg"]*9.80665)
    coefficients = captured["loads"]["totals"]["coefficients"]
    coefficients.update(Alpha=command["alpha_deg"], pitch=command["elevator_deg"],
                        roll=command["aileron_deg"], Beta=0., **{"pb/2V": -.09, "qc/2V": 0., "rb/2V": 0.})
    captured["avl"].update(solver=dict(executable_sha256=SOURCE_AVL_SHA256, executable="<stock-avl-3.52>"),
                           mesh=dict(surfaces=[dict(chordwise_panels=12)]))
    native = {"stdout.txt": b"Athena Vortex Lattice\n Program Version  3.52\n"}
    verify_state(key, request, captured, native, 12)
    with pytest.raises(ValueError, match="stock lattice"):
        verify_state(key, request, captured, native, 6)
    coefficients["pb/2V"] = .09
    with pytest.raises(ValueError, match="native commands"):
        verify_state(key, request, captured, native, 12)


def test_portable_mesh_references_and_state_bindings(tmp_path):
    args = Namespace(action="compare", avl=tmp_path / "avl", inputs=tmp_path / "fixture",
                     output=tmp_path / "output", reference=tmp_path / "full-12", sensitivity=tmp_path / "full-6")
    names = local_paths(args)
    stamp = portable_stamp(args, {"command": [str(args.reference), str(args.sensitivity)]}, names)
    assert stamp["command"][-4:] == ["--reference", "<portable-expanded-12>",
                                     "--sensitivity", "<portable-expanded-6>"]
    assert portable({"solver": {"executable": str(args.avl), "executable_sha256": SOURCE_AVL_SHA256},
                     "failure": f"{args.output}/failure.json"}, names) == {
        "solver": {"executable": "<stock-avl-3.52>", "executable_sha256": SOURCE_AVL_SHA256},
        "failure": "<request-output>/failure.json",
    }
