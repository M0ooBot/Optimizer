"""Mission binding and independent direct-reference branches for M2."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from math import isclose, isfinite
import os
import re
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


def run_references(prepared, mission, vsm_enabled, cutoff, solve_cruise, publish):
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

    if mission["low_speed"] is None:
        publish("vsm", dict(status="unavailable", reason="missing_low_speed_declaration"))
        cruise()
        return

    def sweep():
        from .fw_successor_vsm import run_vsm

        def solve():
            try:
                return run_vsm(prepared, mission["low_speed"]["speed_ms"], cutoff=cutoff)
            except ModuleNotFoundError as error:
                if error.name != "VSM":
                    raise
                return dict(status="unavailable", reason="vsm_dependency_missing")

        reference("vsm", solve)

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
