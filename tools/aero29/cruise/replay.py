"""Replay the production and experimental B19 level-cruise drag paths."""

import argparse
from contextlib import ExitStack
from copy import copy
from functools import cache
from pathlib import Path
import subprocess

import numpy as np
from scipy.optimize import brentq

from planeopt.aero import MVP_LL_RELIABLE_CL
from planeopt.mvp_controls import avl_strip_counts
from planeopt.mvp_flight import GRAVITY, _forward_up
from planeopt.mvp_fw_avl import _STRIPS_PER_HALF, avl_session_scope
from planeopt.mvp_fw_flight import WING_LL_STRIPS
from planeopt.mvp_fw_study import _cruise_power, _duration

from ..baseline.freeze import write_json
from ..baseline.solvers import run_ll, write_strips
from .avl import StripSession
from .pitch import load_study, shared_neutral_pitch
from .profiles import ProfileModel


CONVENTIONS = ("streamwise", "perpendicular")
ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)


class DragRuns:
    """Generate the original AVL operating-state outputs and their external profile budgets."""

    def __init__(self, study, model, cg, output):
        self.study = study
        self.model = model
        self.cg = cg
        self.output = output
        candidate = study.setup.candidate
        self.planes = {"full": model.airplane, "bare": candidate.bare_airplane}
        self.tip = float(candidate.bare_airplane.wings[0].xsecs[-1].xyz_le[1])
        self.profiles = {
            key: ProfileModel(airplane.wings[0], self.tip, model.atmosphere)
            for key, airplane in self.planes.items()
        }
        self.samples = {}
        self.sessions = {}
        self.stack = ExitStack()
        self.data = output / "strip-profile"
        self.data.mkdir(parents=True, exist_ok=True)

    def __enter__(self):
        self.stack.__enter__()
        return self

    def __exit__(self, *exc):
        self.stack.__exit__(*exc)

    def batch(self, geometry, speed, alphas, pitch, *, key, chordwise=12, spanwise=_STRIPS_PER_HALF):
        discretization = geometry, chordwise, spanwise
        if discretization not in self.sessions:
            directory = self.output / "raw-avl" / f"{geometry}-c{chordwise}-s{spanwise}"
            self.sessions[discretization] = self.stack.enter_context(StripSession(
                directory, self.study.setup.candidate, self.planes[geometry], self.model.atmosphere,
                self.cg, self.study.avl.executable, chordwise, spanwise,
            ))
        session = self.sessions[discretization]
        return [session.run(speed, alpha, pitch, key) for alpha in alphas]

    def sample(self, geometry, speed, alpha, pitch):
        condition = geometry, speed, alpha, pitch
        if condition not in self.samples:
            key = f"state-{len(self.samples):03d}"
            run, = self.batch(geometry, speed, (alpha,), pitch, key=key)
            self.samples[condition] = run, key
        return self.samples[condition]

    def budget(self, geometry, run, key, conventions=CONVENTIONS, *, save=True):
        q_s = dynamic_area(self.model, run.summary["speed_m_s"])
        result = dict(run.summary, geometry=geometry,
                      trefftz_induced_N=q_s * run.summary["CD_trefftz"],
                      section_viscous_card_N=q_s * run.summary["CD_viscous"],
                      viscous_interference_N=None, installation_drag_N=None,
                      profiles={})
        if abs(result["section_viscous_card_N"]) > 1e-9:
            raise ValueError("Unexpected AVL viscous drag already in the deck")
        for convention in conventions:
            statistics, strips = self.profiles[geometry].evaluate(run, convention)
            total = statistics["profile_N"]
            if total is not None:
                total += result["trefftz_induced_N"]
            file = self.data / f"{key}-{geometry}-{convention}.csv"
            if save:
                write_strips(file, strips)
            result["profiles"][convention] = {
                **statistics, "drag_N": total, "CD": total / q_s if total is not None else None,
                "profile_strips": f"strip-profile/{file.name}" if save else None,
            }
        return result

    @cache
    def thrust_balance_drag(self, speed, alpha, pitch, convention):
        run, key = self.sample("full", speed, alpha, pitch)
        budget = self.budget("full", run, key, (convention,), save=False)
        drag = budget["profiles"][convention]["drag_N"]
        if drag is None or drag <= 0:
            missing = budget["profiles"][convention]["unsupported_strips"]
            raise ValueError(f"{convention} full-aircraft profile drag unresolved, {missing} unsupported strips")
        return drag


def dynamic_area(model, speed):
    return .5 * model.atmosphere.rho * speed**2 * float(model.airplane.s_ref)


def power_evidence(study, point):
    return {
        "thrust_N": point["thrust_n"], "electrical_power_W": point["electrical_power_w"],
        "chemical_power_W": point["chemical_power_w"], "endurance_min": _duration(study.power, point) / 60,
        "rpm": point["rpm"], "propeller_table": point["propeller_table"],
        "battery_voltage_V": point["pack_voltage_v"], "auxiliary_power_W": point["auxiliary_power_w"],
        "battery_reserve_Wh": study.power.reserve_energy_wh,
    }


def thrust_for_drag(study, model, speed, cg, alpha, drag):
    unit_force = model.installation.loads(1., cg)[0].sum(axis=0)
    forward, _ = _forward_up(unit_force, alpha)
    if forward <= 0 or drag <= 0:
        raise ValueError("Required drag and installed forward thrust must be positive")
    point = study.power.operating_point(
        speed, model.atmosphere, required_thrust_n=drag / forward,
        auxiliary_power_w=study.setup.avionics_power_w.expected,
    )
    if point["violations"]:
        raise ValueError("Cruise power limit: " + ", ".join(point["violations"]))
    return power_evidence(study, point)


def fixed_attitude_power(study, model, speed, cg, alpha, drag, delta_cd):
    if drag is None:
        return None
    output = {}
    for label, delta in (("nominal", 0.), ("minus_delta_CD", -delta_cd), ("plus_delta_CD", delta_cd)):
        test_drag = drag + dynamic_area(model, speed) * delta
        try:
            output[label] = {"status": "ok", "drag_N": test_drag,
                             **thrust_for_drag(study, model, speed, cg, alpha, test_drag)}
        except ERRORS as error:
            output[label] = {"status": "unsupported", "drag_N": test_drag, "reason": str(error)}
    return output


def residuals(model, cg, mass, speed, alpha, thrusts, air, drag):
    forces, moments = model.installation.loads(thrusts, cg)
    forward, up = _forward_up(forces.sum(axis=0), alpha)
    lift, moment = air["lift_N"], air["pitch_Nm"]
    return dict(
        lift_N=lift, aero_pitch_Nm=moment, thrust_forward_N=forward, thrust_normal_N=up,
        thrust_pitch_Nm=float(moments[:, 1].sum()), normal_residual_N=lift + up - mass * GRAVITY,
        pitch_residual_Nm=float(moment + moments[:, 1].sum()),
        axial_residual_N=forward - drag if drag is not None else None,
        speed_m_s=speed,
    )


def production_budget(runs, speed, alpha, pitch):
    model = runs.model
    ll = run_ll(runs.planes["bare"], model.atmosphere, speed, alpha, pitch, runs.cg, spanwise=WING_LL_STRIPS)
    induction = float(ll.strips["inviscid_drag_N"].sum())
    profile = float(ll.strips["profile_drag_N"].sum())
    if not np.isclose(ll.summary["drag_N"], induction + profile, atol=1e-8, rtol=0.):
        raise ValueError("Production LL8 drag does not close its inviscid and profile components")
    if ll.summary["drag_N"] <= 0 or ll.summary["CL"] > MVP_LL_RELIABLE_CL:
        raise ValueError("Production LL8 drag is outside its reliable range")
    return dict(ll.summary, inviscid_drag_N=induction, profile_drag_N=profile,
                geometry="bare", lift_pitch_authority="full AVL",
                tip_blend_fin_profile_N=None, viscous_interference_N=None, installation_drag_N=None)


def fixed_state(runs, mass, state, label, delta_cd, *, evaluate_bare=True, whole_budget=True):
    model, study, cg = runs.model, runs.study, runs.cg
    speed, alpha, pitch = (state[key] for key in ("speed_ms", "alpha_deg", "deflection_deg"))
    point = state.get("power")
    thrusts = point["motor_thrusts_n"] if point else 0.
    full, key = runs.sample("full", speed, alpha, pitch)
    budget = {
        "case": label, "status": "ok", "shared_power": power_evidence(study, point) if point else None,
        "state": dict(speed_m_s=speed, alpha_deg=alpha, elevon_deg=pitch,
                      mass_kg=mass, cg_xyz_m=cg, motor_thrusts_N=thrusts),
        "full_avl": runs.budget("full", full, key),
    }
    if evaluate_bare:
        bare, bare_key = runs.sample("bare", speed, alpha, pitch)
        budget["bare_avl"] = runs.budget("bare", bare, bare_key)
    if whole_budget:
        try:
            budget["production"] = production_budget(runs, speed, alpha, pitch)
        except ERRORS as error:
            budget["production_failure"] = str(error)
    aero = budget["full_avl"]
    methods = {name: values["drag_N"] for name, values in aero["profiles"].items()}
    if "production" in budget:
        methods["production"] = budget["production"]["drag_N"]
    budget["comparison"] = {
        name: dict(
            drag_N=drag, aerodynamic_power_W=speed * drag if drag is not None else None,
            **residuals(model, cg, mass, speed, alpha, thrusts, aero, drag),
            required_power_at_fixed_attitude=fixed_attitude_power(study, model, speed, cg, alpha, drag, delta_cd),
        )
        for name, drag in methods.items()
    }
    return budget


def matched_normal_state(runs, mass, reference):
    """Hold thrust and symmetric command and vary alpha to balance normal force."""
    model, cg = runs.model, runs.cg
    speed, pitch, initial = (reference[key] for key in ("speed_ms", "deflection_deg", "alpha_deg"))
    forces, _ = model.installation.loads(reference["power"]["motor_thrusts_n"], cg)
    force = forces.sum(axis=0)

    def imbalance(alpha):
        air = model.coefficients(speed, cg, alpha, pitch)
        _, up = _forward_up(force, alpha)
        return dynamic_area(model, speed) * air["CL"] + up - mass * GRAVITY

    alpha = brentq(imbalance, initial - .5, initial + .5, xtol=5e-5)
    return {**reference, "alpha_deg": alpha}


def independent_trim(runs, off, convention):
    experimental = copy(runs.model)
    experimental.drag = lambda speed, cg, alpha, pitch, q_s: runs.thrust_balance_drag(
        speed, alpha, pitch, convention,
    )
    return _cruise_power(experimental, runs.study.power, off, runs.study.setup.avionics_power_w.expected)


def polar_sweep(runs, speed, pitch):
    angles = (1.5, 3., 4.5, 6., 7.5)
    output = []
    for geometry in ("bare", "full"):
        batch = runs.batch(geometry, speed, angles, pitch, key=f"polar-v{speed:g}")
        for index, sample in enumerate(batch):
            budget = runs.budget(geometry, sample, f"polar-v{speed:g}-{index}")
            if geometry == "bare":
                try:
                    budget["production"] = production_budget(runs, speed, sample.summary["alpha_deg"], pitch)
                except ERRORS as error:
                    budget["production_failure"] = str(error)
            output.append(budget)
    return output


def production_replay_deltas(frozen, replay):
    """Express the fresh production point in the same variables as the archive."""
    flight = ("alpha_deg", "deflection_deg", "lift_n", "drag_n", "thrust_forward_n",
              "normal_force_residual_n", "pitch_residual_nm", "axial_force_residual_n")
    electrical = ("thrust_n", "electrical_power_w", "chemical_power_w", "pack_voltage_v")
    report = {}
    for label, first, second, fields in (
        ("flight", frozen, replay, flight), ("power", frozen["power"], replay["power"], electrical),
    ):
        report[label] = {key: dict(frozen=first[key], replay=second[key], change=second[key] - first[key])
                         for key in fields}
    return report


def refinements(airplane):
    """Stay below the pinned executable's 5,000-vortex limit."""
    edges = [section.xyz_le for section in airplane.wings[0].xsecs]
    chord, max_vortices = 12, 5_000
    span = int(2 * avl_strip_counts(edges, _STRIPS_PER_HALF).sum())
    chord_refined = max_vortices // span
    span_refined = max(nominal for nominal in range(_STRIPS_PER_HALF, max_vortices // (2 * chord) + 1)
                       if 2 * avl_strip_counts(edges, nominal).sum() * chord <= max_vortices)
    return ((f"chord{chord_refined}", dict(chordwise=chord_refined)),
            (f"span{span_refined}", dict(spanwise=span_refined)))


def run_study(frozen, output, speeds):
    manifest, study, model = load_study(frozen)
    reference = manifest["cruise_reference"]
    archived_off = reference["forward_grid_power_off"]
    archived_on = reference["forward_grid_power_on"]
    mass, cg = archived_off["mass_kg"], archived_off["cg_xyz_m"]
    delta_cd = manifest["holdouts"]["drag_decision_sensitivity_cd"]
    report = dict(
        inputs={
            "frozen_sections_sha256": manifest["geometry"]["sections_sha256"],
            "frozen_input_archive_sha256": manifest["archive_sha256"], "pins": manifest["bindings"],
            "mass_kg": mass, "cg_xyz_m": cg, "density_kg_m3": model.atmosphere.rho,
            "dynamic_viscosity_Pa_s": model.atmosphere.mu,
            "reference_area_m2": model.airplane.s_ref, "reference_chord_m": model.chord,
            "reference_span_m": model.airplane.b_ref, "predeclared_delta_CD": delta_cd,
            "reserve_energy_Wh": study.power.reserve_energy_wh,
            "holdout_speed_m_s": manifest["holdouts"]["cruise_check_speed_m_s"],
        }, cases=[], sweeps=[],
    )


    def capture(label, speed, solve, target="cases"):
        try:
            result = solve()
            if isinstance(result, list):
                report[target].extend(result)
            else:
                report[target].append(result)
        except ERRORS as error:
            result = dict(case=label, speed_m_s=speed, status="unsupported", reason=str(error))
            report[target].append(result)
        write_json(output / "b19-cruise.json", report)
        print(label, result.get("status", "ok") if isinstance(result, dict) else "ok",
              result.get("reason", "") if isinstance(result, dict) else "", flush=True)
        return result

    with avl_session_scope(), DragRuns(study, model, cg, output) as runs:
        for speed in speeds:
            off_reference = {**archived_off, "speed_ms": speed}
            case = f"v{speed:g}-fixed-power-off"
            capture(case, speed, lambda: fixed_state(runs, mass, off_reference, case, delta_cd))

            off = model.trim(speed, mass, cg, 0.)
            if speed == archived_off["speed_ms"]:
                pitch_alpha = archived_off["alpha_deg"]
                neutral, _ = runs.sample("full", speed, pitch_alpha, 0.)
                pitch = shared_neutral_pitch(neutral, model.coefficients(speed, cg, pitch_alpha, 0.), manifest)
                write_json(output / "b19-neutral-pitch.json", pitch)
                print("v12-neutral-pitch", "ok", flush=True)
            case = f"v{speed:g}-production-retrim"
            production = None
            try:
                production = _cruise_power(model, study.power, off, study.setup.avionics_power_w.expected)
            except ERRORS as error:
                report["cases"].append(dict(case=case, speed_m_s=speed, status="unsupported", reason=str(error)))
                write_json(output / "b19-cruise.json", report)
                print(case, "unsupported:", error, flush=True)
            else:
                if speed == archived_on["speed_ms"]:
                    report["production_12_m_s_replay"] = production_replay_deltas(archived_on, production)
                capture(case, speed, lambda: fixed_state(
                    runs, mass, production, case, delta_cd, evaluate_bare=False,
                ))
            common_on = archived_on if speed == archived_on["speed_ms"] else production
            if common_on is not None:
                case = f"v{speed:g}-fixed-power-on"
                capture(case, speed, lambda: fixed_state(runs, mass, common_on, case, delta_cd))
                case = f"v{speed:g}-matched-normal"
                capture(case, speed, lambda: fixed_state(
                    runs, mass, matched_normal_state(runs, mass, common_on), case, delta_cd, evaluate_bare=False,
                ))
            for convention in CONVENTIONS:
                case = f"v{speed:g}-{convention}-retrim"
                capture(case, speed, lambda: fixed_state(
                    runs, mass, independent_trim(runs, off, convention), case,
                    delta_cd, evaluate_bare=False, whole_budget=False,
                ))
            capture(f"v{speed:g}-sweep", speed, lambda: polar_sweep(
                runs, speed, archived_off["deflection_deg"],
            ), target="sweeps")

        if archived_on["speed_ms"] in speeds:
            speed, alpha, pitch = (archived_on[key] for key in ("speed_ms", "alpha_deg", "deflection_deg"))
            for mesh, alternate in refinements(model.airplane):
                case = f"v{speed:g}-refine-{mesh}"
                capture(case, speed, lambda: {
                    "case": case, "status": "ok",
                    "full_avl": runs.budget("full", runs.batch(
                        "full", speed, (alpha,), pitch, key=case, **alternate,
                    )[0], case),
                })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--speed", type=float, choices=(12., 16.), action="append")
    args = parser.parse_args()
    run_study(args.frozen, args.out, args.speed or (12., 16.))
