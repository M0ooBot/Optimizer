"""Selective flow5 checks for directly verified powered mission states."""

from hashlib import sha256
from math import floor, isfinite, log10
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter

import numpy as np

from .fw_successor_flow_deck import CHORD, PLANE, POLAR, SPAN, contour_digest, sections, write_deck
from .fw_successor_mission import build_roster, fingerprint
from .fw_successor_native import NativeCutoff

LIFT_TOL_N = .015
AXIAL_TOL_N = .015
PITCH_TOL_NM = .002
TIMEOUT_S = 90
WORKER_SHA256 = "81baaa552947b28ef28917190967eff3c4000c7bddc31f5939ef8ff15765af75"
SECTIONS_SHA256 = "beebb555e44a272a3266bcb33aaa7a2f5f381c6ee3502d46c06f886f9da2c267"
CONTOUR_SHA256 = "1e308e9c8cd5ea3da16ec41a314b3c841b5f166d116b2956d944059bca6195c6"
PHASES = (
    ("cruise", "cruise", "level", "electrical_power_w", -1),
    ("climb", "launch", "steady", "climb_margin_m_s", 1),
)


class ComparisonGap(ValueError):
    """Clean numerical result without enough support to compare."""


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def select_flow5(mission_result, *, mission=None, roster=None):
    records = mission_result["records"]
    if roster is None:
        roster = build_roster(mission) if mission is not None else list(records.values())
    ledger = {}
    for phase, kind, mode, metric, direction in PHASES:
        considered, eligible = [], []
        for row in roster:
            if not row["primary"] or row["phase"] != kind or row["mode"] != mode:
                continue
            key = row["id"]
            considered.append(key)
            record = records.get(key, {})
            state = record.get("state", {})
            profile = state.get("profile") or {}
            if (record.get("execution") not in ("dispatched", "reused") or state.get("status") != "supported"
                    or not profile.get("coverage", {}).get("complete")
                    or not profile.get("drag_budget", {}).get("supports_dependent_power")
                    or not state.get("thrust_n", 0) > 0):
                continue
            if phase == "climb":
                rate = state.get("climb_rate_m_s")
                target = row["condition"].get("climb_target_m_s")
                value = rate - target if finite(rate) and finite(target) else None
            else:
                value = state.get(metric)
            if finite(value):
                eligible.append(dict(case_id=key, value=value, state_id=state["state_id"]))
        selected = min(eligible, key=lambda row: direction * row["value"], default=None)
        tied = [row["case_id"] for row in eligible if row["value"] == selected["value"]] if selected else []
        coverage = "absent" if not considered else ("complete" if len(eligible) == len(considered) else "partial")
        ledger[phase] = dict(metric=metric, considered_cases=considered, eligible=eligible,
                             selected=selected, ties=tied, coverage=coverage,
                             status="selected" if selected else ("absent" if not considered else "unresolved"))
    return ledger


def bind(record, prepared):
    condition = record["condition"]
    state = record["state"]
    reference = state["avl"]["reference"]
    if reference["dimensions"] != prepared.geometry["reference_dimensions"]:
        raise ValueError("Flow5 and AVL reference dimensions differ")
    cg = condition["cg_xyz_m"]
    if not np.allclose(reference["actual_cg_geometry_m"], cg, rtol=0., atol=1e-12):
        raise ValueError("Flow5 and AVL CG bindings differ")
    if abs(cg[1]) > 1e-12 or state["aileron_deg"] != 0:
        raise ComparisonGap("Symmetric flow5 translation cannot represent this lateral state")
    budget = state["profile"]["drag_budget"]
    rows = state["loads"].get("strips")
    if not rows:
        raise ComparisonGap("Native AVL span load evidence unavailable")
    avl = sorted([*sorted((row["edge_start_xyz_m"][1], row["edge_end_xyz_m"][1])),
                  -row["force_wind_n"][2]] for row in rows)
    if abs(sum(row[2] for row in avl) - state["lift_n"]) > state["loads"]["closure"]["tolerance_n"]:
        raise ValueError("AVL strip force evidence does not close")
    air = state["condition"]
    return dict(case_id=record["id"], state_id=state["state_id"], condition=condition,
                state_sha256=fingerprint(state), revision=prepared.bindings["revision"],
                geometry_hashes=prepared.bindings["input_hashes"], cg_xyz_m=cg, mass_kg=condition["mass_kg"],
                atmosphere={key: air[key] for key in ("density_kg_m3", "dynamic_viscosity_pa_s",
                                                      "pressure_pa", "temperature_k")},
                speed_m_s=condition["speed_m_s"], reference_dimensions=reference["dimensions"],
                lift_n=state["lift_n"], alpha_deg=state["alpha_deg"], elevator_deg=state["elevator_deg"],
                aileron_deg=state["aileron_deg"], gamma_deg=state["gamma_deg"],
                avl_induced_drag_n=budget["trefftz_induced_drag_n"], profile_drag_n=budget["profile_drag_n"],
                axial_residual_n=state["axial_excess_n"], normal_residual_n=state["normal_residual_n"],
                avl_pitch_residual_nm=state["pitch_residual_nm"],
                avl_pitch_nm=state["avl"]["moment"]["body_about_cg_nm"][1],
                thrust_moment_nm=state["thrust_moment_body_nm"][1], avl_projected_strips=avl)


def read_point(path, binding):
    lines = path.read_text(encoding="utf-8").splitlines()
    if (lines[:2] != [PLANE, POLAR] or len(lines) < 27 + 2 * SPAN
            or lines[26].split(",")[-7:] != [" Vd.x", " Vd.y", " Vd.z", " F.x", " F.y", " F.z", " γ"]):
        raise ComparisonGap("Unsupported flow5 operating point format")
    alpha, beta, phi, control, speed = [float(value) for value in lines[4].split(",")]
    cl, _, cy, cd, viscous, _, cm, cm_viscous, *_ = [float(value) for value in lines[7].split(",")]
    mass, x, y, z, *_ = [float(value) for value in lines[13].split(",") if value.strip()]
    reference = [binding["mass_kg"], *binding["cg_xyz_m"]]
    strips = np.array([[float(value) for value in row.removesuffix(", ").split(",")] for row in lines[27:27 + 2 * SPAN]])
    if (not np.isfinite([alpha, speed, cl, cd, cm]).all() or not np.isfinite(strips).all()
            or strips.shape != (2 * SPAN, 19) or any((beta, phi, control, viscous, cm_viscous))
            or abs(speed - binding["speed_m_s"]) > 5e-5 or abs(cy) > 1e-5 or cd <= 0
            or not np.allclose([mass, x, y, z], reference, rtol=5e-6, atol=1e-9)):
        raise ComparisonGap("Unsupported flow5 state or bound reference mismatch")
    q = .5 * binding["atmosphere"]["density_kg_m3"] * binding["speed_m_s"] ** 2
    qs = q * binding["reference_dimensions"]["area_m2"]
    return dict(alpha_deg=alpha, speed_m_s=speed, lift_n=cl * qs, induced_drag_n=cd * qs, cm=cm,
                pressure_pitch_nm=cm * qs * binding["reference_dimensions"]["chord_m"]), strips


def read_attempt(folder, binding, requested):
    try:
        worker = json.loads((folder / "worker.json").read_bytes())
    except (FileNotFoundError, json.JSONDecodeError) as error:
        raise RuntimeError("Flow5 worker returned without a valid status") from error
    if worker["status"] == "refused":
        raise RuntimeError(f"Flow5 worker refused the deck: {worker.get('reason')}")
    if worker["status"] == "numerical_errors":
        raise ComparisonGap("Flow5 worker reported a numerical error")
    if worker["status"] != "exported":
        raise RuntimeError(f"Unexpected flow5 worker status: {worker['status']}")
    if worker.get("mesh_export_error"):
        raise ComparisonGap(worker["mesh_export_error"])
    native = sorted((folder / "native" / PLANE / POLAR).glob("*.csv"))
    if len(native) != requested or worker["retained_3d_points"] != requested:
        raise ComparisonGap("Incomplete flow5 operating point evidence")
    if worker["requested_3d_states"] != requested or worker["mesh_constructions"] != 1:
        raise RuntimeError("Flow5 worker exceeded planned work")
    try:
        points = sorted((read_point(path, binding) for path in native), key=lambda point: point[0]["alpha_deg"])
    except (ValueError, IndexError) as error:
        raise ComparisonGap(f"Cannot parse native operating point evidence: {error}") from error
    return points


def matched_incidence(baseline, target):
    lifts = [point["lift_n"] for point in baseline]
    if not np.isfinite(lifts).all() or np.any(np.diff(lifts) <= 0) or not lifts[0] <= target <= lifts[-1]:
        raise ComparisonGap("Monotone lift bracket does not contain the AVL lift")
    return float(np.interp(target, lifts, [point["alpha_deg"] for point in baseline]))


def bracket_range(center):
    lower = min(max(center - 4, -15), 7)
    return lower, lower + 8, 2


def verify_angles(points, angles):
    """Compare observed to commanded incidence at native CSV precision."""
    lower, upper, step = angles
    expected = [lower + index * step for index in range(round((upper - lower) / step) + 1)]
    if len(points) != len(expected):
        raise ComparisonGap("Flow5 incidence roster is incomplete")
    for point, command in zip(points, expected, strict=True):
        tolerance = .5 * 10. ** (floor(log10(abs(command))) - 5) if command else 0.
        observed = point["alpha_deg"]
        if not isfinite(observed) or abs(observed - command) > tolerance + 1e-12:
            raise ComparisonGap(f"Flow5 incidence differs from its command ({observed:g} vs {command:g} degrees)")


def verify_worker(worker):
    if sha256(worker.read_bytes()).hexdigest() != WORKER_SHA256:
        raise ValueError("Flow5 executable differs from the qualified production worker")


def qualified_contour(prepared):
    if (not prepared.bindings.get("fins")
            or prepared.bindings["input_hashes"].get("sections.json") != SECTIONS_SHA256
            or prepared.full_airplane is None or prepared.vsm_geometry is None
            or len(prepared.full_airplane.wings) != 1 or contour_digest(prepared) != CONTOUR_SHA256):
        raise ComparisonGap("Geometry has no qualified B19 flow5 contour translation")


def distribution(folder, binding, point, strips):
    try:
        mesh = np.loadtxt(folder / "mesh.csv", delimiter=",")
    except (FileNotFoundError, ValueError) as error:
        raise ComparisonGap("Matched flow5 attempt is missing usable mesh evidence") from error
    if mesh.shape != (2 * SPAN, 6) or not np.isfinite(mesh).all():
        raise ComparisonGap("Matched flow5 attempt has incomplete trailing vectors")
    rho = binding["atmosphere"]["density_kg_m3"]
    angle = np.radians(point["alpha_deg"])
    c, s = np.cos(angle), np.sin(angle)
    strength = rho * strips[:, 18, None]
    velocity = point["speed_m_s"] * np.array([c, 0., s])
    free = strength * np.cross(velocity, mesh[:, 3:])
    wake = strength * np.cross(strips[:, 12:15], mesh[:, 3:])
    wind = (free + wake) @ [[-s, c], [0., 0.], [c, s]]
    closure = wind.sum(axis=0) - [point["lift_n"], point["induced_drag_n"]]
    free_error = float(np.max(np.abs(free - strips[:, 15:18])))
    if (free_error > 2e-6 or np.max(np.abs(closure)) > 2e-5
            or np.max(np.abs(wind - wind[::-1])) > 2e-5):
        raise ComparisonGap(f"Flow5 strip forces fail closure ({closure.tolist()} N, free {free_error:g} N)")
    left, right = mesh[:, 1] - mesh[:, 4] / 2, mesh[:, 1] + mesh[:, 4] / 2
    if np.any(right <= left) or not np.allclose(right[:-1], left[1:], atol=1e-8, rtol=0.):
        raise ComparisonGap("Flow5 projected strip boundaries are discontinuous")
    rows = np.column_stack([left, right, wind])
    return dict(projected_strips=rows.tolist(), columns=["left_m", "right_m", "lift_n", "induced_drag_n"],
                free_force_geometry_n=free.tolist(), wake_force_geometry_n=wake.tolist(),
                max_freestream_error_n=free_error, lift_closure_n=float(closure[0]),
                drag_closure_n=float(closure[1]))


def loading_difference(avl, flow):
    avl = np.asarray(avl)
    flow = np.asarray(flow)
    avl, flow = [rows[rows[:, 0] >= -1e-10] for rows in (avl, flow)]
    for rows in (avl, flow):
        if (not len(rows) or abs(rows[0, 0]) > 1e-8 or rows[:, 2].sum() <= 0.
                or np.any(rows[:, 1] <= rows[:, 0])
                or not np.allclose(rows[:-1, 1], rows[1:, 0], atol=1e-8, rtol=0.)):
            raise ComparisonGap("Cannot compare noncontiguous native half-wing loading")
    y = np.union1d(avl[:, :2], flow[:, :2])
    curves = [np.interp(y, np.r_[rows[0, 0], rows[:, 1]],
                        np.r_[0., np.cumsum(rows[:, 2]) / rows[:, 2].sum()]) for rows in (avl, flow)]
    delta = np.abs(curves[0] - curves[1])
    return dict(projected_y_m=float(y[delta.argmax()]), max_half_lift_difference_pp=float(100 * delta.max()))


def compare(folder, binding, point, strips):
    error = point["lift_n"] - binding["lift_n"]
    if abs(error) > LIFT_TOL_N:
        raise ComparisonGap(f"Direct flow5 match missed AVL lift by {error:g} N")
    loads = distribution(folder, binding, point, strips)
    induced = point["induced_drag_n"] - binding["avl_induced_drag_n"]
    before = binding["axial_residual_n"]
    after = before - induced
    pitch = point["pressure_pitch_nm"] + binding["thrust_moment_nm"]
    return dict(status="compared", point=point, lift_error_n=error, distribution=loads,
                loading=loading_difference(binding["avl_projected_strips"], loads["projected_strips"]),
                incidence_delta_deg=point["alpha_deg"] - binding["alpha_deg"],
                induced_drag_delta_n=induced, axial_residual_with_flow5_n=after,
                axial_tolerance_crossed=(abs(before) > AXIAL_TOL_N) != (abs(after) > AXIAL_TOL_N),
                hypothetical_pitch_residual_nm=pitch, pitch_difference_nm=point["pressure_pitch_nm"] - binding["avl_pitch_nm"],
                pitch_discrepancy=abs(pitch) > PITCH_TOL_NM)


def invoke(worker, folder, *, cutoff=None, on_process=None):
    environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=str(folder / "config"),
                       OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    remaining = TIMEOUT_S if cutoff is None else cutoff - perf_counter()
    if remaining <= 0:
        raise NativeCutoff("Flow5 request deadline expired before dispatch")
    with (folder / "worker.log").open("wb") as log:
        with subprocess.Popen([worker, folder], cwd=folder, env=environment, stdout=log,
                              stderr=subprocess.STDOUT) as process:
            try:
                if on_process is not None:
                    on_process("native_started", process)
                process.wait(timeout=min(TIMEOUT_S, remaining))
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                if on_process is not None:
                    on_process("native_finished", process)
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, process.args)


def artifact_hashes(folder):
    return {path.relative_to(folder).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def run_flow5(mission_result, *, prepared, worker, output, enabled=True, read_case=None, mission=None,
              phases=None, roster=None, cutoff=None, on_invocation=None):
    """Return separately published diagnostics and hash-indexed native files under output."""
    selected = select_flow5(mission_result, mission=mission, roster=roster)
    if phases is not None:
        selected = {phase: selected[phase] for phase in phases}
    result = dict(schema="fw-successor-flow5-v1", mission_identity=mission_result["identity"],
                  selection=selected, enabled=enabled, method="flow5 v7.58 thick inviscid triangles",
                  mesh=dict(half_span_strips=SPAN, chord_divisions=CHORD),
                  axes=dict(geometry=["aft", "right", "up"], pitch_positive="nose up",
                            loads="positive lift normal to velocity and positive induced drag against velocity"),
                  comparisons={}, counts=dict(cases=0, native_invocations=0, operating_points=0, retries=0))
    if not enabled or not any(row["selected"] for row in selected.values()):
        return result
    if mission is not None and mission_result["identity_data"]["mission"] != fingerprint(mission):
        raise ValueError("Flow5 mission declaration does not match mission evidence")
    solver = mission_result["identity_data"]["solver"]
    if (prepared.bindings["revision"] != solver["revision"]
            or prepared.bindings["input_hashes"] != solver["input_hashes"]):
        raise ValueError("Flow5 geometry does not match mission evidence")
    output, worker = Path(output).resolve(), Path(worker).resolve()
    output.mkdir(exist_ok=phases is not None)
    for phase, row in selected.items():
        if row["selected"] is None:
            continue
        key = row["selected"]["case_id"]
        record = read_case(key) if read_case else mission_result["records"][key]
        expected = mission_result["records"][key]
        if (record["id"] != key or record["condition"] != expected["condition"]
                or fingerprint(record["state"]) != expected["observation_hashes"]["full"]):
            raise ValueError(f"Flow5 received misbound dense evidence for {key}")
        folder = output / phase
        folder.mkdir()
        start = perf_counter()
        observation = dict(case_id=key, counts=dict(native_invocations=0, operating_points=0), timings_s={})
        result["comparisons"][phase] = observation
        result["counts"]["cases"] += 1

        def attempt(name, angles, size):
            path = folder / name
            began = perf_counter()
            write_deck(path, geometry, binding, angles)
            wrote = perf_counter()
            verify_worker(worker)
            result["worker_sha256"] = WORKER_SHA256
            reaped = None
            returned_points = 0

            def mark_started():
                for counts in (result["counts"], observation["counts"]):
                    counts["native_invocations"] += 1
                    counts["operating_points"] += size

            def process_event(event, process):
                nonlocal reaped
                payload = dict(event=event, case_id=f"flow5.{phase}", source_case_id=key,
                               attempt_id=f"flow5:{phase}:{name}:{process.pid}", work_id=f"flow5.{phase}.{name}",
                               pid=process.pid, operating_points=size, returncode=process.returncode)
                if event == "native_started":
                    mark_started()
                    if on_invocation is not None:
                        on_invocation(payload)
                else:
                    reaped = payload

            returned = None
            try:
                if on_invocation is None and cutoff is None:
                    invoke(worker, path)
                    mark_started()
                else:
                    invoke(worker, path, cutoff=cutoff, on_process=process_event)
                returned = perf_counter()
                points = read_attempt(path, binding, size)
                returned_points = len(points)
                verify_angles([point for point, _ in points], angles)
                return points
            finally:
                if returned is not None:
                    observation["timings_s"][name] = dict(deck=wrote - began, worker=returned - wrote,
                                                           read=perf_counter() - returned)
                if reaped is not None and on_invocation is not None:
                    on_invocation(dict(reaped, status="returned" if returned_points else "failed",
                                       operating_points_completed=returned_points))

        try:
            qualified_contour(prepared)
            binding = bind(record, prepared)
            observation["binding"] = binding
            geometry = sections(prepared, binding["elevator_deg"])
            sweep = attempt("bracket", bracket_range(binding["alpha_deg"]), 5)
            observation["bracket"] = [point for point, _ in sweep]
            angle = matched_incidence(observation["bracket"], binding["lift_n"])
            observation["requested_alpha_deg"] = angle
            (point, strips), = attempt("direct", (angle, angle, 1), 1)
            observation["direct"] = point
            reconstruct = perf_counter()
            try:
                observation.update(compare(folder / "direct", binding, point, strips))
            finally:
                observation["timings_s"]["reconstruction"] = perf_counter() - reconstruct
        except ComparisonGap as error:
            observation.update(status="unresolved", reason=str(error))
        except (OSError, subprocess.SubprocessError) as error:
            if on_invocation is None:
                raise
            if cutoff is not None and perf_counter() >= cutoff:
                raise NativeCutoff("Flow5 request deadline expired during dispatch") from error
            observation.update(status="unresolved", reason=f"Flow5 comparison process failed: {error}")
        hashing = perf_counter()
        observation["artifacts"] = artifact_hashes(folder)
        observation["timings_s"]["artifact_hashes"] = perf_counter() - hashing
        observation["elapsed_s"] = perf_counter() - start
    return result
