"""Mission binding and independent direct-reference branches for M2."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from importlib.util import find_spec
import json
from math import isclose, isfinite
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


def validate_reference(method, evidence, mission, identities, loads):
    """Reject broken branch outputs before publishing an observation or saving a run."""
    def require(condition):
        if not condition:
            raise ValueError(f"Inconsistent M2 {method} reference evidence")

    def number(value):
        return type(value) in (int, float) and isfinite(value)

    try:
        status = evidence["status"]
        if method == "vsm" and identities["vsm"]["status"] == "unavailable":
            require(evidence == identities["vsm"])
            return
        if method != "avl" and status == "unresolved" and evidence.get("reason") == "numerical_failure":
            require(number(evidence["timing_s"]["total"]) and evidence["timing_s"]["total"] >= 0
                    and isinstance(evidence["detail"], str) and "strips" not in evidence and "samples" not in evidence)
            return
        require(number(evidence["timing_s"]["total"]) and evidence["timing_s"]["total"] >= 0)
        if method == "vsm":
            _validate_sweep(evidence, mission, identities["vsm"], require)
            return
        require(loads is not None)
        require(all(evidence["condition"][key] == value for key, value in loads["condition"].items()))
        native_ids = [row["strip_id"] for row in loads["strips"]]
        if method == "avl":
            require(status == "complete" and evidence["schema"] == "fw-successor-avl-reference-v1")
            require(evidence["state"] == loads["state"] and evidence["solver"] == loads["solver"])
            require(all(isinstance(evidence[key], dict) and evidence[key] for key in
                        ("force", "reference", "mesh", "stability", "induced_drag", "source_sha256")))
            require(evidence["support"] == loads["support"])
            require([row["strip_id"] for row in evidence["moment"]["strips"]] == native_ids)
            return
        require(status in {"complete", "unsupported"} and evidence["schema"] == "fw-successor-profile-v1")
        require(evidence["policy"] == identities["profile"]["policy"])
        require(_counts_valid(evidence["counts"]) and evidence["counts"]["lifting_line_attempts"] == 0
                and evidence["counts"]["xfoil_attempts"] == 0)
        rows = evidence["strips"]
        require([row["strip_id"] for row in rows] == native_ids)
        missing = [row["strip_id"] for row in rows if row["section_cd"] is None]
        coverage, budget = evidence["coverage"], evidence["drag_budget"]
        complete = not missing
        require(coverage["total_strips"] == len(rows) and coverage["supported_strips"] == len(rows) - len(missing)
                and coverage["missing_strip_ids"] == missing and coverage["complete"] is complete
                and budget["supports_dependent_power"] is (status == "complete")
                and bool(budget["omissions"]) and bool(evidence["source_sha256"]))
        require(all(number(row["profile_drag_n"]) if row["section_cd"] is not None else row["profile_drag_n"] is None
                    for row in rows))
        require(number(budget["profile_drag_n"]) if complete else budget["profile_drag_n"] is None)
        if status == "complete":
            require(complete and number(budget["total_drag_n"]))
        else:
            require(budget["total_drag_n"] is None and bool(budget["reasons"]))
    except (KeyError, AttributeError, TypeError) as error:
        raise ValueError(f"Malformed M2 {method} reference evidence") from error


def _validate_sweep(evidence, mission, identity, require):
    from .fw_successor_vsm import ANGLES_DEG, REFINEMENT_LIMIT

    require(evidence["schema"] == "fw-successor-vsm-v1" and evidence["solver"] == identity["solver"])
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
    require(counts["requested_states"] == len(ANGLES_DEG) and counts["attempted_states"] == len(samples)
            and counts["refinement_allowance"] == REFINEMENT_LIMIT
            and 0 <= counts["refinements"] <= REFINEMENT_LIMIT
            and len(samples) == len(ANGLES_DEG) + counts["refinements"])
    require([row["alpha_deg"] for row in samples[:len(ANGLES_DEG)]] == list(ANGLES_DEG)
            and len({row["id"] for row in samples}) == len(samples))
    for row in samples:
        strips = row["strips"]
        require(row["speed_ms"] == condition["speed_ms"] and type(row["operating_supported"]) is bool)
        if strips:
            require(row["coverage"]["panels"] == len(strips)
                    and row["coverage"]["supported_panels"] == sum(strip["operating_supported"] for strip in strips))
        else:
            require(not row["operating_supported"] and bool(row["failure_reason"]))
    supported = sum(row["operating_supported"] for row in samples)
    expected = "complete" if supported == len(samples) else "operating_support_gap" if supported else "unresolved"
    require(counts["supported_states"] == supported and evidence["status"] == expected
            and all(key in evidence["events"] for key in ("local", "wing", "link_gap_reasons")) and bool(evidence["polar"]))


def run_references(prepared, mission, vsm_enabled, cutoff, solve_cruise, publish, *, vsm_identity=None, fail=None):
    """Publish each independently completed adapter and propagate unexpected failures."""
    from numpy.linalg import LinAlgError

    from .fw_successor_avl import enrich_avl
    from .fw_successor_native import NativeCutoff, _budget
    from .fw_successor_profile import run_profile

    def reference(method, operation):
        started = perf_counter()
        try:
            evidence = operation()
        except (ArithmeticError, LinAlgError) as error:
            evidence = dict(status="unresolved", reason="numerical_failure", detail=str(error),
                            timing_s={"total": perf_counter() - started})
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

            reference("vsm", lambda: run_vsm(prepared, mission["low_speed"]["speed_ms"], cutoff=cutoff))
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
