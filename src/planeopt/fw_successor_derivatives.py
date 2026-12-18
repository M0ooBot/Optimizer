"""Fixed-command profile-load differences in AVL stability axes for W6 and W12."""

from math import degrees, isclose, isfinite, radians

import numpy as np


MODEL = "fw-profile-stability-v1"
METHOD = "AVL ST + fixed-trim profile load differences"
_AXES = ("b", "p", "r")
_OUTPUTS = ("CY", "Cl", "Cn")
_TERMS = tuple(output + axis for output in _OUTPUTS for axis in _AXES)


def derivative_policy(*, beta_deg=.25, rate=.005):
    """Step sizes are half intervals, with incidence always differenced in radians."""
    if not all(isfinite(value) and value > 0 for value in (beta_deg, rate)):
        raise ValueError("Positive finite lateral perturbations required")
    return dict(model=MODEL, method=METHOD, axes="stability", steps=dict(b=radians(beta_deg), p=rate, r=rate),
                units=dict(b="rad", p="p′b/(2V)", r="r′b/(2V)"))


def binding(identity, trim_sha256, condition, policy):
    # The mission identity binds the entire roster source, solver, mesh, power and profile policy.
    return dict(mission_identity=identity, trim_sha256=trim_sha256, cg_xyz_m=list(condition["cg_xyz_m"]),
                speed_m_s=condition["speed_m_s"], mass_kg=condition["mass_kg"], policy=policy)


def _project(rotation, force, moment, q_area, span):
    cy = (rotation @ force)[1] / q_area
    cl, _, cn = rotation @ moment / (q_area * span)
    if not np.isfinite([cy, cl, cn]).all():
        raise ValueError("Nonfinite lateral coefficients")
    return dict(CY=float(cy), Cl=float(cl), Cn=float(cn))


def _sample(state, cg, rotation, q_area, span):
    avl = state["avl"]
    profile = state.get("profile") or {}
    ref = avl["reference"]
    sample = dict(state_id=state.get("state_id"), source_sha256=avl["source_sha256"],
                  native_reference_xyz_m=ref.get("point_geometry_m"), profile_reference_xyz_m=profile.get("reference_xyz_m"),
                  coverage=profile.get("coverage"), profile_reasons=profile.get("drag_budget", {}).get("reasons", []),
                  unsupported=[dict(strip_id=row["strip_id"], reason=row.get("reason"))
                               for row in profile.get("strips", ()) if row.get("profile_drag_n") is None],
                  raw={name: avl["stability"]["coefficients"].get(name) for name in _TERMS})
    if any(point != cg for point in (ref.get("point_geometry_m"), ref.get("actual_cg_geometry_m"),
                                     profile.get("reference_xyz_m"))):
        return dict(sample, reason="Native and profile references must equal the installed CG")
    sample["avl"] = _project(rotation, avl["force"]["body_n"], avl["moment"]["body_about_cg_nm"], q_area, span)
    if (profile.get("status") != "complete" or not profile["coverage"]["complete"]
            or profile.get("force_body_n") is None or profile.get("moment_body_about_cg_nm") is None):
        return dict(sample, reason=state.get("gap") or "Incomplete strip profile support")
    sample["profile"] = _project(rotation, profile["force_body_n"], profile["moment_body_about_cg_nm"], q_area, span)
    return dict(sample, reason=None)


def _tables(baseline, signs, steps):
    raw = baseline.get("raw", {})
    increment, combined, avl_fd = {}, {}, {}
    for axis in _AXES:
        minus, plus = signs[axis + "-"], signs[axis + "+"]
        for source, table in (("avl", avl_fd), ("profile", increment)):
            if source in minus and source in plus:
                for name in _OUTPUTS:
                    table[name + axis] = (plus[source][name] - minus[source][name]) / (2 * steps[axis])
    if not baseline["reason"]:
        combined = {key: raw[key] + delta for key, delta in increment.items() if raw.get(key) is not None}
    missing = [name for name in _TERMS if name not in combined]
    return dict(raw=raw, increment=increment, combined=combined, avl_fd=avl_fd, missing=missing)


def _perturbation(rotation, speed, span, axis=None, step=0.):
    rates = rotation.T @ [step if axis == "p" else 0., 0., step if axis == "r" else 0.] * (2 * speed / span)
    return dict(beta_deg=degrees(step) if axis == "b" else 0., p_rad_s=float(rates[0]), r_rad_s=float(rates[2]))


def validate_tables(evidence, state):
    """Reject stale tables and missing signs even when a transport digest was regenerated."""
    from .fw_successor_profile import body_to_stability

    baseline, signs = evidence.get("baseline"), evidence.get("signs", {})
    if not baseline or set(signs) != {axis + sign for axis in _AXES for sign in ("-", "+")}:
        raise ValueError("Incomplete lateral observation roster")
    key = evidence["binding"]
    steps = key["policy"]["steps"]
    rotation = body_to_stability(state["alpha_deg"])
    span = state["avl"]["reference"]["dimensions"]["span_m"]
    for label, sample in [("", baseline), *signs.items()]:
        if sample.get("reason"):
            if "profile" in sample:
                raise ValueError("Unsupported observation has profile coefficients")
            continue
        if (sample.get("native_reference_xyz_m") != key["cg_xyz_m"]
                or sample.get("profile_reference_xyz_m") != key["cg_xyz_m"]
                or not (sample.get("coverage") or {}).get("complete")):
            raise ValueError("Lateral observation lacks full coverage at the installed CG")
        if label:
            axis, sign = label
            step = steps[axis] if sign == "+" else -steps[axis]
            expected = _perturbation(rotation, key["speed_m_s"], span, axis, step)
            if any(k not in sample or not isclose(sample[k], value, rel_tol=1e-12, abs_tol=1e-14)
                   for k, value in expected.items()):
                raise ValueError(f"Signed lateral observation disagrees with bound step: {label}")
    tables = _tables(baseline, signs, steps)
    if any(evidence.get(key) != values for key, values in tables.items()):
        raise ValueError("Profile derivative tables disagree with saved lateral observations")


def linearize(evaluator, condition, state, *, policy, trim_sha256, identity, producer, checkpoint=None):
    """Run signed fixed-command cases. Preserve each completed sign through a later failure."""
    from .fw_successor_native import _budget
    from .fw_successor_profile import body_to_stability

    steps = policy["steps"]
    if (policy != dict(derivative_policy(), steps=steps) or set(steps) != set(_AXES)
            or not all(isfinite(value) and value > 0 for value in steps.values())):
        raise ValueError("Unexpected lateral difference policy")
    cg = list(condition["cg_xyz_m"])
    fixed = dict(condition, native_reference_xyz_m=cg)
    dimensions = state["avl"]["reference"]["dimensions"]
    span, speed = dimensions["span_m"], condition["speed_m_s"]
    q_area = .5 * condition["atmosphere"]["density_kg_m3"] * speed**2 * dimensions["area_m2"]
    rotation = body_to_stability(state["alpha_deg"])
    commands = dict(alpha_deg=state["alpha_deg"], elevator_deg=state["elevator_deg"],
                    aileron_deg=state["aileron_deg"], gamma_deg=state["gamma_deg"], thrust_n=state["thrust_n"])
    key = binding(identity, trim_sha256, condition, policy)
    signs = {axis + sign: dict(reason="Interrupted before perturbation", native_calls=0)
             for axis in _AXES for sign in ("-", "+")}
    counts = dict(profile_baseline_points=0, profile_signed_points=0)

    def capture(axis=None, step=0.):
        args = _perturbation(rotation, speed, span, axis, step)
        before = evaluator.counts["operating_points"]
        try:
            _budget(getattr(evaluator, "cutoff", None))
            observed = evaluator.evaluate(fixed, **commands, **args)
            sample = _sample(observed, cg, rotation, q_area, span)
        except (ValueError, RuntimeError, OSError) as exc:
            sample = dict(reason=str(exc) or type(exc).__name__)
        calls = evaluator.counts["operating_points"] - before
        counts["profile_baseline_points" if axis is None else "profile_signed_points"] += calls
        return dict(sample, **args, native_calls=calls)

    def evidence():
        return dict(binding=key, producer=producer, commands=commands, counts=counts.copy(),
                    baseline=baseline, signs=signs.copy(), **_tables(baseline, signs, steps))

    baseline = _sample(state, cg, rotation, q_area, span)
    if baseline["native_reference_xyz_m"] != cg:
        baseline = dict(reason="Interrupted before CG baseline", native_calls=0)
        if checkpoint:
            checkpoint(evidence(), pending_sign="baseline")
        baseline = capture()
    else:
        baseline["native_calls"] = 0
    if baseline["reason"]:
        for name in signs:
            signs[name] = dict(reason="CG baseline unavailable", native_calls=0)
        return evidence()
    for axis in _AXES:
        for sign, scale in (("-", -1), ("+", 1)):
            if checkpoint:
                checkpoint(evidence(), pending_sign=axis + sign)
            signs[axis + sign] = capture(axis, scale * steps[axis])
    if checkpoint:
        checkpoint(evidence())
    return evidence()
