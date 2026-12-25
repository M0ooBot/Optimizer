"""Every AVL deck the evaluators write carries one explicit CLAF setting, and results name it."""

import asyncio
from copy import copy
from pathlib import Path

import aerosandbox as asb
import pytest

from planeopt import fw_successor_native, fw_successor_service, fw_trial_client
from planeopt.cli import load_aircraft
from planeopt.fw_successor_mission import fingerprint
from planeopt.fw_successor_routine_bindings import CONFIGURATION, POLICY, RoutineServerSettings
from planeopt.fw_successor_routine_service import _configuration
from planeopt.mvp_controls import (
    AVL_CLAF_ENV, AVL_CLAF_THICKNESS, AVL_CLAF_UNIT, ControlEvaluator, _ExactControlAVL, avl_claf,
)
from planeopt.mvp_evaluate import _model_settings
from planeopt.mvp_fw_avl import FlyingWingAVL
from planeopt.mvp_server import compare, save_run
from test_mvp_fw_flight import WARM, _wing
from test_mvp_server_lifecycle import _hand_launch_record


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def default_setting(monkeypatch):
    monkeypatch.delenv(AVL_CLAF_ENV, raising=False)


def _cards(deck):
    """Return each section's CLAF value, or None for a section without the card."""
    values = []
    for section in deck.split("SECTION\n")[1:]:
        lines = [line.strip() for line in section.splitlines()]
        values.append(float(lines[lines.index("CLAF") + 1].split()[0]) if "CLAF" in lines else None)
    return values


def _tailed(**options):
    """A V-tail aircraft with ailerons, ruddervators and a plain fin that the control lattice passes through."""
    aircraft, _ = load_aircraft(ROOT / "aircraft" / "vtail_sample")
    plane = aircraft.geometry()
    for section in plane.wings[0].xsecs[2:4]:
        section.control_surfaces = [asb.ControlSurface(name="aileron", hinge_point=.75, symmetric=False)]
    plane.wings.append(asb.Wing(name="fin", xsecs=[
        asb.WingXSec(xyz_le=[.9, 0, z], chord=.1, airfoil=asb.Airfoil("naca0012")) for z in (0., .1)
    ]))
    return _ExactControlAVL(airplane=plane, gains={}, op_point=asb.OperatingPoint(velocity=9.1), **options), plane


def _finned_wing(**options):
    """A swept wing whose last interval turns up into a tip fin, with elevons."""
    candidate = _wing(airfoil="mh45")
    wing, = candidate.airplane.wings
    tip = wing.xsecs[-1]
    wing.xsecs.append(asb.WingXSec(xyz_le=[tip.xyz_le[0] + .05, tip.xyz_le[1] + .02, .15], chord=.1,
                                   airfoil=asb.Airfoil("naca0008")))
    avl = FlyingWingAVL(candidate, __file__, **options)
    avl.executable = "avl"
    return avl.analysis(12., WARM.asb(), (.1, 0., 0.), pitch=-2.), candidate.airplane


@pytest.mark.parametrize("build", [_tailed, _finned_wing])
def test_every_section_has_unit_claf_by_default_and_the_airplane_is_untouched(build):
    avl, plane = build()
    deck = avl.write_avl()
    sections = sum(len(surface.xsecs) for surface in avl.airplane.wings)
    assert "CONTROL" in deck
    assert _cards(deck) == [1.] * sections
    # The caller's sections keep AeroSandbox's own rule for any other analysis.
    assert all(asb.AVL not in section.analysis_specific_options and type(avl) not in section.analysis_specific_options
               for surface in plane.wings for section in surface.xsecs)
    assert asb.AVL.default_analysis_specific_options[asb.WingXSec]["cl_alpha_factor"] is None


@pytest.mark.parametrize("build", [_tailed, _finned_wing])
def test_the_thickness_setting_writes_the_stock_deck_exactly(build, monkeypatch):
    avl, _ = build(claf=AVL_CLAF_THICKNESS)
    stock = copy(avl)
    # Without the instance's defaults, AeroSandbox reads its own.
    del stock.default_analysis_specific_options
    deck = avl.write_avl()
    assert deck == stock.write_avl()
    expected = [1 + .77 * section.airfoil.max_thickness() for surface in avl.airplane.wings for section in surface.xsecs]
    assert _cards(deck) == expected and min(expected) > 1.05
    monkeypatch.setenv(AVL_CLAF_ENV, AVL_CLAF_THICKNESS)
    assert build()[0].write_avl() == deck
    # The two decks differ in the CLAF values and nowhere else.
    unit = build(claf=AVL_CLAF_UNIT)[0].write_avl().splitlines()
    changed = [index for index, (new, old) in enumerate(zip(unit, deck.splitlines(), strict=True)) if new != old]
    assert len(changed) == len(expected) and all(unit[index - 1].strip() == "CLAF" for index in changed)


@pytest.mark.parametrize("value", ["1.0", "", "thick", 1])
def test_an_unknown_setting_is_refused(monkeypatch, value):
    with pytest.raises(ValueError, match="CLAF"):
        avl_claf(value)
    monkeypatch.setenv(AVL_CLAF_ENV, str(value) if value != 1 else "2")
    with pytest.raises(ValueError, match="CLAF"):
        _finned_wing()


def test_a_bound_evaluator_keeps_its_setting(monkeypatch):
    evaluator = ControlEvaluator(_tailed()[1], {}, helix_min=.07, sideslip_deg=10., Vv_min=.03)
    monkeypatch.setenv(AVL_CLAF_ENV, AVL_CLAF_THICKNESS)
    _, provenance = evaluator._sample("R7", 9., .6, (.4, 0., 0.), WARM.asb(), lambda run: {})
    assert provenance["claf"] == evaluator.claf == AVL_CLAF_UNIT


def test_results_under_the_two_settings_are_not_interchangeable(tmp_path, monkeypatch):
    def identities():
        model = {"profile": {}}
        record = _hand_launch_record("r" + avl_claf()[0])
        record["comparison_conditions"]["avl_claf"] = avl_claf()
        solver = dict(method="stock AVL direct trim", claf=avl_claf())
        return (_model_settings()["avl"]["claf"], solver, record,
                _configuration(CONFIGURATION, RoutineServerSettings(), {"flow5": None}, model)["fingerprint"])

    unit = identities()
    monkeypatch.setenv(AVL_CLAF_ENV, AVL_CLAF_THICKNESS)
    thickness = identities()
    assert (unit[0], thickness[0]) == (AVL_CLAF_UNIT, AVL_CLAF_THICKNESS)
    assert unit[3] != thickness[3]
    # Neither configuration matches one saved before the setting existed.
    assert fingerprint({"policy": POLICY, "stock_avl_sha256": RoutineServerSettings().avl_sha256, "profile": {},
                        "flow5": None}) not in (unit[3], thickness[3])

    ids = [save_run(tmp_path, result[2], "evaluation")["run_id"] for result in (unit, thickness)]
    with pytest.raises(ValueError, match="differ between evaluations: avl_claf$"):
        compare(tmp_path, ids)

    names = ("engine", "policy", "cg_policy", "design_folder", "revision", "input_hashes", "snapshot_hashes",
             "model_sha256", "fins")
    bound = dict.fromkeys(names, "same")
    parent = dict(kind=fw_successor_service.KIND, schema_version=fw_successor_service.SCHEMA_VERSION,
                  engine=fw_successor_service.ENGINE, policy_version=fw_successor_service.POLICY,
                  cg_policy_version=fw_successor_service.CG_POLICY, bindings=dict(bound, solver=thickness[1]))
    fw_successor_service._parent_matches(parent, dict(bound, solver=thickness[1]))
    for stale in (parent, dict(parent, bindings=dict(bound, solver=dict(method="stock AVL direct trim")))):
        with pytest.raises(ValueError, match="solver"):
            fw_successor_service._parent_matches(stale, dict(bound, solver=unit[1]))


def test_the_trial_client_passes_the_setting_to_its_server(monkeypatch):
    assert AVL_CLAF_ENV not in fw_trial_client.server_environment()
    monkeypatch.setenv(AVL_CLAF_ENV, AVL_CLAF_THICKNESS)
    assert fw_trial_client.server_environment()[AVL_CLAF_ENV] == AVL_CLAF_THICKNESS
