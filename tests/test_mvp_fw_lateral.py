"""Native AVL acceptance for W6, W12 and the report-only I24 elevon yaw."""

import json
import math
from pathlib import Path
import shutil
from types import SimpleNamespace

import aerosandbox as asb
import numpy as np
import pytest

from planeopt.atmosphere import Atmosphere
from planeopt.mvp_fw_avl import FlyingWingAVL
from planeopt.mvp_fw_lateral import (
    INERTIA_ASYMMETRY_MAX, _lateral_matrix, elevon_yaw, lateral_directional, lateral_modes,
)
from tools.fw_tailless_probe import MAC, S, _fin_at, build, setref


MASS_KG = .70
SPEED_MS = 12.
# Fixed fixture inertia about the CG, in geometry axes (positive x aft, z up).
INERTIA_KG_M2 = ((.028, 0., .001), (0., .012, 0.), (.001, 0., .037))


@pytest.fixture(scope="module")
def avl_fixture():
    executable = shutil.which("avl") or shutil.which(str(Path.home() / ".local/bin/avl"))
    if executable is None:
        pytest.skip("Native AVL executable is required")
    bare = setref(build(fins=False), .10)
    inner, tip = bare.wings[0].xsecs[-2:]
    direction = tip.xyz_le - inner.xyz_le + [.78 * (tip.chord - inner.chord), 0, 0]
    direction /= np.linalg.norm(direction)
    geometry = SimpleNamespace(hinge_fractions=(None, .78, .78), hinge_direction_asb=direction)

    def fixture(airplane, *, fins=True):
        candidate = SimpleNamespace(airplane=airplane, bare_airplane=bare, fw_geometry=geometry)
        return FlyingWingAVL(candidate, executable, fins=fins)

    airplane = setref(build(), .10)
    neutral = fixture(airplane).run(SPEED_MS, asb.Atmosphere(150), (.10, 0, 0), alpha=3)["Xnp"]
    return fixture, (neutral - .08 * MAC, 0., 0.)


def test_directional_stability_requires_avl_with_or_without_fins(avl_fixture):
    fixture, cg = avl_fixture
    # Plan's non-reflexed wing with zero washout used to challenge W3. The
    # two AVL runs share the reference dimensions and operating lift.
    airplane = setref(build(af="naca4412", washout=0), cg[0])
    atmosphere = asb.Atmosphere(150)
    full_solver = fixture(airplane)
    bare = setref(build(fins=False, af="naca4412", washout=0), cg[0])
    bare_solver = fixture(bare)
    with_fins = full_solver.run(SPEED_MS, atmosphere, cg, cl=.33)
    without_fins = bare_solver.run(SPEED_MS, atmosphere, cg, cl=.33)
    failure, reason, detail = lateral_directional(without_fins)
    assert failure is False and "Cn_beta" in reason and "Cn_beta" in detail["nominal_failures"]
    assert with_fins["Cnb"] > without_fins["Cnb"]
    assert bare_solver.airplane.s_ref == full_solver.airplane.s_ref
    assert bare_solver.airplane.b_ref == full_solver.airplane.b_ref
    yaw = elevon_yaw(with_fins)
    assert yaw["Cl_delta_a_per_deg"] == with_fins["Cld02"]
    assert yaw["Cn_delta_a_per_deg"] == with_fins["Cnd02"]
    assert yaw["yaw_sense"] == ("proverse" if with_fins["Cld02"] * with_fins["Cnd02"] > 0 else "adverse")


def test_w6_band_preserves_nominal_pass_vs_open():
    passed, _, detail = lateral_directional(dict(Cnb=.05, Clb=-.1))
    assert passed is None
    assert detail["expected_status"] == "pass" and detail["worst_status"] == "fail"
    assert detail["Cn_beta_band_per_rad"] == pytest.approx((.0375, .0625))
    assert detail["Cl_beta_band_per_rad"] == pytest.approx((-.125, -.075))


def _with_products(xy, yz):
    """The fixture inertia with its lateral products set as fractions of the axes' inertia."""
    inertia = np.array(INERTIA_KG_M2)
    inertia[0, 1] = inertia[1, 0] = xy * math.sqrt(inertia[0, 0] * inertia[1, 1])
    inertia[1, 2] = inertia[2, 1] = yz * math.sqrt(inertia[1, 1] * inertia[2, 2])
    return inertia


def test_w12_neglects_a_small_inertia_asymmetry_and_stays_open_on_a_gross_one():
    derivatives = dict(alpha=3., CYb=-.3, CYp=0., CYr=.1, Clb=-.08, Clp=-.6, Clr=.01, Cnb=.13, Cnp=-.04, Cnr=-.25)
    state = dict(speed=SPEED_MS, density=1.2, mass=MASS_KG, area=S, chord=MAC, span=1.)
    symmetric = lateral_modes(derivatives, inertia=_with_products(0., 0.), **state)
    for products in ((.0099, 0.), (0., -.0099), (-.0099, .0099)):
        passed, reason, detail = lateral_modes(derivatives, inertia=_with_products(*products), **state)
        assert (passed, reason) == symmetric[:2] and passed is not None
        assert detail["expected"] == symmetric[2]["expected"]
        asymmetry = detail["inertia_asymmetry"]
        assert (asymmetry["Ixy_ratio"], asymmetry["Iyz_ratio"]) == pytest.approx(tuple(map(abs, products)))
        assert asymmetry["limit"] == INERTIA_ASYMMETRY_MAX and "neglected" in asymmetry["treatment"]
    for products in ((.0101, 0.), (0., -.0101)):
        passed, reason, detail = lateral_modes(derivatives, inertia=_with_products(*products), **state)
        assert passed is None and "off-centre mass" in reason and "0.0101" in reason
        assert set(detail) == {"inertia_asymmetry"}


def test_neglected_inertia_products_barely_move_the_lateral_modes(avl_fixture):
    """Solve the lateral and short-period motion together, with the products at the limit and without them."""
    fixture, cg = avl_fixture
    atmosphere = Atmosphere.from_pressure_temperature(99500., 293.15)
    airplane = setref(build(), cg[0])
    values = fixture(airplane).run(SPEED_MS, atmosphere.asb(), cg, alpha=5.)
    pressure_area = .5 * atmosphere.rho * SPEED_MS**2 * S
    alpha = math.radians(values["alpha"])
    sine, cosine = math.sin(alpha), math.cos(alpha)
    # Geometry axes to stability axes: reverse x and z, then turn through alpha.
    turn = np.array([[cosine, 0., sine], [0., 1., 0.], [-sine, 0., cosine]]) @ np.diag([-1., 1., -1.])

    def modes(inertia, pitch_stiffness):
        lateral = _lateral_matrix(
            values, speed=SPEED_MS, density=atmosphere.rho, mass=MASS_KG, inertia=np.array(INERTIA_KG_M2),
            area=S, span=airplane.b_ref, alpha=alpha, apparent_mass=np.zeros((3, 3)), apparent_inertia=np.zeros((3, 3)))
        # States: sideslip, roll rate, yaw rate, bank, angle of attack, pitch rate.
        matrix = np.zeros((6, 6))
        matrix[:4, :4] = lateral
        matrix[4, 4:] = -pressure_area * values["CLa"] / (MASS_KG * SPEED_MS), 1.
        matrix[5, 4:] = pressure_area * MAC / INERTIA_KG_M2[1][1] * np.array([
            pitch_stiffness * values["Cma"], values["Cmq"] * MAC / (2 * SPEED_MS)])
        rates = [1, 5, 2]
        symmetric = turn @ np.array(INERTIA_KG_M2) @ turn.T
        matrix[rates] = np.linalg.solve(turn @ inertia @ turn.T, symmetric @ matrix[rates])
        roots = np.linalg.eigvals(matrix)
        wanted = np.linalg.eigvals(lateral)
        return wanted, np.array([roots[np.argmin(abs(roots - root))] for root in wanted])

    # The sweep carries the short-period frequency through the Dutch roll's.
    for pitch_stiffness in (1., *np.linspace(.02, 1.5, 60)):
        for xy in (-INERTIA_ASYMMETRY_MAX, INERTIA_ASYMMETRY_MAX):
            for yz in (-INERTIA_ASYMMETRY_MAX, INERTIA_ASYMMETRY_MAX):
                wanted, coupled = modes(_with_products(xy, yz), pitch_stiffness)
                assert -coupled.real / abs(coupled) == pytest.approx(-wanted.real / abs(wanted), abs=1e-4)
                assert coupled == pytest.approx(wanted, rel=1e-3)


def test_w12_roots_are_invariant_under_a_common_cg_and_cad_datum_shift(avl_fixture):
    fixture, cg = avl_fixture
    atmosphere = Atmosphere.from_pressure_temperature(99500., 293.15)
    roots = []
    masses = []
    for shift in ((0., 0., 0.), (.7, 0., .3)):
        airplane = setref(build(), cg[0])
        for wing in airplane.wings:
            for section in wing.xsecs:
                section.xyz_le = section.xyz_le + np.asarray(shift)
        reference = np.asarray(cg) + shift
        solver = fixture(airplane)
        operating_state = (SPEED_MS, atmosphere.asb(), reference)
        derivatives = solver.run(*operating_state, alpha=2., pitch=-3.)
        _, _, detail = lateral_modes(
            derivatives, speed=SPEED_MS, density=atmosphere.rho, mass=MASS_KG,
            inertia=INERTIA_KG_M2, area=S, chord=MAC, span=airplane.b_ref,
        )
        native = solver.native_eigenvalues(*operating_state, alpha=2., pitch=-3., mass=MASS_KG,
                                           inertia=INERTIA_KG_M2)
        roots.append((detail["expected"]["dutch_roll_frequency_rad_s"],
                      detail["expected"]["dutch_roll_damping_ratio"], sorted(native, key=abs)))
        masses.append(np.asarray(detail["apparent_inertia_per_density"]))
        moved = solver.run(SPEED_MS, atmosphere.asb(), reference + [.05, 0., 0.], alpha=2., pitch=-3.)
        assert not np.allclose(moved["apparent_inertia_per_density"], masses[-1])

    np.testing.assert_allclose(masses[0], masses[1], atol=1e-12)
    assert roots[1][:2] == pytest.approx(roots[0][:2], rel=1e-4)
    assert roots[1][2] == pytest.approx(roots[0][2], rel=1e-4)


@pytest.mark.parametrize("temperature_c", [0, 20], ids=["cold", "warm"])
def test_lateral_modes_follow_native_avl_and_fin_spiral_trends(avl_fixture, temperature_c):
    fixture, cg = avl_fixture
    atmosphere = Atmosphere.from_pressure_temperature(
        float(asb.Atmosphere(150).pressure()), temperature_c + 273.15,
    )
    conditions = SPEED_MS, atmosphere.asb(), cg
    cruise_cl = MASS_KG * 9.81 / (.5 * atmosphere.rho * SPEED_MS**2 * S)
    trials = {}
    for label, cant in (("reference", None), ("up", 75), ("down", -75), ("inboard", 75)):
        airplane = setref(build(), cg[0])
        if cant is not None:
            _fin_at(airplane, cant)
        if label == "inboard":
            for section in airplane.wings[0].xsecs[-2:]:
                section.airfoil = asb.Airfoil("naca4408")
        solver = fixture(airplane)
        derivatives = solver.run(*conditions, cl=cruise_cl)
        _, _, detail = lateral_modes(
            derivatives, speed=SPEED_MS, density=atmosphere.rho, mass=MASS_KG,
            inertia=INERTIA_KG_M2, area=S, chord=MAC, span=airplane.b_ref,
        )
        assert detail["mass_kg"] == MASS_KG and detail["inertia_kg_m2"] == [list(row) for row in INERTIA_KG_M2]
        assert {(sample["derivative"], sample["relative_change"]) for sample in detail["sensitivity"]} == {
            (name, delta) for name in ("Cnb", "Clb", "Cnr", "Clp") for delta in (-.25, .25)
        }
        assert all(sample["value"] == pytest.approx(derivatives[sample["derivative"]] * (1 + sample["relative_change"]))
                   for sample in detail["sensitivity"])
        json.dumps(detail, allow_nan=False)
        expected = detail["expected"]
        trials[label] = expected
        if label == "reference":
            spectrum = solver.native_eigenvalues(
                *conditions, alpha=derivatives["alpha"], mass=MASS_KG, inertia=INERTIA_KG_M2,
            )
            # On the probe, phugoid, Dutch roll and short period are ordered
            # by frequency and separated by several rad/s.
            oscillations = sorted((root for root in spectrum if root.imag > 0), key=abs)
            assert len(oscillations) == 3
            dutch = oscillations[1]
            assert expected["dutch_roll_frequency_rad_s"] == pytest.approx(abs(dutch), rel=.05)
            assert expected["dutch_roll_damping_ratio"] == pytest.approx(-dutch.real / abs(dutch), rel=.05)

    def time_to_double(label):
        spiral = trials[label]["spiral_eigenvalue_per_s"]
        return math.log(2) / spiral if spiral > 0 else math.inf

    assert time_to_double("down") < time_to_double("up") < time_to_double("inboard")
