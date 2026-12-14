"""Separate sparse aerodynamic interpolation from the full matched-lift drag calculation."""

from dataclasses import dataclass
from math import log
from time import perf_counter

import numpy as np
from scipy.spatial import Delaunay, QhullError

from tools.aero29.baseline.solvers import StripRun
from tools.aero29.cruise.profiles import ProfileModel

from .avl import FIELDS, NoEvidence


INITIAL = ((0, 0, 0), (6, 0, 0), (10, 0, 0), (6, -7, 0), (6, 8.5, 0), (6, 0, 7))
DRAG_STATES = tuple((alpha, pitch, 0) for alpha in (2, 6, 10) for pitch in (-7, 0, 8.5))
HELD = (
    ("warm", 11.5, 3, -3, 0), ("cold", 12, 8, 4, 0), ("warm", 15, 4, 6, 0),
    ("cold", 14, 5, 0, -4), ("warm", 16, 7, -2, 3),
)
SPEEDS = (10.5, 16.)
FLOORS = dict(CLtot=.001, CXtot=.0003, CYtot=.0003, CZtot=.0003, CDtot=.0002, CDff=.0002,
              Cmtot=.0003, Cltot=.0002, Cntot=.0002)


def basis(alpha, pitch):
    return np.array([1., alpha / 10, pitch / 10, (alpha / 10)**2, (pitch / 10)**2])


def drag_basis(lift, pitch):
    delta = pitch / 10
    return np.array([1., lift, delta, lift**2, lift * delta, delta**2])


class MeasuredDrag:
    def __init__(self, study, ledger):
        self.ledger = ledger
        wing = study.avl.airplane.wings[0]
        self.atmospheres = study.atmospheres()
        self.models = {day: ProfileModel(wing, float(study.setup.candidate.bare_airplane.wings[0].xsecs[-1].xyz_le[1]), air)
                       for day, air in self.atmospheres.items()}
        self.area = float(study.avl.airplane.s_ref)
        self.records = []

    def evaluate(self, day, speed, avl, *, convention="streamwise", scaled=False):
        self.ledger.charge("profile")
        start = perf_counter()
        run = avl["strip_run"]
        air = self.atmospheres[day]
        if scaled:
            # Only nondimensional Mach-zero aerodynamics is shared. Recompute the actual
            # sectional conditions and forces before the attached-polar inversion.
            source_speed = avl["speed"]
            ratio = air.rho * speed**2 / (avl["density"] * source_speed**2)
            columns = dict(run.strips)
            columns["re_streamwise"] = air.reynolds(speed, columns["chord_m"])
            columns["re_perp"] = air.reynolds(speed * columns["v_perp_ratio"], columns["chord_perp_m"])
            columns["lift_N"] = columns["lift_N"] * ratio
            run = StripRun(dict(run.summary, speed_m_s=speed, lift_N=run.summary["lift_N"] * ratio), columns)
        rec = dict(id=avl["id"], day=day, speed=speed, convention=convention, scaled_nondimensional=scaled)
        self.records.append(rec)
        try:
            stats, detail = self.models[day].evaluate(run, convention)
            q_s = .5 * air.rho * speed**2 * self.area
            if abs(avl["total"]["CDvis"]) > 1e-9:
                raise NoEvidence("AVL deck already includes viscous drag")
            rec.update(stats)
            rec["CD"] = None
            if stats["profile_N"] is not None:
                rec["CD"] = stats["profile_N"] / q_s + avl["total"]["CDff"]
            if rec["CD"] is None or rec["CD"] <= 0:
                raise NoEvidence(f"{convention} lift matching missing on {stats['unsupported_strips']} strips")
            rec["status"] = "ok"
            return rec, detail
        except ValueError as error:
            rec.update(status="unresolved", reason=str(error))
            raise NoEvidence(str(error)) from error
        finally:
            rec["elapsed_s"] = perf_counter() - start


@dataclass
class MeshFit:
    weights: np.ndarray
    hull: Delaunay
    fit_residual: float

    def contains(self, cl, pitch):
        return self.hull.find_simplex([cl, pitch / 10], tol=1e-9) >= 0

    def predict(self, cl, pitch):
        if not self.contains(cl, pitch):
            raise NoEvidence("Matched-lift/command query outside the complete-polar hull")
        value = self.weights @ drag_basis(cl, pitch)
        if value <= 0:
            raise NoEvidence("Sparse drag must remain positive")
        return value


class Sparse:
    def __init__(self, avl, drag):
        stamp = perf_counter()
        air = drag.atmospheres["warm"]
        points = dict()
        for alpha, pitch, roll in dict.fromkeys((*INITIAL, *DRAG_STATES)):
            if (alpha, pitch, roll) in INITIAL:
                label = "sparse-attached"
            else:
                label = "sparse-drag"
            state = avl.run(label, air, 12., alpha, pitch, roll,
                            strips=roll == 0 and (alpha, pitch, roll) in DRAG_STATES)
            points[alpha, pitch, roll] = state

        # Group as an explicit exact-count linear system in symmetric inputs.
        commands = [key for key in INITIAL if key[-1] == 0]
        design = np.array([basis(alpha, pitch) for alpha, pitch, _ in commands])
        loads = np.array([[points[key]["total"][field] for field in FIELDS] for key in commands])
        self.load_weights = np.linalg.solve(design, loads)
        dif_ref, dif_active = points[6, 0, 0]["total"], points[6, 0, 7]["total"]
        self.differential = np.array([(dif_active[key] - dif_ref[key]) / 7 for key in FIELDS])
        # Only the odd response can use a signed first derivative. Symmetric
        # moments/lift can have even differential effects, which are held out.
        self.differential[[FIELDS.index(key) for key in ("CXtot", "CZtot", "Cmtot", "CLtot", "CDtot", "CDff")]] = 0.
        self.drag_fits = {}
        self.fit_summary = []
        for day in drag.atmospheres:
            for speed in SPEEDS:
                fine = []
                rejected = []
                for key in DRAG_STATES:
                    try:
                        estimate, _ = drag.evaluate(day, speed, points[key], scaled=True)
                        fine.append((self.coeff(*key)["CLtot"], key[1], estimate["CD"]))
                    except NoEvidence as error:
                        rejected.append(dict(state=key, reason=str(error)))
                summary = dict(day=day, speed=speed, supported=fine, rejected=rejected)
                self.fit_summary.append(summary)
                fit = np.array([drag_basis(cl, pitch) for cl, pitch, _ in fine])
                response = [cd for _, _, cd in fine]
                if len(response) < 6:
                    summary["gap"] = "fewer than six supported points"
                    continue
                weights, _, rank, _ = np.linalg.lstsq(fit, response, rcond=None)
                if rank != 6:
                    summary["gap"] = "drag fit rank deficient"
                    continue
                try:
                    hull = Delaunay([(cl, pitch / 10) for cl, pitch, _ in fine])
                except QhullError as error:
                    summary["gap"] = str(error)
                    continue
                residual = max(abs(fit @ weights - response))
                summary.update(fit_max_abs_CD=residual, weights=weights.tolist())
                self.drag_fits[day, speed] = MeshFit(weights, hull, residual)
        self.build_s = perf_counter() - stamp
        self.reference = avl.ref

    @classmethod
    def restore(cls, saved):
        result = cls.__new__(cls)
        result.fit_summary = saved["fits"]
        result.build_s = saved["build_s"]
        result.reference = tuple(saved["provenance"]["center_of_moment_xyz_m"])
        result.load_weights = np.asarray(saved["load_weights"])
        result.differential = np.asarray(saved["differential"])
        result.drag_fits = {}
        for row in result.fit_summary:
            if "weights" not in row:
                continue
            hull = Delaunay([(cl, pitch / 10) for cl, pitch, _ in row["supported"]])
            result.drag_fits[row["day"], row["speed"]] = MeshFit(
                np.asarray(row["weights"]), hull, row["fit_max_abs_CD"])
        return result

    def predict_slope_drag(self, day, speed, cl, pitch):
        lo, hi = SPEEDS
        if (day, lo) not in self.drag_fits or (day, hi) not in self.drag_fits:
            raise NoEvidence("No complete fits for local drag slopes")
        weight = log(speed / lo) / log(hi / lo)
        row = drag_basis(cl, pitch)
        lower = self.drag_fits[day, lo].weights @ row
        upper = self.drag_fits[day, hi].weights @ row
        return (1 - weight) * lower + weight * upper

    def coeff(self, alpha, pitch, roll=0.):
        return dict(zip(FIELDS, (basis(alpha, pitch) @ self.load_weights + roll * self.differential).tolist()))

    def predict_drag(self, day, speed, cl, pitch):
        lo, hi = SPEEDS
        if not lo <= speed <= hi or (day, lo) not in self.drag_fits or (day, hi) not in self.drag_fits:
            raise NoEvidence("No compatible bracket of complete matched-lift polars")
        lower = self.drag_fits[day, lo].predict(cl, pitch)
        upper = self.drag_fits[day, hi].predict(cl, pitch)
        weight = log(speed / lo) / log(hi / lo)
        return (1 - weight) * lower + weight * upper


def error_summary(predicted, direct, floors):
    comparison = {}
    for key, floor in floors.items():
        value = direct[key]
        delta = predicted[key] - value
        tolerance = max(.01 * abs(value), floor)
        comparison[key] = dict(predicted=predicted[key], direct=value, delta=delta,
                               tolerance=tolerance, passed=bool(abs(delta) <= tolerance))
    return comparison


