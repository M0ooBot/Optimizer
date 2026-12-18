"""Fixed-command profile derivative provenance and reuse across mission batches."""

from copy import deepcopy
import json
from math import cos, radians, sin
from pathlib import Path

import numpy as np
import pytest

from planeopt.fw_successor_derivatives import METHOD, derivative_policy
from planeopt.fw_successor_mission import (
    _cruise_stability, build_roster, fingerprint, merge_mission_batches, observation_summary, run_mission,
)
from planeopt.fw_successor_stability_view import read_cruise_stability_evidence


FIXTURE = Path(__file__).resolve().parents[1] / "docs/studies/fw-integration/m0/plan-b19.json"
RAW = dict(CYb=-.2, CYp=.01, CYr=.04, Clb=-.05, Clp=-.4, Clr=.04, Cnb=.039, Cnp=-.05, Cnr=-.04)
DELTA = dict(CYb=-.01, CYp=.001, CYr=-.004, Clb=-.004, Clp=-.006, Clr=-.002, Cnb=.005, Cnp=.001, Cnr=-.006)
CASE = "warm-expected.cruise.pack_forward.off"


class Model:
    quantities = dict(lateral_directional=dict(cn_beta_min=.04, avl_band=.25),
                      lateral_modes=dict(dutch_roll_damping_min=.08, spiral_time_to_double_min=20., avl_band=.25))

    def __init__(self, missing=None):
        self.mission_bindings = dict(profile_derivatives=derivative_policy())
        self.missing = missing
        self.calls = 0
        self.snapshots = []

    @property
    def counts(self):
        return dict(operating_points=self.calls, native_invocations=self.calls, process_starts=self.calls)

    def checkpoint_derivatives(self, batch, *, pending_sign):
        self.snapshots.append((pending_sign, batch))

    def trim(self, condition, mode, initial):
        self.calls += 1
        return self._state(condition)

    def evaluate(self, condition, *, alpha_deg, elevator_deg, aileron_deg, gamma_deg, thrust_n,
                 p_rad_s, r_rad_s, beta_deg):
        assert (alpha_deg, elevator_deg, aileron_deg, gamma_deg, thrust_n) == (8., -2., 0., 0., .3)
        assert condition["native_reference_xyz_m"] == condition["cg_xyz_m"]
        self.calls += 1
        c, s = cos(radians(alpha_deg)), sin(radians(alpha_deg))
        scale = 1.25 / (2 * condition["speed_m_s"])
        p = scale * (c*p_rad_s + s*r_rad_s)
        r = scale * (-s*p_rad_s + c*r_rad_s)
        if self.missing == "deadline" and r < -.001:
            self.cutoff = 0.
            raise TimeoutError("interrupted")
        return self._state(condition, radians(beta_deg), p, r)

    def _state(self, condition, b=0., p=0., r=0.):
        cg = condition["cg_xyz_m"]
        point = condition.get("native_reference_xyz_m", cg)
        q_area = .5 * condition["atmosphere"]["density_kg_m3"] * condition["speed_m_s"]**2 * .3
        c, s = cos(radians(8)), sin(radians(8))

        def loads(terms):
            y, l, n = [q_area * sum(terms[key+axis] * x for axis, x in zip("bpr", (b, p, r), strict=True))
                       for key in ("CY", "Cl", "Cn")]
            return [0., y, 0.], [1.25 * (c*l - s*n), 0., 1.25 * (s*l + c*n)]

        force, moment = loads(RAW)
        drag, torque = loads(DELTA)
        valid = not (self.missing == "b" and b > .001 or self.missing == "r" and r > .001)
        avl = dict(source_sha256={"body.txt": str(self.calls)},
                   reference=dict(point_geometry_m=point, actual_cg_geometry_m=cg,
                                  dimensions=dict(area_m2=.3, span_m=1.25, chord_m=.25)),
                   stability=dict(coefficients=dict(RAW, CLa=4., Cma=-.4)),
                   force=dict(body_n=force), moment=dict(body_about_cg_nm=moment))
        profile = dict(schema="fw-successor-profile-v2", status="complete" if valid else "unsupported",
                       coverage=dict(complete=valid),
                       strips=[] if valid else [dict(strip_id=1, reason="test gap")], reference_xyz_m=cg,
                       force_body_n=drag, moment_body_about_cg_nm=torque)
        return dict(status="supported", alpha_deg=8., elevator_deg=-2., aileron_deg=0., gamma_deg=0.,
                    thrust_n=.3, avl=avl, profile=profile, state_id=self.calls)


@pytest.fixture
def mission():
    return json.loads(FIXTURE.read_text())


def run(mission, evaluator, *cases, **kwargs):
    return run_mission(mission, evaluator, scope=set(cases or [CASE]), inertia=lambda _: np.diag([.04, .02, .05]),
                       **kwargs)


def test_all_terms_at_nonzero_incidence_and_saved_links(mission):
    model = Model()
    batch = run(mission, model)
    row = batch["records"][CASE]
    derivatives = row["profile_derivatives"]
    assert derivatives["raw"] == RAW
    assert derivatives["avl_fd"] == pytest.approx(RAW)
    assert derivatives["increment"] == pytest.approx(DELTA)
    assert derivatives["combined"] == pytest.approx({name: RAW[name]+DELTA[name] for name in RAW})
    assert row["checks"]["W6"]["evidence"]["expected_status"] == "pass"
    assert len(row["checks"]["W12"]["evidence"]["sensitivity"]) == 8
    assert row["counts"]["profile_signed_points"] == 6
    summary = batch["report"]["cruise_stability"]["W6"]["cases"][CASE]
    assert summary["method"] == METHOD
    for name, pointer in summary["evidence_links"].items():
        data = read_cruise_stability_evidence(batch, pointer)
        if name == "derivatives":
            assert data == derivatives["combined"]
    stale = deepcopy(batch)
    stale["records"][CASE]["profile_derivatives"]["combined"]["Cnr"] *= 2
    with pytest.raises(ValueError, match="digest"):
        merge_mission_batches(mission, [stale], require_complete=False)


@pytest.mark.parametrize("gap,calls", [("b", 7), ("r", 7), ("deadline", 6)])
def test_partial_support_retained_on_failure(mission, gap, calls):
    model = Model(gap)
    record = run(mission, model)["records"][CASE]
    assert record["checks"]["W12"]["assessment"] == "unresolved"
    assert (record["checks"]["W6"]["assessment"] == "unresolved") == (gap == "b")
    assert record["counts"]["operating_points"] == calls
    assert record["state"]["status"] == "supported"
    assert record["profile_derivatives"]["signs"]["b+" if gap == "b" else "r+"]["reason"]
    label, partial = model.snapshots[-3]
    assert label == "r-"
    snapshot = merge_mission_batches(mission, [partial], require_complete=False)
    assert snapshot["records"][CASE]["counts"]["profile_signed_points"] == 4


@pytest.mark.parametrize("grid_first", [False, True])
@pytest.mark.parametrize("routine", [False, True])
def test_distinct_trim_and_derivative_producers(mission, grid_first, routine):
    forward = next(p for p in mission["primary"]["placements"] if p["id"] == mission["forward"])
    grid = next(p for p in mission["primary"]["placements"] if p["id"] == mission["grid"][0])
    grid.update({k: v for k, v in forward.items() if k != "id"})
    grid_id = f"warm-expected.grid.{grid['id']}.off"
    first, second = (grid_id, CASE) if grid_first else (CASE, grid_id)
    model = Model()
    a = observation_summary(run(mission, model, first, routine=routine))
    b = run(mission, model, second, prior=a, routine=routine)
    assert model.calls == 7
    assert b["records"][second]["counts"].get("operating_points", 0) == (6 if grid_first else 0)
    for order in ((a, b), (b, a)):
        batch = merge_mission_batches(mission, order, require_complete=False, routine=routine)
        row = batch["records"][CASE]
        assert row["observation_hashes"] == batch["records"][grid_id]["observation_hashes"]
        assert row["profile_derivatives"]["producer"] == CASE
        assert row["profile_derivatives"]["increment"] == pytest.approx(DELTA)
        assert row["checks"]["W6"]["assessment"] == "marginal"
        assert len(row["checks"]["W12"]["evidence"]["sensitivity"]) == 8
    assert model.calls == 7


@pytest.mark.parametrize("field,pattern", [("native_reference_xyz_m", "installed CG"),
                                            ("r_rad_s", "bound step"), ("missing", "roster")])
def test_merge_checks_signed_provenance_independently_of_transport_hash(mission, field, pattern):
    batch = run(mission, Model())
    row = batch["records"][CASE]
    evidence = row["profile_derivatives"]
    if field == "missing":
        del evidence["signs"]["r-"]
    else:
        evidence["signs"]["r-"][field] = [5., 0., .2] if field == "native_reference_xyz_m" else 0.
    for key in ("W6", "W12"):
        row["checks"][key]["profile_derivatives_sha256"] = fingerprint(evidence)
    with pytest.raises(ValueError, match=pattern):
        merge_mission_batches(mission, [batch], require_complete=False)


def test_powered_override_prevents_trim_and_derivative_reuse(mission):
    primary = next(row for row in build_roster(mission) if row["id"] == CASE.removesuffix("off") + "level")
    alternate = dict(primary, id="alternate-voltage", condition=dict(primary["condition"], open_circuit_v=10.))
    model = Model()
    batch = run(mission, model, primary["id"], alternate["id"], roster=[primary, alternate])
    assert model.calls == 14
    for key, record in batch["records"].items():
        assert record["execution"] == "dispatched"
        assert record["profile_derivatives"]["producer"] == key


def test_off_cg_baseline_reacquired_once_and_reused(mission):
    row = next(r for r in build_roster(mission) if r["id"] == CASE)
    row["condition"]["native_reference_xyz_m"] = [.2, .1, .0]
    alias = dict(row, id="matching-cruise")
    model = Model()
    batch = run(mission, model, CASE, alias["id"], roster=[row, alias])
    source, reused = batch["records"].values()
    assert model.calls == 8
    assert source["counts"]["profile_baseline_points"] == 1
    assert source["profile_derivatives"]["baseline"]["native_reference_xyz_m"] == row["condition"]["cg_xyz_m"]
    assert source["profile_derivatives"] == reused["profile_derivatives"]
    assert reused["counts"] == {}


@pytest.mark.parametrize("gap", ["profile", "budget", "thrust"])
def test_only_supported_trim_or_verified_maximum_thrust_runs_signed_work(mission, gap):
    class Incomplete(Model):
        def trim(self, condition, mode, initial):
            state = super().trim(condition, mode, initial)
            if gap == "profile":
                state["profile"].update(status="unsupported", coverage=dict(complete=False))
            return dict(state, status="unresolved", aero_status="supported", insufficient_thrust=gap == "thrust")

    model = Incomplete()
    case = CASE.removesuffix("off") + "level"
    batch = run(mission, model, case)
    row = batch["records"][case]
    if gap == "thrust":
        assert model.calls == 7
        assert row["checks"]["W6"]["conditional"]
    else:
        assert model.calls == 1 and "profile_derivatives" not in row
    for requirement in ("W6", "W12"):
        summary = batch["report"]["cruise_stability"][requirement]
        assert summary["cases"][case]["assessment"] == "unresolved"


def test_replay_uses_saved_tables_or_marks_missing_corrected_evidence(mission):
    model = Model()
    row = run(mission, model)["records"][CASE]
    with_evidence = _cruise_stability(row, row["state"], model.quantities, None, None)
    assert with_evidence["W6"] == row["checks"]["W6"]
    del row["profile_derivatives"]
    no_evidence = _cruise_stability(row, row["state"], model.quantities, None, None)
    assert no_evidence["W6"]["assessment"] == "unresolved"
    assert model.calls == 7
