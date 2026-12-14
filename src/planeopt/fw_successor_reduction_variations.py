"""Local mass/day estimates used to initialize and audit directly checked trims."""

from math import cos, degrees, isclose, radians

import numpy as np

from .fw_successor_avl import transfer_body_moment
from .fw_successor_direct import ANGLE_LIMIT_DEG, GRAVITY
from .fw_successor_mission_roll import coefficients
from .fw_successor_profile import _effective_section, _match_sections, _strip_geometry, _wing_geometry


MAX_ANGLE_CHANGE_DEG = 2.
MAX_DYNAMIC_PRESSURE_CHANGE = .15
MAX_TARGET_CL_CHANGE = .15
MAX_CG_CHANGE_CHORDS = .05


def variation_estimate(row, roster, records, evaluator, quantities, travel, guards, inertia, read_case):
    """Recompute a local candidate and retain the direct verdict separately."""
    from .fw_successor_mission import _assess, _bound_observation, _stall_eligibility, _unknown

    condition = row["condition"]
    source = next((records[ref["id"]] for ref in roster
                   if ref["primary"] and ref["phase"] == row["phase"] and ref["mode"] == row["mode"]
                   and ref["condition"]["placement"] == condition["placement"]
                   and ref["condition"]["speed_m_s"] == condition["speed_m_s"]
                   and ref["id"] in records and records[ref["id"]]["execution"] in ("dispatched", "reused")), None)
    result = dict(status="unsupported", declared_condition=condition,
                  stall_eligibility=_stall_eligibility(condition, guards))

    def unsupported(reason):
        return dict(result, reason=reason), None

    if row["dispatch_gap"]:
        return unsupported(row["dispatch_gap"])
    try:
        speed, mass, cg, air = evaluator._inputs(condition)
        installed = evaluator.mass_at(condition["placement"], level=condition["mass_case"])
        if (installed is None or installed.missing or not isclose(installed.mass_kg, mass, rel_tol=1e-8)
                or not np.allclose(installed.cg_xyz_m, cg, rtol=1e-8, atol=1e-9)):
            return unsupported("Installed mass and CG disagree with declared condition")
        tensor = inertia(condition) if inertia is not None else installed.inertia_kg_m2
        if tensor is None:
            return unsupported("Installed inertia unavailable")
        result.update(mass_kg=mass, cg_xyz_m=cg, inertia_kg_m2=np.asarray(tensor).tolist(),
                      atmosphere=air.provenance())
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return unsupported(f"Local mass or atmosphere unavailable: {error}")
    if row["mode"] == "static":
        return unsupported("Static variation uses direct installed propulsion at zero airspeed")
    if source is None:
        return unsupported("Same-request primary trim unavailable")
    result.update(source_case=source["id"], source_observation_sha256=_bound_observation(source))
    if read_case is not None and not (source["state"].get("profile") or {}).get("strips"):
        dense = read_case(source["id"])
        if dense is not None:
            if (_bound_observation(dense) != result["source_observation_sha256"]
                    or dense["id"] != source["id"]):
                raise ValueError(f"Variation source observation is incompatible: {source['id']}")
            source = dense
    state = source["state"]
    if state.get("status") != "supported":
        return unsupported(state.get("gap") or "Primary trim lacks support")
    try:
        old = source["condition"]
        old_cg = old["cg_xyz_m"]
        ratio = air.rho / old["atmosphere"]["density_kg_m3"]
        q = .5 * air.rho * speed**2
        dims = state["avl"]["reference"]["dimensions"]
        area, chord = dims["area_m2"], dims["chord_m"]
        load = state["loads"]["totals"]
        d = coefficients(state)
        moment = transfer_body_moment(
            state["avl"]["moment"]["body_about_cg_nm"], load["force_body_n"], old_cg, cg)
        thrust_moment = transfer_body_moment(state["thrust_moment_body_nm"], state["thrust_body_n"], old_cg, cg)
        gamma = state["gamma_deg"]
        alpha, pitch = state["alpha_deg"], state["elevator_deg"]
        residuals = np.array([load["lift_n"]*ratio + state["motor_up_n"] - mass*GRAVITY*cos(radians(gamma)),
                              ratio*moment[1] + thrust_moment[1]])
        qs = q * area
        cma = d["Cma"] + (cg[0] - old_cg[0]) / chord * d["CLa"]
        jacobian = [[radians(qs*d["CLa"] + state["motor_forward_n"]), qs*d["CLd01"]],
                    [radians(qs*chord*cma), qs*chord*d["Cmd01"]]]
        change = np.linalg.solve(jacobian, residuals)
        alpha, pitch = float(alpha-change[0]), float(pitch-change[1])
        old_cl = load["coefficients"]["CLtot"]
        target_cl = (mass*GRAVITY*cos(radians(gamma)) - state["motor_up_n"]) / qs
        result.update(alpha_deg=alpha, elevator_deg=pitch, target_cl=target_cl,
                      q_pa=q, cma_per_rad=cma)
        if (not np.isfinite(change).all() or max(abs(alpha), abs(pitch)) > ANGLE_LIMIT_DEG
                or max(abs(change)) > MAX_ANGLE_CHANGE_DEG or abs(ratio-1) > MAX_DYNAMIC_PRESSURE_CHANGE
                or abs(target_cl-old_cl) > MAX_TARGET_CL_CHANGE
                or np.linalg.norm(np.subtract(cg, old_cg)) > MAX_CG_CHANGE_CHORDS*chord):
            return unsupported("Target lies outside the local estimate envelope")
        profile = state.get("profile") or {}
        strips = profile.get("strips")
        if not strips or not profile.get("coverage", {}).get("complete"):
            return unsupported("Complete source strips unavailable for section re-evaluation")
        prepared = evaluator.prepared
        geometry = _wing_geometry(prepared, state["condition"]["fins"])
        sections = geometry[1]
        mach = speed / float(air.asb().speed_of_sound())
        demands, areas = [], {}
        for strip in strips:
            ident, side = strip["strip_id"], strip["side"]
            xyz, section_chord = strip["leading_edge_xyz_m"], strip["chord_m"]
            index, blend, controls = _strip_geometry(
                geometry, side, xyz, section_chord, pitch, 0., legacy_hinge=evaluator.legacy_hinge)
            foil, digest = _effective_section(sections, index, blend, controls)
            query_re = round(float(air.reynolds(speed, section_chord)))
            demands.append((ident, foil, digest, query_re, mach, strip["target_cl"] + target_cl-old_cl))
            areas[ident] = strip["area_m2"]
        matches, counts = _match_sections(demands, cutoff=evaluator.cutoff, window=evaluator.profile_window)
        missing = [ident for ident in areas if matches.get(ident, {}).get("section_cd") is None]
        profile_drag = sum(q * areas[ident] * matches[ident]["section_cd"]
                           for ident in areas if ident not in missing)
        result.update(section_support=dict(estimated=True, strip_count=len(areas),
                                           missing_strip_ids=missing, supported_area_m2=sum(
                                               area for ident, area in areas.items() if ident not in missing),
                                           total_area_m2=sum(areas.values()), counts=counts,
                                           known_profile_drag_n=profile_drag))
        if missing:
            return unsupported("Local section re-evaluation has unsupported strip demands")
        predicted = dict(status="supported", alpha_deg=alpha, elevator_deg=pitch,
                         avl={"stability": {"coefficients": {"CLa": d["CLa"], "Cma": cma}}})
        checks = _assess(row, predicted, quantities, travel, evaluator, lambda _: tensor)
        for check, reason in {
            "W6": "Direct varied lateral derivatives required",
            "W12": "Direct varied lateral and rotary derivatives required",
            "W11": "Direct varied electrical operating point required",
            "climb": "Direct varied steady path balance required",
        }.items():
            if check in checks:
                checks[check] = _unknown(reason)
        result.update(status="estimated", checks={name: dict(check, conditional=True)
                                                  for name, check in checks.items()})
        if row["phase"] == "cruise" or row["w4_nominal"] or row["mode"] != "level":
            return dict(result, direct_reason="Required whole-mission or direct reference coverage"), None
        w3 = checks.get("W3", {})
        if w3.get("assessment") != "pass" or w3.get("worst_margin", 0.) <= MAX_ANGLE_CHANGE_DEG:
            return dict(result, direct_reason="Limiting or ambiguous signed pitch margin"), None
        return dict(result, direct_reason="Direct verification of local initial angles"), dict(
            alpha_deg=alpha, elevator_deg=pitch, mode="off")
    except (AttributeError, KeyError, TypeError, ValueError, np.linalg.LinAlgError) as error:
        return unsupported(f"Local variation inputs unavailable: {error}")
