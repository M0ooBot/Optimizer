"""Matched-lift NeuralFoil profile drag for directly observed AVL strips."""

from hashlib import sha256
from importlib.metadata import version
import json
from math import cos, fsum, isclose, isfinite, radians, sin
from time import perf_counter

import numpy as np

from .atmosphere import Atmosphere
from .fw_successor_native import _body_strips, _budget, _native_strips, _totals
from .reference import NEURALFOIL_MODEL_SIZE


PRIMARY_WINDOW = (-7., 8.)
SENSITIVITY_WINDOW = (-7., 9.)
CONFIDENCE_FLOOR = .50
ANGLE_STEP_DEG = .25
MAX_BATCH_POINTS = 2048
FIELDS = ("CL", "CD", "CM", "Top_Xtr", "Bot_Xtr", "analysis_confidence")
OMISSIONS = (
    "Installation parasite drag and interference, including motor, mount and exposed hardware",
    "Propeller slipstream, viscous junction effects, and CAD relief for motor and disc",
    "Surface roughness, gaps, and drag after separation",
)


def _policy(window, *, legacy_hinge=False):
    lower, upper = window
    model = dict(engine="NeuralFoil", model_size=NEURALFOIL_MODEL_SIZE,
                 aerosandbox=version("aerosandbox"), neuralfoil=version("neuralfoil"),
                 local_alpha_window_deg=[lower, upper], alpha_step_deg=ANGLE_STEP_DEG,
                 confidence_floor=CONFIDENCE_FLOOR, ncrit=9., xtr_upper=1., xtr_lower=1.,
                 geometry="physical trailing-edge deformation in exported chord frame",
                 hinge_mapping="inboard rib fraction" if legacy_hinge else "straight hinge in local strip chord",
                 reynolds="local onset speed, streamwise chord, nearest integer",
                 loads="quarter-chord-v2", velocity="freestream + body rotation about installed CG, no downwash",
                 lift="STRP cl at freestream dynamic pressure, matched at local dynamic pressure")
    model["sha256"] = sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()
    return model


def _contour_digest(foil):
    points = np.asarray(foil.coordinates, dtype="<f8")
    if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 9
            or not np.isfinite(points).all() or not .8 < np.ptp(points[:, 0]) < 1.2
            or not 0. < np.ptp(points[:, 1]) < .5
            or min(points[0, 0], points[-1, 0]) < points[:, 0].min() + .75):
        raise ValueError("invalid section contour or chord frame")
    return sha256(points.tobytes()).hexdigest()


def _match(target, angles, samples):
    cl, cd, _, _, _, confidence = samples
    valid = np.isfinite(samples).all(axis=0) & (cd > 0.) & (confidence >= CONFIDENCE_FLOOR)
    zero = int(np.searchsorted(angles, 0.))
    if not valid[zero]:
        return dict(reason="zero-angle polar has invalid output or low confidence")
    increasing = valid[:-1] & valid[1:] & (np.diff(cl) > 0.)
    lower = upper = zero
    while lower > 0 and increasing[lower - 1]:
        lower -= 1
    while upper < len(angles) - 1 and increasing[upper]:
        upper += 1
    band = dict(alpha_deg=[float(angles[lower]), float(angles[upper])],
                cl=[float(cl[lower]), float(cl[upper])])
    if lower == upper or not cl[lower] <= target <= cl[upper]:
        return dict(reason="lift outside continuous confidence-qualified branch", branch=band)
    right = min(max(lower + 1, int(np.searchsorted(cl[lower:upper + 1], target)) + lower), upper)
    left = right - 1
    fraction = (target - cl[left]) / (cl[right] - cl[left])
    matched_cl = cl[left] + fraction * (cl[right] - cl[left])
    return dict(section_cd=float(np.interp(target, cl[left:right + 1], cd[left:right + 1])),
                matched_cl=float(matched_cl), matched_cl_error=float(matched_cl - target),
                local_alpha_deg=float(np.interp(target, cl[left:right + 1], angles[left:right + 1])),
                confidence=float(np.interp(target, cl[left:right + 1], confidence[left:right + 1])),
                bracket_confidence=float(min(confidence[left:right + 1])), branch=band)


def _match_sections(demands, cutoff=None, *, window=PRIMARY_WINDOW):
    """Batch equal contours; reuse only exact flow inputs within the same table."""
    if window not in (PRIMARY_WINDOW, SENSITIVITY_WINDOW):
        raise ValueError("Unknown profile lookup window")
    angles = np.arange(window[0], window[1] + ANGLE_STEP_DEG, ANGLE_STEP_DEG)
    groups = {}
    for identifier, foil, digest, reynolds, mach, target in demands:
        queries = groups.setdefault(digest, (foil, {}))[1]
        queries.setdefault((reynolds, mach), []).append((identifier, target))
    counts = dict(neuralfoil_batches=0, neuralfoil_failed_batches=0, unique_contours=len(groups),
                  unique_flow_states=0, neuralfoil_points=0, xfoil_attempts=0, lifting_line_attempts=0)
    matches = {}
    width = len(angles)
    capacity = MAX_BATCH_POINTS // width
    for foil, queries in groups.values():
        states = list(queries)
        for start in range(0, len(states), capacity):
            _budget(cutoff)
            batch = states[start:start + capacity]
            re, mach = zip(*batch, strict=True)
            counts["neuralfoil_batches"] += 1
            counts["unique_flow_states"] += len(batch)
            counts["neuralfoil_points"] += len(batch) * width
            try:
                raw = foil.get_aero_from_neuralfoil(
                    alpha=np.tile(angles, len(batch)), Re=np.repeat(re, width), mach=np.repeat(mach, width),
                    n_crit=9., xtr_upper=1., xtr_lower=1., model_size=NEURALFOIL_MODEL_SIZE,
                )
                samples = np.asarray([raw[field] for field in FIELDS]).reshape(len(FIELDS), len(batch), width)
            except (FloatingPointError, np.linalg.LinAlgError) as error:
                counts["neuralfoil_failed_batches"] += 1
                for state in batch:
                    for identifier, _ in queries[state]:
                        matches[identifier] = dict(reason=f"NeuralFoil batch failed: {error}")
                continue
            for index, state in enumerate(batch):
                for identifier, target in queries[state]:
                    matches[identifier] = _match(target, angles, samples[:, index])
    _budget(cutoff)
    return matches, counts


def _wing_geometry(prepared, fins):
    wing, = (prepared.full_airplane if fins else prepared.vsm_airplane).wings
    bare, = prepared.vsm_airplane.wings
    sections = wing.xsecs
    ys = np.array([section.xyz_le[1] for section in sections])
    if not np.isfinite(ys).all() or not np.all(np.diff(ys) > 0):
        raise ValueError("section stations must increase from root to fin tip")
    hinges = prepared.vsm_geometry.hinge_fractions
    if len(hinges) != len(bare.xsecs):
        raise ValueError("missing exported straight-hinge station fractions")
    return wing.name, sections, ys, float(bare.xsecs[-1].xyz_le[1]), hinges


def _strip_geometry(geometry, side, xyz, chord, pitch, roll, *, legacy_hinge=False):
    _, sections, ys, _, hinges = geometry
    y = abs(xyz[1])
    index = int(np.searchsorted(ys, y, side="right") - 1)
    if not 0 <= index < len(sections) - 1:
        raise ValueError("strip outside bound export")
    lo, hi = sections[index:index + 2]
    blend = float((y - ys[index]) / (ys[index + 1] - ys[index]))
    expected_xyz = (1 - blend) * np.asarray(lo.xyz_le) + blend * np.asarray(hi.xyz_le)
    if side == "left":
        expected_xyz[1] *= -1
    if (not np.allclose(xyz, expected_xyz, rtol=0, atol=2e-5)
            or not isclose(chord, (1 - blend) * lo.chord + blend * hi.chord, rel_tol=0, abs_tol=2e-5)):
        raise ValueError("native leading edge or chord disagrees with bound export")
    controls = []
    for control in lo.control_surfaces:
        hinge = float(control.hinge_point)
        if (control.name != "elevon" or not control.trailing_edge or not isfinite(hinge)
                or not 0. < hinge < 1.):
            raise ValueError("unsupported elevon geometry")
        if not legacy_hinge:
            root, tip = hinges[index:index + 2]
            if (root is None or tip is None or not isclose(root, hinge, abs_tol=1e-12, rel_tol=0.)
                    or not 0. < tip < 1.):
                raise ValueError("missing or inconsistent straight-hinge endpoint")
            # Interpolate chordwise distance before normalizing by the strip chord.
            # The outboard rib supplies the end fraction of the last active interval.
            hinge = ((1 - blend) * lo.chord * root + blend * hi.chord * tip) / chord
            if not 0. < hinge < 1.:
                raise ValueError("straight hinge falls outside strip chord")
        controls.append(dict(hinge_x_over_c=hinge, deflection_deg=pitch + (roll if side == "right" else -roll)))
    return index, blend, controls


def _effective_section(sections, index, blend, controls):
    try:
        lo, hi = sections[index:index + 2]
        foil = lo.airfoil.blend_with_another_airfoil(airfoil=hi.airfoil, blend_fraction=blend)
        for control in controls:
            foil = foil.add_control_surface(control["deflection_deg"], control["hinge_x_over_c"],
                                            modify_polars=False)
        return foil, _contour_digest(foil)
    except (AttributeError, TypeError, ValueError, RuntimeError, FloatingPointError) as error:
        raise ValueError(f"could not construct section: {error}") from error


def body_to_stability(alpha_deg):
    angle = radians(alpha_deg)
    c, s = cos(angle), sin(angle)
    return np.array([[c, 0., s], [0., 1., 0.], [-s, 0., c]])


def _strip_flow(body, xyz, chord, area, cl, cg, freestream, omega, speed, q):
    """Reconcile FSB and STRP before changing the pressure used for the section lookup."""
    if body is None or not np.allclose(body[1:6], [xyz[0] + chord / 4, *xyz[1:], chord, area],
                                       rtol=0., atol=2e-5):
        raise ValueError("Unmatched AVL FSB and STRP profile geometry or strip ID")
    # AVL 3.52 aero.f defines ULIFT by crossing the stream with the unswept
    # strip span. In body coordinates the stream is opposite aircraft velocity.
    dihedral = radians(body[6])
    direction = np.cross(-freestream, [0., cos(dihedral), -sin(dihedral)])
    direction /= np.linalg.norm(direction)
    fsb_lift = float(q * area * (direction @ body[8:11]))
    target = q * area * cl
    # FSB coefficients are printed to five significant digits (G12.5).
    if not isclose(fsb_lift, target, abs_tol=2e-5 * q * area, rel_tol=1e-4):
        raise ValueError("AVL FSB force and STRP freestream lift normalization disagree")
    arm = (body[1:4] - cg) * [-1, 1, -1]
    velocity = freestream + np.cross(omega, arm)
    local_speed = float(np.linalg.norm(velocity)) if omega.any() else speed
    local_q = q * (local_speed / speed)**2
    if not isfinite(local_q) or local_q <= 0:
        raise ValueError("Invalid local onset speed")
    return dict(quarter_chord_xyz_m=body[1:4], arm_body_m=arm.tolist(),
                velocity_body_m_s=velocity.tolist(), speed_m_s=local_speed, q_pa=local_q,
                strp_cl=cl, target_lift_n=target, fsb_lift_n=fsb_lift, target_cl=cl * (q / local_q))


def _coverage_and_drag(rows, induced, cd_vis, rotation):
    area = fsum(row["area_m2"] for row in rows)
    supported = [row for row in rows if row["profile_drag_n"] is not None]
    known_area = fsum(row["area_m2"] for row in supported)
    known_drag = fsum(row["profile_drag_n"] for row in supported)
    force = np.sum([row["force_body_n"] for row in supported], axis=0) if supported else np.zeros(3)
    moment = np.sum([row["moment_body_about_cg_nm"] for row in supported], axis=0) if supported else np.zeros(3)
    axial_drag = -float(rotation[0] @ force)
    complete = bool(rows) and len(supported) == len(rows)
    valid_induced = isfinite(induced) and induced >= 0.
    no_duplication = isfinite(cd_vis) and abs(cd_vis) <= 1e-9
    supported_budget = complete and valid_induced and no_duplication
    coverage = dict(total_strips=len(rows), supported_strips=len(supported), total_area_m2=area,
                    supported_area_m2=known_area, area_fraction=known_area / area if area else 0.,
                    complete=complete, missing_strip_ids=[row["strip_id"] for row in rows if row["profile_drag_n"] is None],
                    missing_strip_reasons=[dict(strip_id=row["strip_id"], reason=row["reason"])
                                           for row in rows if row["profile_drag_n"] is None])
    reasons = []
    if not complete:
        reasons.append("incomplete section profile support")
    if not valid_induced:
        reasons.append("AVL Trefftz induced drag unavailable")
    if not no_duplication:
        reasons.append("AVL contains viscous drag and the budget requires an inviscid source")
    budget = dict(known_profile_drag_n=known_drag, profile_drag_n=known_drag if complete else None,
                  trefftz_induced_drag_n=induced if valid_induced else None,
                  installation_drag_n=None,
                  tip_blend_and_fin_profile_drag_n=fsum(row["profile_drag_n"] for row in supported
                                             if row["region"] == "tip_blend_or_fin") if complete else None,
                  axial_profile_drag_n=axial_drag if complete else None,
                  total_drag_n=axial_drag + induced if supported_budget else None,
                  supports_dependent_power=supported_budget, reasons=reasons, omissions=list(OMISSIONS))
    return dict(coverage=coverage, drag_budget=budget, known_force_body_n=force.tolist(),
                known_moment_body_about_cg_nm=moment.tolist(),
                force_body_n=force.tolist() if supported_budget else None,
                moment_body_about_cg_nm=moment.tolist() if supported_budget else None)


def run_profile(prepared, native_result, *, cutoff=None, window=PRIMARY_WINDOW, legacy_hinge=False):
    """Use one explicitly identified lookup and native local strip demand for a drag budget."""
    started = perf_counter()
    _budget(cutoff)
    loads = native_result.loads
    condition, state = loads["condition"], loads["state"]
    speed, q = condition["speed_ms"], state["q_pa"]
    alpha, pitch, roll = (state[key] for key in ("alpha_deg", "pitch_deg", "roll_deg"))
    air = Atmosphere.from_provenance(condition)
    if (not all(isfinite(value) for value in (speed, q, alpha, pitch, roll)) or min(speed, q) <= 0.
            or not isclose(q, .5 * air.rho * speed**2, rel_tol=1e-9)):
        raise ValueError("invalid AVL profile flow condition")
    raw_totals = _totals(native_result.artifacts["totals.txt"].decode("ascii"))
    totals = loads["totals"]
    if (raw_totals != totals["coefficients"] or (alpha, pitch, roll) != tuple(
            raw_totals[key] for key in ("Alpha", "pitch", "roll"))
            or not isclose(totals["trefftz_induced_drag_n"],
                           q * prepared.geometry["reference_dimensions"]["area_m2"] * raw_totals["CDff"],
                           rel_tol=1e-12, abs_tol=1e-12)
            or not isclose(speed, float(prepared.avl.op_point.velocity), rel_tol=1e-12)):
        raise ValueError("native loads disagree with AVL totals or the bound flow state")
    sound_speed = float(air.asb().speed_of_sound())
    cg = np.asarray(state["cg_xyz_m"], dtype=float)
    rotation = body_to_stability(alpha)
    op = prepared.avl.op_point
    # Use the bound commands after checking AVL's rounded FT output. Reading
    # rates back from F10.5 would quantize the signed derivative steps.
    omega = np.array([op.p, op.q, op.r], dtype=float)
    dims = prepared.geometry["reference_dimensions"]
    rates = omega * [dims["span_m"], dims["chord_m"], dims["span_m"]] / (2. * speed)
    if (cg.shape != (3,) or not np.isfinite(cg).all()
            or not np.allclose([op.beta, *rates], [raw_totals[k] for k in ("Beta", "pb/2V", "qc/2V", "rb/2V")],
                               atol=5.1e-6, rtol=0.)
            or omega.any() and list(totals["reference_xyz_m"]) != cg.tolist()):
        raise ValueError("Invalid profile CG or inconsistent AVL sideslip, rates or rotation reference")
    beta = radians(op.beta)
    freestream = speed * (rotation.T @ [cos(beta), sin(beta), 0.])
    body = _body_strips(native_result.artifacts["body.txt"].decode("ascii"))
    name, sections, _, tip, _ = geometry = _wing_geometry(prepared, condition["fins"])
    strip_artifact = native_result.artifacts["strips.txt"]
    direct = _native_strips(strip_artifact.decode("ascii"))
    observed = iter(loads["strips"])
    rows, demands = [], []
    section_cache = {}
    for surface, _, strips in direct:
        for raw in strips:
            _budget(cutoff)
            strip = next(observed, None)
            identifier, xyz, chord, area, cl = int(raw[0]), raw[1:4], raw[4], raw[5], raw[9]
            if (strip is None or strip["strip_id"] != identifier or strip["surface"] != surface
                    or [*strip["leading_edge_xyz_m"], strip["chord_m"], strip["area_m2"]] != raw[1:6]
                    or [strip["cl_normal"], strip["cl_local"], strip["cd_local"]] != raw[8:11]):
                raise ValueError("native loads disagree with machine-readable AVL strip geometry or coefficient fields")
            if not all(map(isfinite, (*xyz, chord, area, cl))) or min(chord, area) <= 0:
                raise ValueError("invalid native profile strip geometry or strip demand")
            flow = _strip_flow(body.pop(identifier, None), xyz, chord, area, cl, cg, freestream, omega, speed, q)
            reynolds = float(air.reynolds(flow["speed_m_s"], chord))
            mach = flow["speed_m_s"] / sound_speed
            query_re = round(reynolds)
            side = "right" if xyz[1] > 0 else "left"
            row = dict(strip_id=identifier, surface=surface, side=side, leading_edge_xyz_m=xyz,
                       region="tip_blend_or_fin" if abs(xyz[1]) > tip else "wing",
                       area_m2=area, chord_m=chord, **flow, mach=mach, reynolds=reynolds,
                       query_reynolds=query_re, section_cd=None, profile_drag_n=None)
            rows.append(row)
            try:
                if surface != f"{name} {side}" or xyz[1] == 0.:
                    raise ValueError("unrecognized native profile surface")
                if query_re <= 0:
                    raise ValueError("nonpositive streamwise Reynolds number")
                index, fraction, controls = _strip_geometry(
                    geometry, side, xyz, chord, pitch, roll, legacy_hinge=legacy_hinge,
                )
                row.update(section_index=index, section_blend=fraction, controls=controls,
                           deflected=any(abs(control["deflection_deg"]) > 1e-8 for control in controls))
                key = index, fraction, tuple((control["hinge_x_over_c"], control["deflection_deg"])
                                             for control in controls)
                if key not in section_cache:
                    section_cache[key] = _effective_section(sections, index, fraction, controls)
                foil, digest = section_cache[key]
                row["contour_sha256"] = digest
                demands.append((identifier, foil, digest, query_re, mach, row["target_cl"]))
            except ValueError as error:
                row["reason"] = str(error)
    if next(observed, None) is not None or body:
        raise ValueError("extra native profile strips")
    prepared_at = perf_counter()
    matches, counts = _match_sections(demands, cutoff=cutoff, window=window)
    matched_at = perf_counter()
    for row in rows:
        row.update(matches.get(row["strip_id"], {}))
        if row["section_cd"] is not None:
            drag = row["q_pa"] * row["area_m2"] * row["section_cd"]
            force = -drag * np.asarray(row["velocity_body_m_s"]) / row["speed_m_s"]
            row.update(profile_drag_n=drag, force_body_n=force.tolist(),
                       moment_body_about_cg_nm=np.cross(row["arm_body_m"], force).tolist())
    integrated = _coverage_and_drag(rows, totals["trefftz_induced_drag_n"], totals["coefficients"]["CDvis"], rotation)
    _budget(cutoff)
    condition = dict(condition, alpha_deg=alpha, pitch_deg=pitch, roll_deg=roll, q_pa=q, mach=speed / sound_speed,
                     beta_deg=op.beta, omega_body_rad_s=omega.tolist())
    return dict(
        schema="fw-successor-profile-v2", status="complete" if integrated["force_body_n"] is not None else "unsupported",
        policy=_policy(window, legacy_hinge=legacy_hinge), condition=condition, counts=counts,
        **integrated, reference_xyz_m=cg.tolist(), axes=dict(body="forward, right, down", geometry="aft, right, up"),
        source_sha256={name: sha256(native_result.artifacts[name]).hexdigest()
                       for name in ("strips.txt", "body.txt", "totals.txt", "airplane.avl")},
        warnings=["MH45 clean-section evidence shows potential low-Reynolds-number drag underprediction. "
                  "Confidence qualifies model support and does not quantify aircraft drag accuracy."],
        strips=rows, timing_s=dict(preparation=prepared_at - started, neuralfoil_match=matched_at - prepared_at,
                                   assembly=perf_counter() - matched_at, total=perf_counter() - started),
    )
