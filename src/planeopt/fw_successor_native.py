"""One isolated, native, power-off flying-wing cruise observation."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from importlib.metadata import version
from math import cos, isfinite, radians, sin
from pathlib import Path
import re
import signal
import subprocess
import sys
from time import perf_counter

import numpy as np
from scipy.spatial.transform import Rotation

from . import fingerprint
from .mvp_evaluate import _mass_setup, _read_bound_inputs, hand_launch_policy
from .mvp_flight import GRAVITY
from .mvp_fw_avl import FlyingWingAVL, _validity_gap, default_avl_command


ENGINE = "fw-successor-m1"
POLICY = "warm-forward-expected-power-off-v1"
TIMEOUT_S = 120.
# Windows Popen.kill() calls TerminateProcess with exit code 1.
_WINDOWS = sys.platform == "win32"
_KILL_RETURNCODE = 1 if _WINDOWS else -signal.SIGKILL


@dataclass(frozen=True)
class PreparedNative:
    geometry: dict
    bindings: dict
    avl: object
    vsm_airplane: object = None
    vsm_geometry: object = None
    full_airplane: object = None


@dataclass(frozen=True)
class NativeResult:
    loads: dict
    artifacts: dict[str, bytes]
    counts: dict


def _installation(bound, case):
    channel, = bound.inputs.power_channels
    motor_id, prop_id, _ = channel
    motor = bound.inputs.parts[motor_id]
    prop = bound.inputs.parts[prop_id]
    stations = bound.inputs.cases[case].placements
    motor_station = stations[motor_id] or motor.station_xyz_m
    prop_station = stations[prop_id] or prop.station_xyz_m
    wing, = bound.candidate.bare_airplane.wings
    root = wing.xsecs[0]
    chord_interval = [float(root.xyz_le[0]), float(root.xyz_le[0] + root.chord)]
    prop_catalog = bound.catalog.get(prop.catalog_id, {})
    prop_geometry = prop_catalog.get("geometry_mm") or {}
    hub = prop_geometry.get("hub_axis")
    diameter = prop_geometry.get("swept_diameter_mm")
    limits = prop_geometry.get("swept_axial_limits_mm")
    endpoints = None
    disc_axis = None
    if hub and limits and prop_station is not None:
        axis = np.asarray(hub["direction"])
        base = np.asarray(hub["base"])
        rotation = Rotation.from_euler("xyz", prop.rotation_xyz_deg or (0., 0., 0.), degrees=True)
        points = base - (base @ axis) * axis + np.outer(limits, axis)
        endpoints = (rotation.apply(points / 1000) + prop_station).tolist()
        disc_axis = rotation.apply(axis).tolist()

    motor_geometry = bound.catalog.get(motor.catalog_id, {}).get("geometry_mm") or {}
    envelope = motor_geometry.get("envelope")
    motor_x_bounds = None
    if envelope and motor_station is not None:
        from itertools import product

        corners = list(product(*zip(envelope["min"], envelope["max"], strict=True)))
        rotation = Rotation.from_euler("xyz", motor.rotation_xyz_deg or (0., 0., 0.), degrees=True)
        xs = (rotation.apply(np.asarray(corners) / 1000) + motor_station)[:, 0]
        motor_x_bounds = [float(xs.min()), float(xs.max())]

    nominal_disc = False
    if endpoints is None and prop_station is not None and motor.thrust_axis_xyz and prop_catalog.get("diameter_in"):
        nominal_disc = True
        diameter = 25.4 * prop_catalog["diameter_in"]
        disc_axis = motor.thrust_axis_xyz
    disc_x_bounds = None
    if (endpoints or nominal_disc) and diameter:
        radial_x = diameter / 2000 * np.sqrt(max(0., 1 - disc_axis[0] ** 2))
        xs = [point[0] for point in (endpoints or [prop_station])]
        disc_x_bounds = [float(min(xs) - radial_x), float(max(xs) + radial_x)]

    def screen(interval):
        if interval is None:
            return "unresolved"
        if min(interval[1], chord_interval[1]) >= max(interval[0], chord_interval[0]):
            return "possible_overlap"
        return "separate_at_root_chord"

    return dict(
        frame="geometry: x aft, y right, z up", model="uncut",
        motor=dict(part_id=motor_id, catalog_id=motor.catalog_id, station_xyz_m=motor_station,
                   thrust_point_xyz_m=motor.thrust_point_xyz_m, thrust_axis_xyz=motor.thrust_axis_xyz,
                   rotation_xyz_deg=motor.rotation_xyz_deg, envelope_x_bounds_m=motor_x_bounds),
        propeller_disc=dict(part_id=prop_id, catalog_id=prop.catalog_id, station_xyz_m=prop_station,
                            diameter_mm=diameter, rotation_xyz_deg=prop.rotation_xyz_deg, axis_xyz=disc_axis,
                            sweep_endpoints_xyz_m=endpoints, sweep_x_bounds_m=disc_x_bounds,
                            geometry_basis="nominal zero-thickness disc" if nominal_disc else "catalog swept bounds"),
        interference=dict(method="root chord axial projection screen", root_chord_x_bounds_m=chord_interval,
                          motor=screen(motor_x_bounds), disc=screen(disc_x_bounds)),
        cutout=dict(state="unresolved", basis="Actual motor envelope and swept-disc CAD with post-cut clearance",
                    motor_relief="check transformed motor envelope against wing skin and internal structure",
                    disc_relief="check full swept assembly against wing skin at 15 mm clearance",
                    required_disc_clearance_mm=15.),
        W9="open", W10="open",
    )


def prepare_native(design_folder, revision, *, catalog_dir=None, avl_command=None, fins=True, speed_ms=None,
                   allow_static_template=False, claf=None):
    """Bind one exported flying wing to its installed cruise mass and AVL build."""
    design = Path(design_folder)
    if catalog_dir is None:
        catalog_dir = design.parent.parent / "catalog"
    bound = _read_bound_inputs(design, revision, None, None, Path(catalog_dir), "auto")
    if not bound.hand_launch or bound.candidate is None or bound.candidate.fw_geometry is None:
        raise ValueError("Native cruise requires a hand-launch flying-wing export")
    if type(fins) is not bool:
        raise ValueError("fins must be a boolean")
    speed = bound.candidate.manifest.get("study", {}).get("cruise_speed_ms") if speed_ms is None else speed_ms
    if (type(speed) not in (int, float) or not isfinite(speed) or speed < 0
            or speed == 0 and not allow_static_template):
        raise ValueError("Native cruise requires the declared positive cruise speed")
    placements = {name: case.placements.get("battery") for name, case in bound.inputs.cases.items()}
    if not placements or any(station is None for station in placements.values()):
        raise ValueError("Native cruise requires declared battery placements")
    case = min(placements, key=lambda name: placements[name][0])
    mass_at, _ = _mass_setup(bound.candidate, bound.inputs, bound.catalog, bound.hashes, hand_launch=True)
    mass = mass_at(case, 0., level="expected")
    if (mass.missing or mass.mass_kg is None or mass.cg_xyz_m is None or
            not all(map(isfinite, (mass.mass_kg, *mass.cg_xyz_m))) or mass.mass_kg <= 0):
        raise ValueError("Native cruise requires finite installed expected mass and CG")
    atmosphere = max(hand_launch_policy(bound.intent["flight_cases"])[:2],
                     key=lambda day: day.temperature_k)
    avl = FlyingWingAVL(bound.candidate, executable=avl_command or default_avl_command(), fins=fins, claf=claf)
    if not avl.executable:
        raise ValueError("Native cruise requires a readable AVL executable")
    command = avl.executable
    condition = dict(phase="cruise", power_mode="off", basis="matched weight and pitch moment at actual CG",
                     day="warm", workbook_case=case, mass_level="expected", fins=fins, speed_ms=float(speed),
                     pressure_pa=atmosphere.pressure_pa, temperature_k=atmosphere.temperature_k,
                     density_kg_m3=atmosphere.rho, thrust_n=0.)
    plane = avl.airplane
    analysis = avl.analysis(speed, atmosphere.asb(), mass.cg_xyz_m)
    surfaces = [
        dict(name=surface.name, sections=[
            dict(leading_edge_xyz_m=np.asarray(section.xyz_le).tolist(),
                 chord_m=float(section.chord), twist_deg=float(section.twist))
            for section in surface.xsecs
        ])
        for surface in analysis.airplane.wings
    ]
    geometry = dict(reference_dimensions=dict(area_m2=float(plane.s_ref), span_m=float(plane.b_ref),
                                              chord_m=float(plane.c_ref)),
                    mass=asdict(mass), installation=_installation(bound, case), condition=condition, surfaces=surfaces)
    solver = dict(method="stock AVL direct trim", executable=command,
                  executable_sha256=sha256(Path(command).read_bytes()).hexdigest(), claf=avl.claf,
                  versions={name: version(name) for name in ("aerosandbox", "numpy", "scipy")})
    bindings = dict(engine=ENGINE, policy=POLICY, revision=revision, input_hashes=bound.hashes,
                    model_sha256=fingerprint._package_digest().hex(), solver=solver, fins=fins)
    return PreparedNative(geometry, bindings, analysis, bound.candidate.bare_airplane,
                          bound.candidate.fw_geometry, bound.candidate.airplane)


class NativeCutoff(TimeoutError):
    """The caller's request budget expired."""


def _budget(cutoff):
    if cutoff is None:
        return TIMEOUT_S
    remaining = cutoff - perf_counter()
    if remaining <= 0:
        raise NativeCutoff("Native cruise work cutoff expired")
    return min(TIMEOUT_S, remaining)


def run_native(prepared, work_dir, *, cutoff=None, on_invocation=None, on_before_invocation=None):
    """Run one AVL operating point in an isolated child directory of work_dir."""
    from tempfile import TemporaryDirectory

    _budget(cutoff)
    with TemporaryDirectory(prefix="native-avl-", dir=work_dir) as folder:
        return _run(prepared, Path(folder), cutoff, on_invocation, on_before_invocation)


def _run(prepared, directory, cutoff, on_invocation, on_before_invocation, *, fixed_state=None):
    geometry, avl = prepared.geometry, prepared.avl
    condition = geometry["condition"]
    q = .5 * condition["density_kg_m3"] * condition["speed_ms"] ** 2
    weight = geometry["mass"]["mass_kg"] * GRAVITY
    target_cl = weight / (q * geometry["reference_dimensions"]["area_m2"])
    lattice = directory / "airplane.avl"
    content = avl.write_avl(lattice)
    lattice.write_text(content.replace(str(directory) + "/", "").replace(str(directory) + chr(92), ""),
                       encoding="utf-8")
    trim_commands = [f"a c {target_cl:.12g}", "d1 pm 0"] if fixed_state is None else []
    commands = [*avl._default_keystroke_file_contents(), *trim_commands,
                "x", "ft totals.txt", "fsb body.txt", "st stability.txt", "mrf", "fs strips.txt",
                "cpom", "", "quit", ""]
    deck = "\n".join(commands).encode("ascii")
    executable = prepared.bindings["solver"]["executable"]
    if sha256(Path(executable).read_bytes()).hexdigest() != prepared.bindings["solver"]["executable_sha256"]:
        raise ValueError("AVL executable changed after binding")
    command = [executable, "airplane.avl"]
    with (directory / "stdout.txt").open("wb") as stdout, (directory / "stderr.txt").open("wb") as stderr:
        if on_before_invocation is not None:
            on_before_invocation()
        started = perf_counter()
        deadline = started + TIMEOUT_S
        caller_limited = cutoff is not None and cutoff < deadline
        if caller_limited:
            deadline = cutoff
        _budget(cutoff)
        with subprocess.Popen(command, cwd=directory, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr) as process:
            try:
                if on_invocation is not None:
                    on_invocation()
                process.communicate(deck, timeout=max(0., deadline - perf_counter()))
            except subprocess.TimeoutExpired as error:
                if process.poll() is None:
                    process.kill()
                    # Windows kill() sets returncode if the process already exited.
                    terminated = not _WINDOWS or process.returncode is None
                    if process.wait() == _KILL_RETURNCODE and terminated:
                        if caller_limited:
                            raise NativeCutoff("Native cruise work cutoff expired") from error
                        raise
            except BaseException:
                process.kill()
                process.wait()
                raise
    native_s = perf_counter() - started
    if process.returncode:
        diagnostics = (directory / "stderr.txt").read_text(encoding="utf-8", errors="replace")[-500:]
        raise RuntimeError(f"AVL exited with code {process.returncode}. {diagnostics}")
    artifacts = {path.name: path.read_bytes() for path in directory.iterdir()}
    artifacts["commands.txt"] = deck
    required = {"totals.txt", "body.txt", "stability.txt", "strips.txt", "cpoml.dat"}
    missing = required - artifacts.keys()
    if missing:
        raise ValueError(f"AVL omitted required outputs {sorted(missing)}")
    if empty := sorted(name for name in required if not artifacts[name].strip()):
        raise ValueError(f"AVL produced empty required outputs {empty}")
    logs = artifacts["stdout.txt"].decode("ascii", errors="replace")
    banner = re.search(r"^\s*Athena Vortex Lattice[ \t]+Program[ \t]+Version[ \t]+(\d+\.\d+(?:\.\d+)?)[ \t]*$", logs, re.M)
    if not banner:
        raise ValueError("Missing or invalid AVL version banner")
    iterations = re.findall(r"^\s*(\d+)\s+(?:[+-]?\d\.\d+E[+-]\d+\s+){6}[+-]?\d\.\d+E[+-]\d+\s*$", logs, re.M)
    loads = _loads(prepared, artifacts, q, weight, target_cl, fixed_state=fixed_state)
    _budget(cutoff)
    loads["solver"] = dict(loads["solver"], avl_version=banner[1],
                           cdcl_warning_count=logs.count("* CDCL: input CL data out of order"))
    counts = dict(requested_cases=1, scheduled_tasks=1, native_invocations=1, operating_points=1,
                  retries=0, lifting_line_attempts=0, native_s=native_s,
                  trim_iterations=len(iterations) if iterations else None)
    return NativeResult(loads, artifacts, counts)


def _numbers(line, count):
    values = [float(value) for value in line.split("|", 1)[0].split()]
    if len(values) != count or not all(map(isfinite, values)):
        raise ValueError("Unexpected or nonfinite AVL numeric row")
    return values


def _totals(raw):
    if "Standard axis orientation" not in raw:
        raise ValueError("Unexpected AVL total force axes")
    keys = ("Alpha", "Beta", "Mach", "pb/2V", "qc/2V", "rb/2V", "pitch", "roll",
            "CLtot", "CDtot", "CYtot", "CXtot", "CZtot", "Cltot", "Cmtot", "Cntot", "CDvis", "CDind", "CDff",
            "Sref", "Cref", "Bref", "Xref", "Yref", "Zref")
    coefficients = {}
    for key in keys:
        match = re.search(rf"(?<!\S){re.escape(key)}\s*=\s*(\S+)", raw)
        if not match or not isfinite(value := float(match[1])):
            raise ValueError(f"Missing or nonfinite AVL total {key}")
        coefficients[key] = value
    return coefficients


def _total_counts(raw):
    counts = []
    for name in ("Surfaces", "Strips"):
        match = re.search(rf"^\s*# {name}\s*=\s*(\d+)\s*$", raw, re.M)
        if not match:
            raise ValueError(f"Missing or invalid AVL total {name} count")
        counts.append(int(match[1]))
    return tuple(counts)


def _validate_stability(raw, coefficients, counts):
    totals, heading, derivatives = raw.partition("Stability-axis derivatives")
    if not heading or _totals(totals) != coefficients or _total_counts(totals) != counts:
        raise ValueError("AVL stability output is missing or disagrees with total forces")
    keys = [f"{coefficient}{variable}" for coefficient in ("CL", "CY", "CD", "Cl", "Cm", "Cn")
            for variable in ("a", "b", "p", "q", "r", "d01", "d02")]
    keys.extend(("CDffd01", "CDffd02", "ed01", "ed02", "Xnp"))
    values = {}
    for key in keys:
        match = re.search(rf"(?<!\S){key}\s*=\s*(\S+)", derivatives)
        if not match or not isfinite(float(match[1])):
            raise ValueError(f"Missing or nonfinite AVL stability derivative or value {key}")
        values[key] = float(match[1])
    return values


def _native_strips(raw):
    lines = raw.splitlines()
    if lines[:2] != ["STRP", "VERSION 1.0"] or "Standard axis orientation" not in lines[2]:
        raise ValueError("Unexpected AVL machine-readable strip format or axes")
    surfaces = []
    for index, line in enumerate(lines):
        if line != "SURFACE":
            continue
        surface, chordwise, count, first = map(int, _numbers(lines[index + 2], 4))
        if count <= 0 or chordwise <= 0 or surface != len(surfaces) + 1:
            raise ValueError("Invalid surface or strip counts in AVL STRP")
        fields = "j, Xle, Yle, Zle, Chord, Area, c_cl, ai, cl_perp, cl, cd, cdv, cm_c/4, cm_LE, C.P.x/c"
        if lines[index + 7].strip() != fields:
            raise ValueError("Unexpected AVL STRP field order")
        rows = [_numbers(line, 15) for line in lines[index + 8:index + 8 + count]]
        if [row[0] for row in rows] != list(range(first, first + count)):
            raise ValueError("Incomplete or unordered AVL STRP")
        surfaces.append((lines[index + 1].strip(), chordwise, rows))
    if not surfaces or len(surfaces) != int(_numbers(lines[6], 1)[0]):
        raise ValueError("Missing AVL STRP surfaces")
    return surfaces


def _body_strips(raw):
    if "Standard axis orientation" not in raw:
        raise ValueError("Unexpected AVL strip body axes")
    rows = {}
    for line in raw.splitlines():
        if re.match(r"^\s*\d+\s+\S", line):
            row = _numbers(line, 16)
            identifier = int(row[0])
            if identifier in rows or identifier != row[0]:
                raise ValueError("Invalid strip identifier in AVL FSB")
            rows[identifier] = row
    return rows


def _native_boundaries(raw):
    lines = raw.splitlines()
    if lines[:2] != ["CPOML", "VERSION 1.0"]:
        raise ValueError("Unexpected AVL CPOML format")
    surfaces = []
    headers = [index for index, line in enumerate(lines) if line == "SURFACE"]
    for index, end in zip(headers, [*headers[1:], len(lines)]):
        span, chord = map(int, _numbers(lines[index + 3], 2))
        start = index + 8
        if not lines[start - 1].startswith("VERTEX_GRID") or span < 1 or chord < 1:
            raise ValueError("Missing AVL CPOML vertex grid")
        element_header = start + (span + 1) * (chord + 1)
        if element_header >= end or not lines[element_header].startswith("ELEMENT_CP"):
            raise ValueError("Incomplete AVL CPOML vertex grid")
        vertices = []
        for offset, line in enumerate(lines[start:element_header]):
            row = _numbers(line, 6)
            if offset % (chord + 1):
                continue
            if row[::2] != row[1::2]:
                raise ValueError("Trailing surface separation at AVL CPOML leading edge")
            vertices.append(row[::2])
        elements = [line for line in lines[element_header + 1:end] if line.strip()]
        if len(elements) != span * chord:
            raise ValueError("Incomplete AVL CPOML pressure elements")
        for line in elements:
            _numbers(line, 8)
        surfaces.append((lines[index + 1].strip(), chord, np.asarray(vertices)))
    if not surfaces or len(surfaces) != int(_numbers(lines[2], 1)[0]):
        raise ValueError("Missing AVL CPOML surfaces")
    return surfaces


def _moment_evidence(moment_body, rotation, reference_xyz, fixed_state):
    moment_wind = (rotation @ moment_body).tolist()
    if fixed_state is None:
        return dict(moment_body_about_cg_nm=moment_body.tolist(), moment_wind_about_cg_nm=moment_wind)
    return dict(moment_body_about_reference_nm=moment_body.tolist(), moment_wind_about_reference_nm=moment_wind,
                reference_xyz_m=reference_xyz)


def _loads(prepared, artifacts, q, weight, target_cl, *, fixed_state=None):
    def raw(name):
        return artifacts[name].decode("ascii")

    totals = raw("totals.txt")
    coeff = _totals(totals)
    counts = _total_counts(totals)
    _validate_stability(raw("stability.txt"), coeff, counts)
    validity = _validity_gap({"alpha": coeff["Alpha"], "pitch": coeff["pitch"]}, cl=target_cl, cm=0.)
    if validity and fixed_state is None:
        raise ValueError(validity)
    target = dict(Beta=0., Mach=0., **{key: 0. for key in ("pb/2V", "qc/2V", "rb/2V")})
    target.update(dict(CLtot=target_cl, Cmtot=0., roll=0.) if fixed_state is None else fixed_state)
    if any(abs(coeff[key] - value) > .0001 for key, value in target.items()):
        raise ValueError("AVL did not reach the requested attached-flow state")

    geometry = prepared.geometry
    ref = geometry["reference_dimensions"]
    area, span, chord = ref["area_m2"], ref["span_m"], ref["chord_m"]
    reference_xyz = geometry["mass"]["cg_xyz_m"] if fixed_state is None else list(prepared.avl.xyz_ref)
    inputs = (area, chord, span, *reference_xyz)
    native_ref = dict(zip(("Sref", "Cref", "Bref", "Xref", "Yref", "Zref"), inputs, strict=True))
    if any(abs(coeff[key] - value) > 0.00005 * max(1., abs(value)) for key, value in native_ref.items()):
        raise ValueError("AVL reference geometry or CG does not match the requested case")
    angle = radians(coeff["Alpha"])
    ca, sa = cos(angle), sin(angle)
    rotation = np.array(((ca, 0., sa), (0., 1., 0.), (-sa, 0., ca)))
    q_area = q * area
    force_body = q_area * np.array([coeff[key] for key in ("CXtot", "CYtot", "CZtot")])
    force_wind = q_area * np.array([-coeff["CDtot"], coeff["CYtot"], -coeff["CLtot"]])
    moment_body = q_area * np.array([span * coeff["Cltot"], chord * coeff["Cmtot"], span * coeff["Cntot"]])
    rows = []
    body = _body_strips(raw("body.txt"))
    strips = _native_strips(raw("strips.txt"))
    boundaries = _native_boundaries(raw("cpoml.dat"))
    if counts != (len(strips), sum(len(values) for _, _, values in strips)):
        raise ValueError("AVL total surface or strip counts disagree with STRP")
    for (name, chordwise, values), (vertex_surface, vertex_chord, vertices) in zip(strips, boundaries, strict=True):
        if (name, chordwise, len(values) + 1) != (vertex_surface, vertex_chord, len(vertices)):
            raise ValueError("AVL CPOML and STRP surfaces disagree")
        centers = np.asarray([row[1:4] for row in values])
        if not np.allclose(centers, (vertices[:-1] + vertices[1:]) / 2, atol=.00002, rtol=0):
            vertices = vertices[::-1]
            if not np.allclose(centers, (vertices[:-1] + vertices[1:]) / 2, atol=.00002, rtol=0):
                raise ValueError("AVL CPOML boundaries do not match STRP leading edges")
        for index, row in enumerate(values):
            identifier, x, y, z, strip_chord, strip_area = row[:6]
            station = int(identifier)
            if station not in body:
                raise ValueError("Missing AVL FSB strip")
            body_row = body.pop(station)
            start, end = vertices[index:index + 2]
            width = float(np.linalg.norm((end - start)[1:]))
            if width <= 0 or strip_chord <= 0 or strip_area <= 0:
                raise ValueError("Invalid AVL strip geometry")
            if not (np.allclose(body_row[1:6], [x + strip_chord / 4, y, z, strip_chord, strip_area],
                                atol=.00002, rtol=0) and abs(strip_area - width * strip_chord) <= .00002):
                raise ValueError("AVL STRP and FSB strip geometry disagree")
            strip_force = q * strip_area * np.array(body_row[8:11])
            rows.append(dict(strip_id=station, surface=name, leading_edge_xyz_m=[x, y, z],
                             edge_start_xyz_m=start.tolist(), edge_end_xyz_m=end.tolist(),
                             area_m2=strip_area, chord_m=strip_chord, span_width_m=width,
                             cl_local=row[9], cl_normal=row[8], cd_local=row[10],
                             force_body_n=strip_force.tolist(), force_wind_n=(rotation @ strip_force).tolist()))
    if body or [row["strip_id"] for row in rows] != list(range(1, len(rows) + 1)):
        raise ValueError("Unexpected or missing strip IDs")
    summed_body = np.sum([row["force_body_n"] for row in rows], axis=0)
    summed_wind = np.sum([row["force_wind_n"] for row in rows], axis=0)
    tolerance = .00005 * q_area
    errors = dict(body_strip_residual_n=(summed_body - force_body).tolist(),
                  wind_strip_residual_n=(summed_wind - force_wind).tolist(),
                  axes_residual_n=(rotation @ force_body - force_wind).tolist())
    if any(abs(component) > tolerance for residual in errors.values() for component in residual):
        raise ValueError(f"AVL strip and total force closure failed at {tolerance:g} N: {errors}")
    return dict(
        method="direct AVL native cruise trim" if fixed_state is None else "direct AVL native fixed command", support="direct attached-flow model",
        condition=geometry["condition"], solver=prepared.bindings["solver"],
        axes=dict(geometry=["aft", "right", "up"], body=["forward", "right", "down"],
                  wind=["along velocity", "right at zero sideslip", "down normal to velocity"],
                  conventions="Right-handed vectors. Positive lift and drag oppose wind Z and X respectively.",
                  strip_boundaries="AVL CPOML leading-edge vertices", strip_forces="AVL FSB, integrated with STRP area"),
        state=dict(alpha_deg=coeff["Alpha"], pitch_deg=coeff["pitch"], roll_deg=coeff["roll"],
                   cg_xyz_m=geometry["mass"]["cg_xyz_m"], target_cl=target_cl, q_pa=q, weight_n=weight),
        totals=dict(force_body_n=force_body.tolist(), force_wind_n=force_wind.tolist(),
                    **_moment_evidence(moment_body, rotation, reference_xyz, fixed_state),
                    lift_n=-float(force_wind[2]), drag_n=-float(force_wind[0]),
                    trefftz_induced_drag_n=q_area * coeff["CDff"], coefficients=coeff),
        closure=dict(**errors, tolerance_n=tolerance, strip_force_body_n=summed_body.tolist(),
                     strip_force_wind_n=summed_wind.tolist(), weight_residual_n=-float(force_wind[2]) - weight),
        strips=rows,
    )
