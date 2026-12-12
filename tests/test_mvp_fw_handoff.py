"""Exercise production must aggregation with controlled passing solver evidence."""

from types import SimpleNamespace

import pytest

from planeopt import mvp_evaluate, mvp_fw_study
from planeopt.mvp_inputs import MassResult
from test_fw_bundle_contract import EXAMPLE
from test_mvp_fw_service import CATALOG, fw_design


def test_flying_wing_handoff_has_bounded_cg_and_only_designer_signoff_open(fw_design, monkeypatch):
    root = mvp_evaluate.read_candidate(fw_design / "geometry" / EXAMPLE.name).bare_airplane.wings[0].xsecs[0]
    inertia = ((.028, 0., .001), (0., .012, 0.), (.001, 0., .037))

    def installed_mass(inputs, case, *, mass_level, **kwargs):
        mass = {"low": .68, "expected": .70, "high": .72}[mass_level]
        cg_x = float(root.xyz_le[0]) + {"pack_forward": .100, "pack_aft": .105}[case]
        return MassResult(mass, (cg_x, 0., 0.), (), (), inertia)

    class ControlledTrim:
        def __init__(self, avl, airplane, atmosphere, installation, **kwargs):
            self.airplane = airplane
            self.atmosphere = atmosphere

        def trim(self, speed, mass, cg, thrust, *, climb=False):
            return dict(speed_ms=speed, cg_xyz_m=cg, mass_kg=mass, deflection_deg=-3.,
                        alpha_deg=3., static_margin=.09, aircraft_cl=.4,
                        climb_angle_deg=12., climb_rate_ms=1.75, avl=dict(
                            alpha=3., CYb=-.3, CYp=0., CYr=.1, Clb=-.08, Clp=-.6, Clr=.01,
                            Cnb=.13, Cnp=-.04, Cnr=-.25,
                        ))

        def coefficients(self, speed, cg, alpha, pitch, *, roll, helix, cl):
            return dict(Cl=.02 * roll - helix, Cl_roll=.02)

    power = {"motor_thrusts_n": [5.], "chemical_power_w": 32., "violations": []}
    unit = SimpleNamespace(operating_point=lambda *args, **kwargs: power, reserve_energy_wh=6.)
    motor = ((-1., 0., 0.), (.2, 0., 0.))
    monkeypatch.setattr(mvp_evaluate, "_power_installation", lambda *args: (lambda _: unit, {}, None, (motor,)))
    monkeypatch.setattr(mvp_evaluate, "evaluate_mass", installed_mass)
    for check in ("print_fit", "spar_verdict", "envelope_verdict"):
        monkeypatch.setattr(mvp_evaluate, check, lambda *args, **kwargs: (True, "Controlled CAD evidence", {}))
    monkeypatch.setattr(mvp_fw_study, "FlyingWingAVL", lambda candidate, _: SimpleNamespace(airplane=candidate.airplane))
    monkeypatch.setattr(mvp_fw_study, "AVLTrimModel", ControlledTrim)
    monkeypatch.setattr(mvp_fw_study, "_cruise_power", lambda model, unit, sample, watts: {**sample, "power": power})
    monkeypatch.setattr(mvp_fw_study, "wing_stall", lambda *args, **kwargs: dict(
        v_stall_ms=7., cl_at_first_section_stall=1., critical_semispan_fraction=.3,
        critical_station={"airfoil": "controlled section"}, critical_y=.15, elevon_section_lift_fraction=.65,
    ))
    # Diagnostic-only solvers do not vote on any of the governing finned checks.
    def ll_diagnostics(*args, same_geometry, **kwargs):
        return dict(valid=False, same_geometry=same_geometry, meshes=[
            dict(strips_per_interval=strips, valid=False, reason="Controlled diagnostic gap")
            for strips in ((8, 16) if same_geometry else (8,))
        ])

    monkeypatch.setattr(mvp_fw_study, "ll_comparison", ll_diagnostics)
    monkeypatch.setattr(mvp_fw_study, "span_loading", lambda *args: {})
    monkeypatch.setattr(mvp_fw_study, "ll_elevon_roll", lambda *args: {})

    result = mvp_evaluate.evaluate(fw_design, EXAMPLE.name, None, None, CATALOG)
    musts = {key: row["status"] for key, row in result["requirements"].items() if row["type"] == "must"}
    assert musts == {**{f"W{i}": "passes" for i in (*range(1, 10), 12)}, "W10": "open"}, {
        key: result["requirements"][key]["reason"] for key, status in musts.items() if status != "passes"
    }
    assert all(row["status"] == "passes" for row in result["library_checks"].values())
    assert result["requirements"]["W4"]["full_roll_deg"] == pytest.approx(15.)
    launch = result["requirements"]["W10"]
    assert "designer approval" in launch["reason"]
    assert len(launch["cases"]) == 2
    for day in launch["cases"]:
        assert {key: check["status"] for key, check in day["screens"].items()} == {
            "launch_speed": "pass", "thrust_to_weight": "pass", "climb_rate": "pass",
        }
        assert {key: (check["value"], check["limit"]) for key, check in day["screens"].items()} == {
            "launch_speed": (pytest.approx(8.4), 10.), "thrust_to_weight": (pytest.approx(5. / .7 / 9.80665), .5),
            "climb_rate": (1.75, 1.5),
        }
    assert result["primary_measure"]["eligibility"] == "open"
    assert result["primary_measure"]["blockers"] == ["W10"]
    assert ("The tmotor-mn2806-evo-650 current and power limits are the maker's 180 s ratings, not continuous ratings"
            in result["not_checked"])
    cg = result["recommended_cg"]
    assert cg["status"] == "bounded"
    assert (cg["min_mm"], cg["station_mm"], cg["max_mm"]) == pytest.approx((100., 102.5, 105.))
    assert cg["verified_station_count"] >= 11
    assert cg["flight_release_status"] == "pending"
    assert cg["flight_release_blockers"] == ["W10"]
