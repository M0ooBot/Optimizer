"""Independently linearize saved M3 cruise lateral dynamics in dimensional units."""
import argparse
import gzip
from hashlib import sha256
import itertools
import json
from math import cos, log, radians, sin
from pathlib import Path

import numpy as np

M3 = Path("docs/studies/fw-integration/m3/expanded/requests/expanded-cold/result.json.gz")
CASES = ("warm-high.cruise.pack_aft.off", "cold-low.cruise.pack_forward.level")
CONTEXT = ("warm-expected.cruise.pack_forward.off", "warm-expected.cruise.pack_forward.level",
           "warm-expected.launch.initial.off", "warm-expected.launch.established.off")


def linearize(evidence, *, suppress_pitch=True):
    """Use state [lateral velocity m/s, body-rate perturbations p_s, r_s, bank]."""
    rho, speed, mass, area, span, alpha = (evidence[key] for key in (
        "density_kg_m3", "speed_m_s", "mass_kg", "area_m2", "span_m", "alpha_deg"))
    angle = radians(alpha)
    # Geometry to body reverses X and Z. Stability +X follows the airflow-relative
    # flight velocity, with +Y unchanged and +Z completing the right-handed basis.
    geom_body = np.diag([-1, 1, -1])
    body_stab = np.array([[cos(angle), 0, sin(angle)], [0, 1, 0],
                          [-sin(angle), 0, cos(angle)]])
    geometry_stab = body_stab @ geom_body
    inertia = geometry_stab @ np.asarray(evidence["inertia_kg_m2"]) @ geometry_stab.T
    inertia += rho * body_stab @ np.asarray(evidence["apparent_inertia_per_density"]) @ body_stab.T
    apparent = rho * body_stab @ np.asarray(evidence["apparent_mass_per_density"]) @ body_stab.T
    momentum = (mass * np.eye(3) + apparent) @ [speed, 0., 0.]
    derivatives = evidence["derivatives"]
    q_area = rho * speed * speed / 2 * area
    lateral = []
    for dv, p, r, bank in np.eye(4):
        beta, p_norm, r_norm = dv / speed, p * span / (2 * speed), r * span / (2 * speed)
        def coefficient(name):
            return sum(derivatives[name + k] * x
                       for k, x in zip("bpr", (beta, p_norm, r_norm), strict=True))
        damping = q_area * coefficient("CY")
        inertial_force = np.cross([p, 0, r], momentum)[1]
        dv_dt = (damping - inertial_force + mass * 9.81 * bank) / (mass + apparent[1, 1])
        moment = q_area * span * np.array([coefficient("Cl"), 0., coefficient("Cn")])
        inv_moment = np.linalg.solve(inertia, moment)
        if suppress_pitch:
            # Supply precisely the reaction torque needed to hold pitch acceleration
            # at zero, the standard decoupled lateral assumption for symmetric trim.
            pitch_reaction = np.linalg.solve(inertia, [0., 1., 0.])
            inv_moment -= pitch_reaction * inv_moment[1] / pitch_reaction[1]
        lateral.append([dv_dt, inv_moment[0], inv_moment[2], p])
    return np.asarray(lateral).T


def modes(matrix):
    roots = np.linalg.eigvals(matrix)
    dutch, = [root for root in roots if root.imag > 1e-7]
    roll, spiral = sorted((root.real for root in roots if abs(root.imag) <= 1e-7),
                          key=abs, reverse=True)
    return dict(roots=[[float(r.real), float(r.imag)] for r in roots],
                damping=float(-dutch.real / abs(dutch)), roll_tau_s=float(-1 / roll),
                spiral_per_s=float(spiral),
                spiral_double_s=float(log(2) / spiral) if spiral > 0 else None)


def cruise_analysis(record, all_cruise):
    saved = record["checks"]["W12"]["evidence"]
    case_matrix = linearize(saved)
    result = modes(case_matrix)
    prior = [complex(row["real"], row["imag"]) for row in saved["expected"]["roots_per_s"]]
    current = [complex(*row) for row in result["roots"]]
    error = min(max(abs(a - b) for a, b in zip(combo, prior, strict=True))
                for combo in itertools.permutations(current))
    if error > 1e-5 or abs(result["damping"] - saved["expected"]["dutch_roll_damping_ratio"]) > 1e-5:
        raise ValueError(f"Lateral dynamics parity failed in {record['id']}: {error:.8g}/s")
    sensitivity = {}
    for name, value in saved["derivatives"].items():
        sensitivity[name] = []
        for factor in (.75, 1.25):
            changed = saved | dict(derivatives=saved["derivatives"] | {name: value * factor})
            sensitivity[name].append(dict(value=value * factor, **modes(linearize(changed))))
    baseline = np.asarray(saved["inertia_kg_m2"])
    for row, column in ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2)):
        observed = [case["checks"]["W12"]["evidence"]["inertia_kg_m2"][row][column]
                    for case in all_cruise]
        sensitivity[f"I{'xyz'[row]}{'xyz'[column]}"] = []
        for value in (min(observed), max(observed)):
            tensor = baseline.copy()
            tensor[row, column] = tensor[column, row] = value
            changed = saved | dict(inertia_kg_m2=tensor.tolist())
            sensitivity[f"I{'xyz'[row]}{'xyz'[column]}"].append(
                dict(value=value, **modes(linearize(changed))))
    directional = record["checks"]["W6"]
    return dict(inputs=saved, mode_matrix=case_matrix.tolist(), results=result, max_root_delta_per_s=error,
                free_pitch_zero_torque_diagnostic=modes(linearize(saved, suppress_pitch=False)),
                W6=directional, W12_assessment=record["checks"]["W12"]["assessment"],
                sensitivities=sensitivity, trim=trim(record))


def trim(record):
    state = record["state"]
    keys = ("lift_n", "alpha_deg", "elevator_deg", "aileron_deg", "normal_residual_n", "moment_body_nm",
            "pitch_residual_nm", "thrust_body_n", "thrust_moment_body_nm", "thrust_n",
            "moment_omissions", "modeled_drag_n")
    selected = {key: state[key] for key in keys}
    selected["condition"] = record["condition"]
    selected["aero_pitch_nm"] = state["moment_body_nm"][1] - state["thrust_moment_body_nm"][1]
    selected["lift_over_weight"] = state["lift_n"] / (record["condition"]["mass_kg"] * 9.80665)
    return selected


def study(path=M3):
    data = json.loads(gzip.decompress(path.read_bytes()))
    records = data["mission_result"]["records"]
    cruise = [r for r in records.values() if r["phase"] == "cruise"]
    return dict(m3_result_sha256=sha256(path.read_bytes()).hexdigest(), cruise_count=len(cruise),
                fail_counts={check: sum(r["checks"][check]["assessment"] == "fail" for r in cruise)
                             for check in ("W6", "W12")},
                stability={key: cruise_analysis(records[key], cruise) for key in CASES},
                trim={key: trim(records[key]) for key in CONTEXT})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(study(), indent=2) + "\n")
