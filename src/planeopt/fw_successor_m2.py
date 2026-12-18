"""Mission binding and independent direct-reference branches for M2."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
import json
from math import fsum, isclose, isfinite
import os
from pathlib import Path
import re
import sys
from time import perf_counter


M2_ENGINE = "fw-successor-m2"
M2_POLICY = "warm-forward-off-cruise-and-bare-neutral-v1"
VSM_CASE = "bare-neutral-low-speed"
REFERENCES = ("avl", "profile", "vsm")
MISSION_FILE = "fw-mission.json"
AVL_REFERENCE_SOURCES = ("commands.txt", "totals.txt", "stability.txt", "body.txt", "strips.txt", "cpoml.dat")
PROFILE_REFERENCE_SOURCES = ("strips.txt", "totals.txt", "airplane.avl")


def read_mission(data, revision):
    def reject(value):
        raise ValueError(f"Non-finite constant in M2 mission: {value}")

    mission = json.loads(data, parse_constant=reject)
    if (not isinstance(mission, dict) or mission.get("schema") != "fw-mission-v1"
            or mission.get("revision") != revision or not isinstance(mission.get("id"), str)
            or not mission["id"].strip()):
        raise ValueError("M2 requires an identified M0 mission matching the candidate revision")

    def number(value):
        return type(value) in (int, float) and isfinite(value)

    try:
        primary = mission["primary"]
        atmosphere = primary["atmosphere"]
        forward = mission["forward"]
        placements = [row for row in primary["placements"] if row["id"] == forward]
        if (not isinstance(forward, str) or not forward or len(placements) != 1
                or forward not in mission["cruise_placements"] or primary["mass_case"] != "expected"
                or atmosphere["day"] != "warm"):
            raise ValueError("M2 requires a declared warm expected forward cruise placement")
        placement = placements[0]
        cg = placement["cg_xyz_m"]
        if (not isinstance(cg, list) or len(cg) != 3 or any(not number(value) for value in cg)
                or not number(placement["mass_kg"]) or placement["mass_kg"] <= 0):
            raise ValueError("M2 requires finite declared forward mass and CG")
        for key in ("pressure_pa", "temperature_k", "density_kg_m3"):
            if not number(atmosphere[key]) or atmosphere[key] <= 0:
                raise ValueError(f"M2 requires a positive declared {key}")
        speeds = {}
        for name in ("cruise", "low_speed"):
            point = mission.get(name)
            speed = point.get("speed_m_s") if isinstance(point, dict) else None
            source = point.get("source") if isinstance(point, dict) else None
            if not number(speed) or speed <= 0 or not isinstance(source, str) or not source.strip():
                if name == "low_speed":
                    speeds[name] = None
                    continue
                raise ValueError("M2 requires a declared positive cruise speed and source")
            speeds[name] = dict(speed_ms=float(speed), source=source)
        hashes = mission["source_hashes"]
        identity = dict(hashes)
        if "workbook" not in identity or any(
            not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value) for value in identity.values()
        ):
            raise ValueError("M2 requires a valid mission workbook hash and valid hashes for declared sources")
    except (KeyError, TypeError) as error:
        raise ValueError("M2 mission has incomplete or malformed declarations") from error
    return dict(id=mission["id"], schema=mission["schema"], revision=revision, sha256=sha256(data).hexdigest(),
                source_hashes=identity, forward=forward, mass_kg=placement["mass_kg"], cg_xyz_m=cg,
                atmosphere={key: atmosphere[key] for key in ("day", "pressure_pa", "temperature_k", "density_kg_m3")},
                **speeds)


def check_mission_bindings(mission, bindings, geometry):
    hashes = bindings["input_hashes"]
    sources = mission["source_hashes"]
    condition = geometry["condition"]
    mass = geometry["mass"]
    if (sources["workbook"] != hashes["workbook.xlsx"]
            or sources.get("candidate_manifest", hashes["candidate.json"]) != hashes["candidate.json"]
            or condition["workbook_case"] != mission["forward"] or condition["mass_level"] != "expected"
            or condition["day"] != mission["atmosphere"]["day"]
            or condition["speed_ms"] != mission["cruise"]["speed_ms"]):
        raise ValueError("M2 mission disagrees with the bound candidate or operating condition")
    pairs = [(mass["mass_kg"], mission["mass_kg"]),
             *zip(mass["cg_xyz_m"], mission["cg_xyz_m"], strict=True)]
    pairs.extend((condition[key], mission["atmosphere"][key])
                 for key in ("pressure_pa", "temperature_k", "density_kg_m3"))
    if any(not isclose(actual, declared, rel_tol=1e-8, abs_tol=1e-9) for actual, declared in pairs):
        raise ValueError("M2 mission disagrees with the bound mass, CG or atmosphere")


def reference_identities(mission, vsm_enabled):
    """Bind the actual imported model locations, model data and package versions."""
    from .fw_successor_profile import PRIMARY_WINDOW, _policy

    policy = _policy(PRIMARY_WINDOW)
    neuralfoil = find_spec("neuralfoil")
    if neuralfoil is None or neuralfoil.origin is None:
        raise ImportError("M2 requires an installed NeuralFoil package")
    package = Path(neuralfoil.origin).parent
    models = sorted({policy["model_size"], "large"})
    weights = package / "nn_weights_and_biases"
    files = [Path(neuralfoil.origin), package / "main.py", weights / "scaled_input_distribution.npz",
             *(weights / f"nn-{name}.npz" for name in models)]
    profile = dict(policy=policy, python=sys.version,
                   runtime={name: version(name) for name in ("numpy", "scipy")},
                   package_sha256={file.relative_to(package).as_posix(): sha256(file.read_bytes()).hexdigest()
                                   for file in files})
    if not vsm_enabled:
        vsm = dict(status="disabled", reason="timing_control")
    elif mission["low_speed"] is None:
        vsm = dict(status="unavailable", reason="missing_low_speed_declaration")
    else:
        from .fw_successor_vsm import _solver_identity

        try:
            vsm = dict(status="available", solver=_solver_identity())
        except PackageNotFoundError as error:
            vsm = dict(status="unavailable", reason="vsm_dependency_missing", dependency=error.name)
        except ModuleNotFoundError as error:
            if error.name != "VSM":
                raise
            vsm = dict(status="unavailable", reason="vsm_dependency_missing", dependency=error.name)
    return dict(profile=profile, vsm=vsm)


def _counts_valid(counts):
    return isinstance(counts, dict) and bool(counts) and all(
        type(value) is int and value >= 0 for value in counts.values()
    )


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _vector(value, size=3):
    return isinstance(value, list) and len(value) == size and all(map(_number, value))


def valid_vsm_dispatch(dispatch):
    from .fw_successor_vsm_work import ACTIVE_VSM_WORK

    work = ACTIVE_VSM_WORK
    fields = ("requested_angle_dispatches", "refinement_dispatches", "native_invocations", "retries")
    if not isinstance(dispatch, dict) or set(dispatch) != {*fields, "limits"} or dispatch["limits"] != work.limits():
        return False
    if not all(type(dispatch[key]) is int and dispatch[key] >= 0 for key in fields):
        return False
    requested, refinements, native, retries = (dispatch[key] for key in fields)
    angles = requested + refinements
    return (requested <= len(work.angles_deg) and refinements <= work.refinements
            and (not refinements or requested == len(work.angles_deg))
            and native <= angles * work.native_per_angle
            and retries <= min(native // 2, angles * work.retries_per_angle))


def validate_reference(method, evidence, mission, identities, loads, *, source_hashes=None, bare_tip_y_m=None):
    """Reject broken branch outputs before publishing an observation or saving a run."""
    def require(condition):
        if not condition:
            raise ValueError(f"Inconsistent M2 {method} reference evidence")

    try:
        status = evidence["status"]
        if method == "vsm" and identities["vsm"]["status"] == "unavailable":
            require(evidence == identities["vsm"])
            return
        if method != "avl" and status == "unresolved" and evidence.get("reason") == "numerical_failure":
            require(_number(evidence["timing_s"]["total"]) and evidence["timing_s"]["total"] >= 0
                    and isinstance(evidence["detail"], str) and "strips" not in evidence and "samples" not in evidence)
            if method == "vsm":
                require(evidence["schema"] == "fw-successor-vsm-v2" and valid_vsm_dispatch(evidence["dispatch"]))
            return
        require(_number(evidence["timing_s"]["total"]) and evidence["timing_s"]["total"] >= 0)
        if method == "vsm":
            _validate_sweep(evidence, mission, identities["vsm"], require)
            return
        require(loads is not None)
        require(all(evidence["condition"][key] == value for key, value in loads["condition"].items()))
        native = loads["strips"]
        native_ids = [row["strip_id"] for row in native]
        require(all(type(identifier) is int for identifier in native_ids) and len(set(native_ids)) == len(native))
        sources = AVL_REFERENCE_SOURCES if method == "avl" else PROFILE_REFERENCE_SOURCES
        if method == "profile" and evidence["schema"] == "fw-successor-profile-v2":
            sources = (*sources, "body.txt")
        observed_hashes = evidence["source_sha256"]
        require(set(observed_hashes) == set(sources)
                and all(re.fullmatch(r"[a-f0-9]{64}", digest) for digest in observed_hashes.values()))
        if source_hashes is not None:
            require(observed_hashes == {name: source_hashes[name] for name in sources})
        if method == "avl":
            require(status == "complete" and evidence["schema"] == "fw-successor-avl-reference-v1")
            require(evidence["state"] == loads["state"] and evidence["solver"] == loads["solver"])
            _validate_avl(evidence, loads, native_ids, require)
            return
        require(status in {"complete", "unsupported"} and evidence["schema"] in
                {"fw-successor-profile-v1", "fw-successor-profile-v2"})
        require(evidence["policy"] == identities["profile"]["policy"])
        require(_counts_valid(evidence["counts"]) and evidence["counts"]["lifting_line_attempts"] == 0
                and evidence["counts"]["xfoil_attempts"] == 0)
        rows = evidence["strips"]
        require(_number(bare_tip_y_m) and bare_tip_y_m > 0)
        require([row["strip_id"] for row in rows] == native_ids)
        for row, bound in zip(rows, native, strict=True):
            require(type(row["strip_id"]) is int and isinstance(row["surface"], str) and bool(row["surface"])
                    and _vector(row["leading_edge_xyz_m"]))
            region = "tip_blend_or_fin" if abs(bound["leading_edge_xyz_m"][1]) > bare_tip_y_m else "wing"
            require(row["region"] == region)
            require(all(_number(row[key]) and row[key] > 0 for key in ("area_m2", "chord_m", "mach", "reynolds"))
                    and _number(row["target_cl"]))
            require(all(row[key] == bound[key] for key in ("surface", "leading_edge_xyz_m", "area_m2", "chord_m"))
                    and row["target_cl"] == bound["cl_local"] and row["mach"] == evidence["condition"]["mach"])
            if row["section_cd"] is None:
                require(row["profile_drag_n"] is None and bool(row.get("reason")))
            else:
                require(all(_number(row[key]) and row[key] >= 0 for key in ("section_cd", "profile_drag_n")))
        missing = [row["strip_id"] for row in rows if row["section_cd"] is None]
        coverage, budget = evidence["coverage"], evidence["drag_budget"]
        complete = not missing
        require(coverage["total_strips"] == len(rows) and coverage["supported_strips"] == len(rows) - len(missing)
                and coverage["missing_strip_ids"] == missing and coverage["complete"] is complete
                and budget["supports_dependent_power"] is (status == "complete")
                and bool(budget["omissions"]) and bool(evidence["source_sha256"]))
        known = fsum(row["profile_drag_n"] for row in rows if row["profile_drag_n"] is not None)
        known_drag, profile_drag = budget["known_profile_drag_n"], budget["profile_drag_n"]
        induced, native_induced = budget["trefftz_induced_drag_n"], loads["totals"]["trefftz_induced_drag_n"]
        require(_number(known_drag) and known_drag >= 0 and isclose(known_drag, known, abs_tol=1e-10))
        if native_induced >= 0:
            require(_number(induced) and induced >= 0 and isclose(induced, native_induced, abs_tol=1e-10))
        else:
            require(induced is None)
        tip_drag = budget["tip_blend_and_fin_profile_drag_n"]
        if complete:
            tip_sum = fsum(row["profile_drag_n"] for row in rows if row["region"] == "tip_blend_or_fin")
            require(_number(profile_drag) and profile_drag >= 0 and isclose(profile_drag, known, abs_tol=1e-10)
                    and _number(tip_drag) and tip_drag >= 0 and isclose(tip_drag, tip_sum, abs_tol=1e-10))
        else:
            require(profile_drag is tip_drag is None)
        total = budget["total_drag_n"]
        if status == "complete":
            require(complete and induced is not None and _number(total) and total >= 0
                    and isclose(total, known + induced, abs_tol=1e-10))
        else:
            require(total is None and bool(budget["reasons"]))
    except (KeyError, AttributeError, TypeError) as error:
        raise ValueError(f"Malformed M2 {method} reference evidence") from error


def _validate_avl(evidence, loads, native_ids, require):
    from .fw_successor_avl import transfer_body_moment

    def matches(actual, expected):
        return _vector(actual) and all(isclose(a, b, abs_tol=1e-11) for a, b in zip(actual, expected, strict=True))

    require(evidence["support"] == loads["support"] and evidence["axes"] == loads["axes"])
    force, reference, moment, mesh, stability, induced = (
        evidence[key] for key in ("force", "reference", "moment", "mesh", "stability", "induced_drag")
    )
    totals = loads["totals"]
    require(_vector(force["body_n"]) and force["body_n"] == totals["force_body_n"]
            and _vector(force["wind_n"]) and force["wind_n"] == totals["force_wind_n"]
            and force["closure"] == loads["closure"])
    dimensions = reference["dimensions"]
    require(all(_number(dimensions[key]) and dimensions[key] > 0 for key in ("area_m2", "span_m", "chord_m"))
            and _vector(reference["point_geometry_m"]) and _vector(reference["actual_cg_geometry_m"])
            and reference["actual_cg_geometry_m"] == loads["state"]["cg_xyz_m"])
    cg = loads["state"]["cg_xyz_m"]
    native_reference = totals.get("reference_xyz_m", cg)
    native_moment = totals.get("moment_body_about_reference_nm", totals.get("moment_body_about_cg_nm"))
    require(reference["point_geometry_m"] == native_reference and _vector(native_moment))
    require(matches(moment["body_about_reference_nm"], native_moment)
            and matches(moment["body_about_cg_nm"], transfer_body_moment(
                native_moment, force["body_n"], native_reference, cg
            )))
    moments = moment["strips"]
    require([row["strip_id"] for row in moments] == native_ids)
    for row, strip in zip(moments, loads["strips"], strict=True):
        require(type(row["strip_id"]) is int and _vector(row["quarter_chord_xyz_m"])
                and _vector(row["moment_body_about_quarter_chord_nm"]))
        require(matches(row["moment_body_about_reference_nm"], transfer_body_moment(
            row["moment_body_about_quarter_chord_nm"], strip["force_body_n"], row["quarter_chord_xyz_m"],
            native_reference,
        )))
    strip_sum = [fsum(row["moment_body_about_reference_nm"][axis] for row in moments) for axis in range(3)]
    residual = [summed - direct for summed, direct in zip(strip_sum, native_moment, strict=True)]
    tolerance = loads["closure"]["tolerance_n"] * max(dimensions["span_m"], dimensions["chord_m"])
    require(matches(moment["strip_sum_body_about_reference_nm"], strip_sum)
            and matches(moment["strip_residual_body_nm"], residual)
            and _number(moment["tolerance_nm"]) and tolerance > 0
            and isclose(moment["tolerance_nm"], tolerance, abs_tol=1e-12)
            and all(abs(value) <= tolerance for value in residual))
    surfaces = mesh["surfaces"]
    require(bool(surfaces) and all(isinstance(row["name"], str) and bool(row["name"])
                                   and type(row["chordwise_panels"]) is int and row["chordwise_panels"] > 0
                                   and type(row["strips"]) is int and row["strips"] > 0 for row in surfaces)
            and sum(row["strips"] for row in surfaces) == len(native_ids)
            and bool(re.fullmatch(r"[a-f0-9]{64}", mesh["lattice_sha256"]["airplane.avl"])))
    keys = {f"{coefficient}{variable}" for coefficient in ("CL", "CY", "CD", "Cl", "Cm", "Cn")
            for variable in ("a", "b", "p", "q", "r", "d01", "d02")}
    keys.update(("CDffd01", "CDffd02", "ed01", "ed02"))
    derivatives = stability["coefficients"]
    require(set(derivatives) == keys and all(map(_number, derivatives.values()))
            and _number(stability["neutral_point_x_geometry_m"]))
    require(all(_number(induced[key]) for key in ("coefficient", "force_n", "q_area_n"))
            and induced["coefficient"] == totals["coefficients"]["CDff"]
            and induced["force_n"] == totals["trefftz_induced_drag_n"] and induced["q_area_n"] > 0)


def _validate_sweep(evidence, mission, identity, require):
    from .fw_successor_vsm_events import CONFIDENCE, qualify_events
    from .fw_successor_vsm_polar import HALF_PANELS
    from .fw_successor_vsm_work import ACTIVE_VSM_WORK

    work = ACTIVE_VSM_WORK
    require(evidence["schema"] == "fw-successor-vsm-v2" and evidence["solver"] == identity["solver"])
    condition, counts, samples = (evidence[key] for key in ("condition", "counts", "samples"))
    require(condition["speed_ms"] == mission["low_speed"]["speed_ms"] and condition["fins"] is False
            and condition["elevon_deg"] == condition["thrust_n"] == 0
            and condition["workbook_case"] == mission["forward"] and condition["mass_level"] == "expected"
            and isclose(condition["mass_kg"], mission["mass_kg"], rel_tol=1e-8)
            and all(isclose(actual, declared, rel_tol=1e-8, abs_tol=1e-9) for actual, declared in zip(
                condition["moment_reference_xyz_m"], mission["cg_xyz_m"], strict=True))
            and all(isclose(condition[key], value, rel_tol=1e-8) if key != "day" else condition[key] == value
                    for key, value in mission["atmosphere"].items()))
    require(_counts_valid(counts) and counts["lifting_line_calls"] == counts["xfoil_calls"] == 0)
    require(counts["requested_states"] == len(work.angles_deg) and counts["attempted_states"] == len(samples)
            and counts["refinement_allowance"] == work.refinements
            and 0 <= counts["refinements"] <= work.refinements
            and len(samples) == len(work.angles_deg) + counts["refinements"])
    require([row["alpha_deg"] for row in samples[:len(work.angles_deg)]] == list(work.angles_deg)
            and len({row["id"] for row in samples}) == len(samples))
    require(valid_vsm_dispatch(evidence["dispatch"]) and evidence["dispatch"] == dict(limits=work.limits(),
            requested_angle_dispatches=counts["requested_states"], refinement_dispatches=counts["refinements"],
            native_invocations=counts["native_calls"], retries=counts["retries"]))
    for row in samples:
        audit = row.get("native_work", {})
        native, retries, updates = (audit.get(key, 0) for key in ("native_calls", "retries", "reynolds_updates"))
        require(all(type(value) is int and value >= 0 for value in (native, retries, updates)))
        require(native <= work.native_per_angle and retries <= work.retries_per_angle
                and int(native > 0) + retries + updates == native
                and (not row["strips"] or native > 0))
    for name in ("native_calls", "retries", "reynolds_updates"):
        require(counts[name] == sum(row.get("native_work", {}).get(name, 0) for row in samples))
    panel_ids = list(range(2 * HALF_PANELS))
    total_fields = (
        "lift_n", "drag_n", "trefftz_induced_drag_n", "pitch_nm", "cl", "cd", "cm",
        "lift_to_weight", "lift_minus_weight_n", "native_area_m2",
    )
    for row in samples:
        strips = row["strips"]
        require(row["speed_ms"] == condition["speed_ms"] and type(row["operating_supported"]) is bool
                and _number(row["alpha_deg"]) and _number(row["wall_seconds"]) and row["wall_seconds"] >= 0)
        if not strips:
            require(strips == [] and not row["operating_supported"] and
                    row["numerical_status"] == row["failure_reason"] == "solver_numerical_error"
                    and isinstance(row["detail"], str) and not set(total_fields).intersection(row))
            continue
        require([strip["strip_id"] for strip in strips] == panel_ids)
        require(all(_number(row[key]) for key in total_fields) and row["native_area_m2"] > 0
                and all(_vector(row[key]) for key in ("force_geometry_n", "moment_about_cg_geometry_nm",
                                                     "moment_residual_nm"))
                and _vector(row["force_residual_n"], 5))
        for strip in strips:
            _validate_panel(strip, require, CONFIDENCE)
        coverage = row["coverage"]
        supported_panels = sum(strip["operating_supported"] for strip in strips)
        require(coverage["panels"] == len(panel_ids) and coverage["supported_panels"] == supported_panels
                and _number(coverage["supported_area_fraction"]) and 0 <= coverage["supported_area_fraction"] <= 1
                and coverage["interior_peak_panels"] == sum(strip["peak"] is not None for strip in strips))
        numerical = row["numerical_status"]
        require(numerical in {"converged", "gamma_not_converged", "reynolds_not_converged", "strip_closure_failed"})
        accepted = numerical == "converged" and supported_panels == len(panel_ids)
        require(row["operating_supported"] is accepted)
        expected_reason = None if accepted else "section_polar_support_gap" if numerical == "converged" else numerical
        require(row["failure_reason"] == expected_reason)
    supported = sum(row["operating_supported"] for row in samples)
    expected = "complete" if supported == len(samples) else "operating_support_gap" if supported else "unresolved"
    require(counts["supported_states"] == supported and evidence["status"] == expected
            and evidence["events"] == qualify_events(samples) and bool(evidence["polar"]))


def _validate_panel(strip, require, confidence_floor):
    require(type(strip["strip_id"]) is int)
    require(all(_number(strip[key]) for key in ("y_m", "alpha_section_deg", "alpha_quarter_chord_deg",
                                                 "cl_section", "gamma_m2_s", "lift_n", "drag_n")))
    require(all(_number(strip[key]) and strip[key] > 0 for key in ("area_m2", "effective_chord_m", "re", "table_re")))
    require(all(_vector(strip[key]) for key in ("quarter_chord_xyz_m", "force_geometry_n",
                                                "moment_about_cg_geometry_nm")))
    edges = strip["edge_xyz_m"]
    require(isinstance(edges, list) and len(edges) == 2 and all(map(_vector, edges)))
    lookup, support, angle_clip, re_clip = (strip[key] for key in
        ("final_lookup_supported", "operating_supported", "trial_alpha_clipped", "refresh_re_clipped"))
    require(all(type(flag) is bool for flag in (lookup, support, angle_clip, re_clip)))
    confidence = strip["confidence"]
    require(_number(confidence) if lookup else confidence is None)
    require(support is (lookup and confidence >= confidence_floor and not angle_clip and not re_clip))
    peak = strip["peak"]
    require(isinstance(strip["peak_status"], str) and bool(strip["peak_status"]))
    if peak is None:
        require(strip["angle_margin_deg"] is None and strip["peak_status"] != "supported")
    else:
        require(support and strip["peak_status"] == "supported"
                and all(_number(peak[key]) for key in ("alpha_deg", "cl", "confidence"))
                and _vector(peak["flank_alpha_deg"], 2) and _vector(peak["flank_cl"], 2)
                and _number(strip["angle_margin_deg"]))


def run_references(prepared, mission, vsm_enabled, cutoff, solve_cruise, publish, *, vsm_identity=None, fail=None,
                   on_vsm_progress=None):
    """Publish each independently completed adapter and propagate unexpected failures."""
    from numpy.linalg import LinAlgError

    from .fw_successor_avl import enrich_avl
    from .fw_successor_native import NativeCutoff, _budget
    from .fw_successor_profile import run_profile
    from .fw_successor_vsm_work import ACTIVE_VSM_WORK, VSMDispatch

    latest_vsm = VSMDispatch(ACTIVE_VSM_WORK).record()

    def progress(dispatch):
        nonlocal latest_vsm
        latest_vsm = dispatch
        if on_vsm_progress is not None:
            on_vsm_progress(dispatch)

    def reference(method, operation):
        started = perf_counter()
        try:
            evidence = operation()
        except (ArithmeticError, LinAlgError) as error:
            evidence = dict(status="unresolved", reason="numerical_failure", detail=str(error),
                            timing_s={"total": perf_counter() - started})
            if method == "vsm":
                evidence.update(schema="fw-successor-vsm-v2", dispatch=latest_vsm)
        publish(method, evidence)

    def cruise():
        result = solve_cruise()
        started = perf_counter()
        _budget(cutoff)
        avl = enrich_avl(prepared, result)
        _budget(cutoff)
        publish("avl", dict(avl, status="complete", timing_s={"total": perf_counter() - started}))
        reference("profile", lambda: run_profile(prepared, result, cutoff=cutoff))

    if not vsm_enabled:
        cruise()
        return

    if vsm_identity is not None and vsm_identity["status"] == "unavailable":
        publish("vsm", vsm_identity)
        cruise()
        return

    if mission["low_speed"] is None:
        publish("vsm", dict(status="unavailable", reason="missing_low_speed_declaration"))
        cruise()
        return

    def sweep():
        try:
            from .fw_successor_vsm import run_vsm

            reference("vsm", lambda: run_vsm(prepared, mission["low_speed"]["speed_ms"],
                                             cutoff=cutoff, on_progress=progress))
        except NativeCutoff:
            raise
        except Exception as error:
            if fail is not None:
                fail("vsm", error)
            raise

    if len(os.sched_getaffinity(0)) >= 2:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(sweep)
            try:
                cruise()
            except NativeCutoff:
                pending.result()
                raise
            pending.result()
    else:
        cruise()
        sweep()
