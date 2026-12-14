"""Bounded longitudinal trim and independent full-state guards."""

from dataclasses import dataclass
from math import cos, isfinite, radians, sin
from time import perf_counter

import numpy as np

from planeopt.mvp_flight import GRAVITY, _forward_up

from .avl import NoEvidence, aero_geometry, transfer


@dataclass(frozen=True)
class Case:
    name: str
    day: str
    speed: float
    kg: float
    cg: tuple
    mode: str
    thrust_limit_n: float | None = None


TOLERANCES = np.array([.015, .002, .015])
CHANGES = np.array([.1, .1, .015, .15])


def new_cases(study, saved):
    track = study.installed_cg().tracks
    expected, low, high = (track[level] for level in ("expected", "low", "high"))
    archive = saved["cg_screen"]["stall_guard"]
    cases = []
    for name, speed in (("launch", 1.2 * archive["stall_speed_ms"]), ("cruise", archive["cruise_speed_ms"])):
        cases.extend(Case(f"{name}-{mode}", "warm", speed, expected[0].mass_kg, expected[0].cg_xyz_m, mode)
                     for mode in ("off", "level", "climb"))
    mid = np.mean([item.cg_xyz_m for item in expected], axis=0) + [0., .005, -.005]
    for name, day, speed, kg, xyz in (
        ("cold-high-aft", "cold", 12., high[-1].mass_kg, high[-1].cg_xyz_m),
        ("warm-low-aft-fast", "warm", 16., low[-1].mass_kg, low[-1].cg_xyz_m),
        ("cold-expected-offset", "cold", 14., expected[0].mass_kg, tuple(mid)),
    ):
        cases.extend(Case(f"{name}-{mode}", day, speed, kg, xyz, mode) for mode in ("off", "level"))
    return cases


class Trim:
    def __init__(self, study, sparse, drag, ledger, case, *, drag_shift_cd=0.):
        self.study, self.sparse, self.drag, self.ledger = study, sparse, drag, ledger
        self.case = case
        self.drag_shift_cd = drag_shift_cd
        self.air = drag.atmospheres[case.day]
        plane = study.avl.airplane
        self.qs = .5 * self.air.rho * case.speed**2 * float(plane.s_ref)
        self.chord, self.span = float(plane.c_ref), float(plane.b_ref)
        self.weight = case.kg * GRAVITY
        self.fixed_thrust_n = None
        self.full_power = None
        self.reports = []
        self.eval_count = 0

    def ready(self):
        if self.case.mode == "climb":
            self.full_power = self.study.power_point(self.case.speed, self.air)
            self.fixed_thrust_n = self.full_power["thrust_n"]

    def unpack(self, point):
        a, d = map(float, point[:2])
        if self.case.mode == "off":
            return a, d, 0., 0.
        if self.case.mode == "level":
            return a, d, float(point[2]), 0.
        return a, d, self.fixed_thrust_n, float(point[2])

    def seed(self):
        lift = self.weight / self.qs
        if self.case.mode == "climb":
            return np.array([1.5 + 9. * lift, 5., 12.])
        return np.array([1.5 + 9. * lift, 5.] + ([.6] if self.case.mode == "level" else []))

    def balances(self, point, coeff, cd, ref):
        a, d, thrust, gamma = self.unpack(point)
        force, moment = aero_geometry(coeff, self.qs, self.chord, self.span)
        moment = transfer(force, moment, ref, self.case.cg)
        forces_t, moments_t = self.study.installation.loads(thrust, self.case.cg)
        axial, normal = _forward_up(forces_t.sum(axis=0), a)
        pitch_t = moments_t[:, 1].sum()
        lift = coeff["CLtot"] * self.qs
        drag = None if cd is None else self.qs * cd
        residual = [lift + normal - self.weight * cos(radians(gamma)), moment[1] + pitch_t]
        if cd is not None:
            residual.append(axial - drag - self.weight * sin(radians(gamma)))
        details = dict(alpha_deg=a, pitch_deg=d, thrust_n=thrust, gamma_deg=gamma, lift_n=lift,
                       drag_n=drag, aero_pitch_nm=moment[1], thrust_pitch_nm=pitch_t,
                       thrust_forward_n=axial, thrust_normal_n=normal,
                       drag_shift_cd=self.drag_shift_cd, residuals=residual,
                       cg_xyz_m=self.case.cg, dynamic_area=self.qs)
        return np.array(residual), details

    def approximate(self, point, *, authorize_domain=True):
        self.eval_count += 1
        a, d, _, _ = self.unpack(point)
        coeff = self.sparse.coeff(a, d)
        cd = None
        if self.case.mode != "off":
            if authorize_domain:
                cd = self.sparse.predict_drag(self.case.day, self.case.speed, coeff["CLtot"], d)
            else:
                # An unverified derivative probe can cross the support boundary.
                # It yields a local numerical slope only, never a flight state.
                cd = self.sparse.predict_slope_drag(self.case.day, self.case.speed, coeff["CLtot"], d)
            cd += self.drag_shift_cd
        return self.balances(point, coeff, cd, self.sparse.reference)

    def jacobian(self, point, allow_local=False):
        epsilon = np.array([.001, .001, .0001] if len(point) == 3 else [.001, .001])
        return np.column_stack([
            (self.approximate(point + vec, authorize_domain=not allow_local)[0]
             - self.approximate(point - vec, authorize_domain=not allow_local)[0]) / (2 * epsilon[idx])
            for idx, vec in enumerate(np.diag(epsilon))
        ])

    def step(self, point, residual):
        delta = np.linalg.solve(self.jacobian(point, allow_local=True), residual)
        span = np.array([2., 2., 3.][:len(point)])
        return point - delta / max(1., np.max(np.abs(delta) / span))

    def check_state(self, point):
        a, d, thrust, gamma = self.unpack(point)
        if not (np.isfinite(point).all() and -3 <= a <= 12 and abs(d) <= 12
                and 0 <= thrust <= 30 and -40 <= gamma <= 50):
            raise NoEvidence("Transferred iterate outside the declared angle, command or thrust envelope")

    def predict(self):
        point = self.seed()
        for iteration in range(18):
            self.ledger.charge("attempts")
            self.check_state(point)
            residual, details = self.approximate(point)
            if np.max(np.abs(residual) / TOLERANCES[:len(residual)]) < .001:
                return point, dict(details, iterations=iteration + 1)
            point = self.step(point, residual)
        raise NoEvidence("Sparse Newton iteration limit reached")

    def measure(self, worker, point, *, inject_unsupported=False):
        self.check_state(point)
        a, d, _, _ = self.unpack(point)
        if inject_unsupported:
            raise NoEvidence("Injected failed refinement before AVL dispatch")
        powered = self.case.mode != "off"
        native = worker.run(self.case.name, self.air, self.case.speed, a, d, cg=self.case.cg,
                            strips=powered, stability=True)
        detail = None
        cd = None
        if powered:
            drag, detail = self.drag.evaluate(self.case.day, self.case.speed, native)
            cd = drag["CD"] + self.drag_shift_cd
        error, values = self.balances(point, native["total"], cd, self.case.cg)
        derivatives = native["derivatives"]
        thrust_derivative = self.study.installation.loads(values["thrust_n"], self.case.cg)[0].sum(axis=0)
        lift_slope = derivatives["CLa"] + _forward_up(thrust_derivative, a + 90)[1] / self.qs
        values.update(native_action=native["id"], derivatives=derivatives,
                      static_margin=-derivatives["Cma"] / lift_slope if lift_slope > 0 else None)
        self.reports.append(values)
        return error, values, detail, native

    def operating_evidence(self, values):
        if self.case.mode == "off":
            return {}
        if self.case.thrust_limit_n is not None and values["thrust_n"] > self.case.thrust_limit_n:
            return dict(status="thrust_infeasible", available_thrust_n=self.case.thrust_limit_n,
                        demanded_thrust_n=values["thrust_n"], power_status="intentional cap")
        power = self.full_power if self.case.mode == "climb" else self.study.power.operating_point(
            self.case.speed, self.air, required_thrust_n=values["thrust_n"],
            auxiliary_power_w=self.study.setup.avionics_power_w.expected,
        )
        evidence = {name: power.get(name) for name in (
            "thrust_n", "motor_thrusts_n", "electrical_power_w", "chemical_power_w", "pack_voltage_v",
            "pack_current_a", "propeller_table", "rpm", "violations", "auxiliary_power_w",
        )}
        if power["violations"]:
            return dict(status="thrust_infeasible", power=evidence)
        energy = self.study.power.reserve_energy_wh
        chemical = power.get("chemical_power_w")
        actual = power.get("thrust_n")
        if chemical is None or not isfinite(chemical) or chemical <= 0 or not isfinite(energy) or energy <= 0:
            raise NoEvidence("Operating point has no finite positive chemical power and usable pack energy")
        if actual is None or not isfinite(actual) or abs(actual - values["thrust_n"]) > TOLERANCES[2]:
            raise NoEvidence("Operating point thrust does not match the verified force demand")
        return dict(power=evidence, endurance_min=energy / chemical * 60)

    def run(self, worker, method, *, fail_refinement=False):
        clock = perf_counter()
        start_avl, start_drag, start_attempts = self.ledger.avl, self.ledger.profile, self.ledger.attempts
        result = dict(status="unresolved", iterations=self.reports, refinements=[])
        detail = native = None
        try:
            self.ready()
            if method == "sparse+guard":
                point, estimate = self.predict()
                result["provisional"] = estimate
                limit = 3
            else:
                point, limit = self.seed(), 5
            for iteration in range(limit):
                self.ledger.charge("attempts")
                if fail_refinement and iteration == 1:
                    self.measure(worker, point, inject_unsupported=True)
                residual, values, detail, native = self.measure(worker, point)
                if fail_refinement and iteration == 0:
                    residual = residual + [2 * TOLERANCES[0], 0, 0]
                    result["injection"] = "Added 0.030 N to the guard trigger only"
                if np.max(np.abs(residual) / TOLERANCES[:len(residual)]) <= 1:
                    evidence = self.operating_evidence(values)
                    result.update(status="equilibrium", stop_reason="independent residual within tolerance", **values)
                    result.update(evidence)
                    break
                if iteration + 1 < limit:
                    result["refinements"].append(dict(trigger="direct residual beyond tolerance",
                                                      source=values["native_action"], residuals=residual.tolist()))
                    point = self.step(point, residual)
            else:
                result["stop_reason"] = "direct residual beyond tolerance after bounded corrections"
        except (NoEvidence, np.linalg.LinAlgError, ValueError) as error:
            result["stop_reason"] = str(error)
        result.update(elapsed_s=perf_counter() - clock, avl_calls=self.ledger.avl - start_avl,
                      profile_evaluations=self.ledger.profile - start_drag,
                      attempts=self.ledger.attempts - start_attempts, sparse_residual_evaluations=self.eval_count)
        return result, detail, native



