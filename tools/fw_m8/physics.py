"""Solver-free M8 checks of public native evidence and physical identities."""

import argparse
from contextlib import ExitStack
import gzip
from hashlib import sha256
from itertools import permutations
import json
from math import cos, fsum, hypot, isclose, isfinite, radians, sin
from pathlib import Path
import re
import tarfile
from zipfile import ZipFile

from tools.fw_m3_balance_audit import (
    Checks, add, assignments, body, cross, delta, native_balance, strip_header, table,
)


STUDIES = Path(__file__).resolve().parents[2] / "docs/studies/fw-integration"
M3 = STUDIES / "m3/expanded/requests/expanded-cold"
M4 = STUDIES / "m4/cfd/avl-bare4.tar.gz"
MISSION = STUDIES / "m0/plan-b19.json"
MISSION_SHA256 = "6b30eb251df49c324a8d347178616dcf743378c135107160d801a93b55e68eea"
M3_SHA256 = "ccd86166cf73b3f2db4f7e6ad73121416a4df3f15e831eb22c29165d8d8310a7"
M4_SHA256 = "c225d20dfc9666de42aa639d5b0294cd74d363d18236482410e589da896d7b14"
RAW = ("airplane.avl", "body.txt", "strips.txt", "cpoml.dat", "totals.txt",
       "stability.txt", "commands.txt")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def close(actual, expected, label, limit=1e-8):
    require(isclose(actual, expected, abs_tol=limit, rel_tol=0), f"{label}: {actual} != {expected}")


def vector(actual, expected, label, limit=1e-8):
    for axis, (value, target) in enumerate(zip(actual, expected, strict=True)):
        close(value, target, f"{label}[{axis}]", limit)


def digest(data, expected, name):
    require(sha256(data).hexdigest() == expected, f"SHA-256 mismatch for {name}")
    return data


def read_public_mission():
    return json.loads(digest(MISSION.read_bytes().replace(b"\r\n", b"\n"), MISSION_SHA256, MISSION.name))


def _surface_tables(data):
    """Read STRP surfaces in native order and validate their own ID inventories."""
    text = data.decode("ascii")
    require(text.startswith("STRP\nVERSION 1.0"), "unsupported native STRP format")
    blocks = text.split("\nSURFACE\n")[1:]
    count = int(strip_header(data, "| surfaces")[0])
    require(len(blocks) == count > 0, "native STRP surface count")
    for block in blocks:
        name, header, *_ = block.splitlines()
        _, chordwise, count, first = map(int, header.split("|")[0].split())
        raw = block.encode("ascii")
        require(b"j, Xle, Yle, Zle, Chord, Area, c_cl, ai, cl_perp, cl, cd, cdv," in raw,
                f"{name.strip()}: unsupported STRP columns")
        rows = table(raw, 15)
        require(chordwise > 0 and count > 0 and list(rows) == list(range(first, first + count)),
                f"{name.strip()}: missing or disordered native STRP rows")
        yield name.strip(), chordwise, rows


def _leading_edges(data):
    """Read undeformed leading-edge widths from each native CPOML surface grid."""
    text = data.decode("ascii")
    require(text.startswith("CPOML\nVERSION 1.0"), "unsupported native CPOML format")
    blocks = text.split("\nSURFACE\n")[1:]
    require(len(blocks) == int(strip_header(data, "| surfaces")[0]) > 0,
            "native CPOML surface count")
    for block in blocks:
        lines = block.splitlines()
        name = lines[0].strip()
        span, chord = (int(x) for x in lines[2].split("|")[0].split())
        grid = next(i for i, line in enumerate(lines) if line.startswith("VERTEX_GRID"))
        panels = next(i for i, line in enumerate(lines) if line.startswith("ELEMENT_CP"))
        points = lines[grid + 1:panels]
        require(span > 0 and chord > 0 and len(points) == (span + 1) * (chord + 1),
                f"{name}: malformed vertex grid")
        require(sum(bool(line.strip()) for line in lines[panels + 1:]) == span * chord,
                f"{name}: incomplete pressure elements")
        edges = []
        for line in points[::chord + 1]:
            xl, xu, yl, yu, zl, zu = map(float, line.split())
            vector((xl, yl, zl), (xu, yu, zu), f"{name} leading edge upper/lower")
            edges.append((xl, yl, zl))
        yield name, chord, edges


def midpoint(a, b):
    return tuple((x + y) / 2 for x, y in zip(a, b, strict=True))


def _wind(vector_body, alpha):
    x, y, z = vector_body
    c, s = cos(alpha), sin(alpha)
    return (c * x + s * z, y, c * z - s * x)


def moment_at(moment_nm, force_n, origin_geometry_m, target_geometry_m):
    """Re-reference a right-handed body-axis moment, from aft/right/up positions."""
    return add(moment_nm, cross(body(delta(origin_geometry_m, target_geometry_m)), force_n))


def check_native_capture(artifacts, loads, expected_dimensions, expected_reference, *, density, speed):
    """Join STRP, FSB and CPOML by surface and strip, then compare saved series."""
    require(isfinite(density) and density > 0 and isfinite(speed) and speed > 0, "invalid airflow")
    q = density * speed**2 / 2
    close(loads["state"]["q_pa"], q, "dynamic pressure")
    dimensions = strip_header(artifacts["strips.txt"], "| Sref, Cref, Bref")
    area, chord, span = dimensions
    require(min(dimensions) > 0, "nonpositive native reference dimensions")
    vector(dimensions, expected_dimensions, "independent reference dimensions")
    ref = strip_header(artifacts["strips.txt"], "| Xref, Yref, Zref")
    vector(ref, expected_reference, "independent reference point")
    totals_text = artifacts["totals.txt"]
    require(all(b"X fwd, Z down" in artifacts[name] for name in ("totals.txt", "body.txt", "strips.txt")),
            "unexpected solver axis convention")
    raw = assignments(totals_text)
    close(raw["Beta"], 0, "unsupported sideslip", 1e-5)
    alpha = radians(raw["Alpha"])
    scale = q * area
    native_force = tuple(scale * raw[k] for k in ("CXtot", "CYtot", "CZtot"))
    native_wind = (-scale * raw["CDtot"], native_force[1], -scale * raw["CLtot"])
    native_moment = tuple(scale * length * raw[k] for length, k in
                          zip((span, chord, span), ("Cltot", "Cmtot", "Cntot"), strict=True))
    for name, expected in (("force_body_n", native_force), ("force_wind_n", native_wind)):
        vector(loads["totals"][name], expected, f"saved totals {name}")
    totals = loads["totals"]
    vector(totals["moment_body_about_reference_nm"], native_moment, "saved moment about reference")
    vector(totals["reference_xyz_m"], ref, "saved moment reference")
    close(totals["lift_n"], -native_wind[2], "saved lift")
    close(totals["drag_n"], -native_wind[0], "saved drag")
    vector(_wind(native_force, alpha), native_wind, "body/wind closure", 5e-5 * scale)

    fsb = table(artifacts["body.txt"], 16)
    saved = {strip["strip_id"]: strip for strip in loads["strips"]}
    require(len(saved) == len(loads["strips"]), "duplicate published strip ID")
    forces, moments, visited = [], [], set()
    strp = list(_surface_tables(artifacts["strips.txt"]))
    cpoml = list(_leading_edges(artifacts["cpoml.dat"]))
    for (surface, panels, strips), (grid_surface, grid_panels, edges) in zip(strp, cpoml, strict=True):
        require((surface, panels, len(strips) + 1) == (grid_surface, grid_panels, len(edges)),
                f"{surface}: CPOML/STRP geometry mismatch")
        first = next(iter(strips.values()))

        if not all(isclose(a, b, abs_tol=2e-5, rel_tol=0)
                   for a, b in zip(first[:3], midpoint(*edges[:2]), strict=True)):
            edges.reverse()
        for (index, row), start, end in zip(strips.items(), edges[:-1], edges[1:], strict=True):
            require(index not in visited and index in saved and index in fsb, f"missing or duplicated strip {index}")
            visited.add(index)
            label = f"{surface} strip {index}"
            width = hypot(*(b - a for a, b in zip(start[1:], end[1:], strict=True)))
            width_area = width * row[3]
            require(min(width, row[3], row[4]) > 0, f"{label}: nonpositive dimensions")
            vector(row[:3], midpoint(start, end), f"{label} CPOML centre", 2e-5)
            close(width_area, row[4], f"{label} area from width", 2e-5)
            fsb_row = fsb[index]
            vector(fsb_row[:5], (row[0] + row[3] / 4, *row[1:5]), f"{label} FSB geometry", 2e-5)
            captured = saved[index]
            require(captured["surface"] == surface, f"{label} saved surface")
            for name, value in (("leading_edge_xyz_m", row[:3]), ("edge_start_xyz_m", start),
                                ("edge_end_xyz_m", end)):
                vector(captured[name], value, f"{label} saved {name}")
            for name, value in (("area_m2", row[4]), ("chord_m", row[3]), ("span_width_m", width),
                                ("cl_normal", row[7]), ("cl_local", row[8]), ("cd_local", row[9])):
                close(captured[name], value, f"{label} saved {name}")
            force = tuple(q * row[4] * coeff for coeff in fsb_row[7:10])
            vector(captured["force_body_n"], force, f"{label} saved body force")
            vector(captured["force_wind_n"], _wind(force, alpha), f"{label} saved wind force")
            strip_moment = tuple(q * row[4] * row[3] * coeff for coeff in fsb_row[10:13])
            forces.append(force)
            moments.append(moment_at(strip_moment, force, fsb_row[:3], ref))
    printed_counts = re.search(rb"# Surfaces\s*=\s*(\d+)\s+# Strips\s*=\s*(\d+)", totals_text)
    require(printed_counts is not None and tuple(map(int, printed_counts.groups())) == (len(strp), len(visited)),
            "native total surface or strip count")
    require(visited == set(saved) == set(fsb) == set(range(1, len(visited) + 1)),
            "inconsistent native and saved strip inventory")
    force = tuple(map(fsum, zip(*forces, strict=True)))
    moment = tuple(map(fsum, zip(*moments, strict=True)))
    vector(force, native_force, "independent strip force closure", 5e-5 * scale)
    vector(moment, native_moment, "independent strip moment closure", 1e-4)
    return {"strip_count": len(visited), "force_body_n": force, "moment_about_reference_nm": moment,
            "lift_n": -_wind(force, alpha)[2]}


def check_bare_deck(deck, geometry):
    """Compare the public processed section overlay to B19's explicit AVL deck."""
    lines = [line.split("!", 1)[0].split("#", 1)[0].strip() for line in deck.decode("ascii").splitlines()]
    tokens = [line for line in lines if line]
    ref = geometry["reference_dimensions"]
    vector(tuple(map(float, tokens[3].split())), (ref["area_m2"], ref["chord_m"], ref["span_m"]),
           "deck reference dimensions")
    positions = [i for i, token in enumerate(tokens) if token == "SURFACE"]
    # B19 controls.json stores CAD hinge endpoints as (left, up, forward) mm.
    # The right-side outboard vector maps to aft/right/up by (-z,-x,y).
    hinge_delta = (52.06346596094806, 213.71, 8.203722093254574)
    right_axis = tuple(component / hypot(*hinge_delta) for component in hinge_delta)
    for start, end, surface in zip(positions, [*positions[1:], len(tokens)], geometry["surfaces"], strict=True):
        name = surface["name"]
        require(tokens[start + 1] == name, f"{name}: deck surface missing")
        expected_axis = right_axis if name == "wing right" else (-right_axis[0], right_axis[1], -right_axis[2])
        sections = [i for i in range(start, end) if tokens[i] == "SECTION"]
        hinge_stations = []
        for i, j, section in zip(sections, [*sections[1:], end], surface["sections"], strict=True):
            actual = [float(x) for x in tokens[i + 1].split()[:5]]
            vector(actual, (*section["leading_edge_xyz_m"], section["chord_m"], section["twist_deg"]),
                   f"{name} deck section {i}", 5e-8)
            control_rows = [tokens[pos + 1].split() for pos in range(i, j) if tokens[pos] == "CONTROL"]
            if not control_rows:
                continue
            require([row[0] for row in control_rows] == ["pitch", "roll"], f"{name} deck control inventory")
            pitch, roll = (tuple(map(float, row[1:])) for row in control_rows)
            close(pitch[0], 1, f"{name} pitch gain")
            close(roll[0], 1 if name == "wing right" else -1, f"{name} signed roll gain")
            require(abs(pitch[1] - .64) < .001 and pitch[1:] == roll[1:], f"{name} pitch/roll hinge mapping")
            vector(pitch[2:5], expected_axis, f"{name} signed hinge axis")
            hinge_stations.append(abs(actual[1]))
        # The signed lateral endpoints are 239.46 and 453.17 mm in B19 controls.json.
        require(hinge_stations, f"{name} missing deck controls")
        vector((min(hinge_stations), max(hinge_stations)), (.23946, .45317),
               f"{name} export hinge extent")


def check_installed_context(mode, state):
    """Validate the installed context after separating aerodynamic input metadata."""
    require(mode in ("off", "level", "full", "steady", "static"), f"unknown power mode {mode}")
    require(state["mode"] == mode, "installed mode does not match the declared case")
    # Current legacy records exposed the aerodynamic context in this position.
    # Keep surfacing a contradiction until the installed context is explicit.
    context = state.get("installed_condition", state.get("condition"))
    require(isinstance(context, dict), "installed propulsion context is missing")
    require(context["power_mode"] == mode, f"installed propulsion context says {context['power_mode']} for {mode}")
    thrust = state["thrust_n"]
    require(isfinite(thrust) and thrust >= 0, "invalid installed thrust")
    close(context["thrust_n"], thrust, "installed propulsion context thrust")
    power = state.get("power")
    if mode == "off":
        close(thrust, 0, "power-off thrust")
        require(power is None, "power-off state publishes an operating point")
    elif state["status"] == "supported":
        require(power is not None and not power["violations"], "supported propulsion has no valid operating point")
        close(power["thrust_n"], thrust, "requested/delivered thrust", .015)
        channels = power["motor_thrusts_n"]
        require(len(channels) == 1 and all(isfinite(value) and value >= 0 for value in channels),
                "invalid delivered channel thrust for one centreline pusher")
        close(fsum(channels), power["thrust_n"], "delivered channel thrust")


def recompute_mass(components):
    """Sum component centroids and rotate no axes. Tensor stays missing without local tensors."""
    rows = list(components)
    require(rows and len({row["component_id"] for row in rows}) == len(rows), "missing/duplicate mass component")
    for row in rows:
        require(isfinite(row["mass_kg"]) and row["mass_kg"] >= 0, "invalid component mass")
        require(len(row["mass_centre_xyz_m"]) == 3 and all(map(isfinite, row["mass_centre_xyz_m"])),
                "invalid component mass centre")
    mass = fsum(row["mass_kg"] for row in rows)
    require(mass > 0, "zero total component mass")
    cg = tuple(fsum(row["mass_kg"] * row["mass_centre_xyz_m"][i] for row in rows) / mass for i in range(3))
    if any(row.get("central_inertia_kg_m2") is None for row in rows):
        return mass, cg, None
    tensor = [[0.0] * 3 for _ in range(3)]
    for row in rows:
        offset = delta(row["mass_centre_xyz_m"], cg)
        central = row["central_inertia_kg_m2"]
        require(len(central) == 3 and all(len(axis) == 3 and all(map(isfinite, axis)) for axis in central),
                "invalid component central inertia")
        for i in range(3):
            require(central[i][i] >= 0, "negative component principal-axis inertia")
            for j in range(i):
                require(central[i][j]**2 <= central[i][i]*central[j][j] + 1e-12,
                        "indefinite component inertia")
        xx, yy, zz = (central[i][i] for i in range(3))
        xy, xz, yz = central[0][1], central[0][2], central[1][2]
        determinant = xx*yy*zz + 2*xy*xz*yz - xx*yz**2 - yy*xz**2 - zz*xy**2
        require(determinant >= -1e-15, "indefinite component inertia")
        for i in range(3):
            for j in range(3):
                close(central[i][j], central[j][i], "asymmetric component inertia")
                tensor[i][j] += central[i][j] + row["mass_kg"] * (
                    (fsum(x*x for x in offset) if i == j else 0) - offset[i] * offset[j])
    return mass, cg, tensor


def bare_capture(path=M4):
    digest(path.read_bytes(), M4_SHA256, path.name)
    with tarfile.open(path) as archive:
        data = {name: archive.extractfile(f"./{name}").read() for name in (*RAW, "record.json")}
    return data, json.loads(data.pop("record.json"))


def audit_bare(path=M4):
    artifacts, record = bare_capture(path)
    geometry = record["geometry"]
    check_bare_deck(artifacts["airplane.avl"], geometry)
    ref, condition = geometry["reference_dimensions"], geometry["condition"]
    capture = check_native_capture(artifacts, record["loads"], (ref["area_m2"], ref["chord_m"], ref["span_m"]),
                                   (0, 0, 0), density=condition["density_kg_m3"], speed=condition["speed_ms"])
    mass, cg, tensor = recompute_mass(geometry["mass"]["components"])
    close(mass, geometry["mass"]["mass_kg"], "component total mass")
    vector(cg, geometry["mass"]["cg_xyz_m"], "component total CG")
    return capture | {"mass_kg": mass, "cg_xyz_m": cg, "component_inertia_available": tensor is not None}


def check_cruise_stability(native, row, quantities, *, dynamics=False):
    # Skip prose ratios such as "Clb Cnr / Clr Cnb = ...", which reuse a key.
    derivative_lines = [line for line in native.splitlines() if b"|" in line]
    derivatives = assignments(b"\n".join(derivative_lines))
    w6 = row["checks"]["W6"]
    settings = quantities["lateral_directional"]
    cn, cl = derivatives["Cnb"], derivatives["Clb"]
    cn_margin = cn - settings["cn_beta_min"]
    close(cn, w6["evidence"]["Cn_beta_per_rad"], "W6 yaw derivative")
    close(cl, w6["evidence"]["Cl_beta_per_rad"], "W6 roll derivative")
    nominal = cn_margin >= 0 and cl < 0
    fraction = settings["avl_band"]
    uncertain = cn - abs(cn)*fraction < settings["cn_beta_min"] or cl + abs(cl)*fraction >= 0
    assessment = ("marginal" if uncertain else "pass") if nominal else "fail"
    require(w6["assessment"] == assessment, "W6 classification disagrees with native derivatives")
    result = {"W6": assessment, "yaw_margin_per_rad": cn_margin, "cn_beta_per_rad": cn}
    if not dynamics:
        return result

    from tools.fw_m4_cfd_dynamics import linearize, modes

    w12 = row["checks"]["W12"]
    evidence = w12["evidence"]
    require(evidence.get("inertia_kg_m2") is not None, "W12 missing physical inertia input")
    lateral = {name: derivatives[name] for name in evidence["derivatives"]}
    for key, value in lateral.items():
        close(value, evidence["derivatives"][key], f"W12 raw derivative {key}")
    root_data = modes(linearize(evidence | {"derivatives": lateral}))
    expected = evidence["expected"]
    native_roots = [complex(*root) for root in root_data["roots"]]
    saved_roots = [complex(root["real"], root["imag"]) for root in expected["roots_per_s"]]
    least_error = min(max(abs(a - b) for a, b in zip(trial, saved_roots, strict=True))
                      for trial in permutations(native_roots))
    close(least_error, 0, "W12 root parity", 1e-5)
    close(root_data["damping"], expected["dutch_roll_damping_ratio"], "W12 damping parity", 1e-5)
    settings = quantities["lateral_modes"]
    double_time = root_data["spiral_double_s"]
    nominal = (root_data["damping"] >= settings["dutch_roll_damping_min"]
               and root_data["roll_tau_s"] > 0
               and (double_time is None or double_time >= settings["spiral_time_to_double_min"]))
    require(expected["status"] == ("pass" if nominal else "fail"), "W12 nominal classification mismatch")
    if not nominal:
        require(w12["assessment"] == "fail", "W12 failed nominal state classified as supported")
    return result | {"W12_nominal": expected["status"], "root_error_per_s": least_error,
                     "damping": root_data["damping"]}


def audit_public_cruise(directory=M3, *, dynamics=False):
    receipt = json.loads(gzip.decompress(digest((directory / "result.json.gz").read_bytes(), M3_SHA256, "M3 result")))
    mission = receipt["mission_result"]
    declaration = read_public_mission()
    installation = declaration["installation"]
    require(receipt["mission"]["installation"] == installation, "M3/M0 installation mismatch")
    declarations = {row["id"]: row for row in (declaration["primary"], *declaration["variations"])}
    _, bare = bare_capture()
    ref = bare["geometry"]["reference_dimensions"]
    checked, failures = {}, {}
    with ExitStack() as stack:
        archives = {}

        def blob(key):
            name = receipt["blob_index"][key]
            require(re.fullmatch(r"evidence-\d{3}\.zip", name) is not None, "invalid archive part path")
            if name not in archives:
                archives[name] = stack.enter_context(ZipFile(directory / name))
            return digest(gzip.decompress(archives[name].read(key)), key, "M3 native blob")

        for case_id, row in mission["records"].items():
            if row["phase"] != "cruise":
                continue
            state, condition = row["state"], row["condition"]
            evidence = receipt["evidence"][case_id]["attempts"][str(state["state_id"])]
            attempt = json.loads(blob(evidence["state"]))
            native = {name: blob(evidence["native"][name]) for name in RAW}
            context = declarations[row["context"]]
            placement, = [item for item in context["placements"] if item["id"] == condition["placement"]]
            expected_speed = declaration["cruise"]["speed_m_s"]
            expected_density = context["atmosphere"]["density_kg_m3"]
            require(condition["atmosphere"] == context["atmosphere"], f"{case_id} declared atmosphere")
            close(condition["mass_kg"], placement["mass_kg"], f"{case_id} declared mass")
            close(condition["speed_m_s"], expected_speed, f"{case_id} declared speed")
            vector(condition["cg_xyz_m"], placement["cg_xyz_m"], f"{case_id} declared CG")
            require(state["avl"]["reference"]["dimensions"] == ref, f"{case_id} published reference dimensions")
            require(state["loads"]["totals"] == attempt["loads"]["totals"], f"{case_id} published totals")
            summary = check_native_capture(native, attempt["loads"],
                                           (ref["area_m2"], ref["chord_m"], ref["span_m"]), placement["cg_xyz_m"],
                                           density=expected_density, speed=expected_speed)
            checks = Checks()
            balance = native_balance(checks, attempt, condition, installation, native)
            require(not checks.issues, f"{case_id}: {checks.issues}")
            for name, key, bound in (("normal_residual_n", "normal_n", .003), ("pitch_residual_nm", "pitch_nm", .0003)):
                close(state[name], balance[key], f"{case_id} published {name}")
                close(balance[key], 0, f"{case_id} equilibrium {name}", bound)
            if row["mode"] == "level":
                close(state["axial_excess_n"], balance["axial_n"], f"{case_id} published axial force")
                close(balance["axial_n"], 0, f"{case_id} axial equilibrium", .01)
            try:
                check_installed_context(row["mode"], state)
            except (KeyError, TypeError, ValueError) as error:
                failures[case_id] = str(error)
            stability = check_cruise_stability(native["stability.txt"], row,
                                               mission["identity_data"]["quantities"], dynamics=dynamics)
            checked[case_id] = summary | balance | stability
    return {"cruise": checked, "installed_context_failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bare-only", action="store_true")
    parser.add_argument("--dynamics", action="store_true", help="also reconstruct W12 nominal modes using NumPy")
    opts = parser.parse_args()
    result = {"bare": audit_bare()}
    if not opts.bare_only:
        result |= audit_public_cruise(dynamics=opts.dynamics)
    print(json.dumps(result, indent=2, allow_nan=False))
    return int(bool(result.get("installed_context_failures")))


if __name__ == "__main__":
    raise SystemExit(main())
