from copy import deepcopy
from math import fsum

import pytest

from tools.fw_m8.physics import (
    audit_bare, audit_public_cruise, bare_capture, check_bare_deck,
    check_installed_context, check_native_capture, moment_at, recompute_mass,
)


@pytest.fixture(scope="module")
def bare():
    return bare_capture()


def verify(bare, loads):
    artifacts, record = bare
    geometry = record["geometry"]
    ref = geometry["reference_dimensions"]
    condition = geometry["condition"]
    return check_native_capture(artifacts, loads, (ref["area_m2"], ref["chord_m"], ref["span_m"]),
                                (0, 0, 0), density=condition["density_kg_m3"], speed=condition["speed_ms"])


def test_public_native_and_mass_positive_control():
    report = audit_bare()
    assert report["strip_count"] == 308
    assert report["lift_n"] == pytest.approx(1.87759524436504, abs=1e-8)
    assert report["moment_about_reference_nm"][1] == pytest.approx(-.4333, abs=1e-4)
    assert report["mass_kg"] == pytest.approx(.9191957731673265)
    assert report["cg_xyz_m"][0] == pytest.approx(.3064936194080153)
    assert report["component_inertia_available"] is False


def test_signed_control_gain_from_native_deck(bare):
    artifacts, record = bare
    changed = artifacts["airplane.avl"].replace(b"roll -1 ", b"roll 1 ", 1)
    with pytest.raises(ValueError, match="signed roll gain"):
        check_bare_deck(changed, record["geometry"])


def test_shared_hinge_axis_rotation_rejected(bare):
    artifacts, record = bare
    changed = artifacts["airplane.avl"].decode().splitlines()
    for index, line in enumerate(changed):
        fields = line.split()
        if fields and fields[0] in {"pitch", "roll"}:
            fields[3:6] = ["0", "0", "1"]
            changed[index] = " ".join(fields)
    with pytest.raises(ValueError, match="signed hinge axis"):
        check_bare_deck("\n".join(changed).encode(), record["geometry"])


def test_stale_same_size_section_geometry_from_public_deck(bare):
    artifacts, record = bare
    geometry = deepcopy(record["geometry"])
    geometry["surfaces"][0]["sections"][3]["chord_m"] *= .98
    with pytest.raises(ValueError, match="deck section"):
        check_bare_deck(artifacts["airplane.avl"], geometry)


@pytest.mark.parametrize("damage", ["swap", "sign", "stale-boundary", "missing", "duplicate"])
def test_native_per_strip_mapping_rejects_bad_publication(bare, damage):
    _, record = bare
    loads = deepcopy(record["loads"])
    strips = loads["strips"]
    first, second = strips[130:132]
    if damage == "swap":
        before = fsum(row["force_body_n"][2] for row in strips)
        for field in ("force_body_n", "force_wind_n"):
            first[field], second[field] = second[field], first[field]
        assert fsum(row["force_body_n"][2] for row in strips) == before
    elif damage == "sign":
        first["force_body_n"][2] *= -1
    elif damage == "stale-boundary":
        first["edge_end_xyz_m"][1] += .0003
    elif damage == "missing":
        strips.pop()
    else:
        strips[-1] = first
    with pytest.raises(ValueError, match="saved body force|saved edge_end|missing|duplicate"):
        verify(bare, loads)


def test_saved_totals_must_match_raw_moments_and_forces(bare):
    _, record = bare
    loads = deepcopy(record["loads"])
    loads["totals"]["moment_body_about_reference_nm"][1] *= -1
    with pytest.raises(ValueError, match="saved moment about reference"):
        verify(bare, loads)


def test_public_cruise_arithmetic_and_legacy_propulsion_conflict():
    report = audit_public_cruise()
    assert len(report["cruise"]) == 24
    assert len(report["installed_context_failures"]) == 12
    assert all(case.endswith(".level") for case in report["installed_context_failures"])
    warm = report["cruise"]["warm-high.cruise.pack_aft.off"]
    cold = report["cruise"]["cold-low.cruise.pack_forward.level"]
    assert warm["strip_count"] == cold["strip_count"] == 380
    assert abs(warm["pitch_nm"]) <= .0003
    assert abs(cold["axial_n"]) <= .01
    assert all(row["W6"] == "fail" for row in report["cruise"].values())


def test_public_dynamics_against_native_derivatives():
    pytest.importorskip("numpy")
    report = audit_public_cruise(dynamics=True)
    assert all(row["W12_nominal"] == "fail" and row["root_error_per_s"] < 1e-5
               for row in report["cruise"].values())
    assert report["cruise"]["warm-high.cruise.pack_aft.off"]["damping"] == pytest.approx(.01811938777)


def test_installed_thrust_requires_matching_mode_and_delivered_force():
    level = {"status": "supported", "mode": "level", "thrust_n": .5,
             "power": {"thrust_n": .5, "motor_thrusts_n": [.5], "violations": []},
             "condition": {"power_mode": "off", "thrust_n": 0}}
    with pytest.raises(ValueError, match="context says off for level"):
        check_installed_context("level", level)
    level["installed_condition"] = {"power_mode": "level", "thrust_n": .5}
    check_installed_context("level", level)
    level["power"]["motor_thrusts_n"] = [.8, -.3]
    with pytest.raises(ValueError, match="delivered channel thrust"):
        check_installed_context("level", level)
    off = {"status": "supported", "mode": "off", "thrust_n": 0,
           "condition": {"power_mode": "off", "thrust_n": 0}}
    check_installed_context("off", off)
    off["power"] = level["power"]
    with pytest.raises(ValueError, match="publishes an operating point"):
        check_installed_context("off", off)


def test_signed_moment_transfer_and_parallel_axis():
    # A forward thrust line 20 mm above the CG contributes a nose-down moment.
    assert moment_at((0, 0, 0), (.5, 0, 0), (.4, 0, .02), (.3, 0, 0)) == (0, -.01, 0)
    local = [[.1, 0, 0], [0, .1, 0], [0, 0, .1]]
    components = [
        {"component_id": "A", "mass_kg": 1, "mass_centre_xyz_m": [0, 0, 0], "central_inertia_kg_m2": local},
        {"component_id": "B", "mass_kg": 1, "mass_centre_xyz_m": [.2, 0, 0], "central_inertia_kg_m2": local},
    ]
    mass, cg, tensor = recompute_mass(components)
    assert mass == 2 and cg == (.1, 0, 0)
    assert [tensor[i][i] for i in range(3)] == pytest.approx([.2, .22, .22])
    del components[1]["central_inertia_kg_m2"]
    assert recompute_mass(components)[2] is None
