"""Audit a pinned M7 public importer and preview without starting solver work."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
from math import isclose, sqrt
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from .deck import _references
from .mass import FILES, _model_grid, _turn, compare_mission, reconstruct_model
from .roster import enumerate_roster

REVISION = "b412ebe318724a8d01f04ca16dceda4444bf2abf"
ROOT = Path(__file__).resolve().parents[2]
M0 = ROOT / "docs/studies/fw-integration/m0"
B06_REV = "0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae"
B19_ARCHIVE = "a78b47fbd62a3b83396267892227eb41eb526409:docs/studies/fw3-issue-28/baseline/b19-frozen.tar.gz"
B19_SHA256 = "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8"
CORE_PHASES = frozenset({"static", "cruise", "launch", "fast", "grid", "roll"})
_B06_ROOT = "designs/fw1-b/flying-wing-1"
_B19_ROOT = "inputs/designs/flying-wing-1"
_SUBJECT = """
import json, sys
def offline(event, args):
    if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "socket.connect"}:
        raise RuntimeError("native calls or network are disabled in the public preview")
sys.addaudithook(offline)
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from planeopt.mvp_evaluate import _read_bound_inputs
from planeopt.fw_successor_routine_plan import plan_routine
design, revision, catalog = Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
bound = _read_bound_inputs(design, revision, None, None, catalog, "auto")
for name, declaration in json.load(sys.stdin).items():
    try:
        plan = plan_routine(bound, revision, declaration=declaration, workers=1, memory_mib=8192,
                            flow5_available=False, vsm_available=True)
        output = dict(mission=plan.mission, roster=plan.roster, preview=plan.preview)
    except ValueError as exc:
        output = {"rejected": str(exc)}
    print(json.dumps([name, output], sort_keys=True, allow_nan=False))
"""


def _git(*args, git_dir=None):
    prefix = ("--git-dir", str(git_dir)) if git_dir is not None else ()
    return subprocess.check_output(("git", *prefix, *args), cwd=ROOT)


@dataclass(frozen=True)
class PublicInput:
    revision: str
    design: str
    catalog_dir: str
    members: dict[str, bytes]

    @property
    def geometry(self):
        return {name: self.members[f"{self.design}/geometry/{self.revision}/{name}"] for name in FILES}

    @property
    def catalog(self):
        return {path.rsplit("/", 1)[-1]: data for path, data in self.members.items()
                if path.startswith(f"{self.catalog_dir}/") and path.endswith(".json")}

    @property
    def workbook(self):
        return self.members[f"{self.design}/workbook.xlsx"]


def public_inputs(revision, git_dir=None):
    if revision == "b06":
        design, catalog = _B06_ROOT, "data/catalog"
        archive = _git(
            "archive", B06_REV, f"{design}/geometry/b06", f"{design}/workbook.xlsx", f"{design}/intent.yaml",
            catalog, git_dir=git_dir,
        )
    elif revision == "b19":
        design, catalog = _B19_ROOT, "inputs/catalog"
        archive = _git("cat-file", "blob", B19_ARCHIVE, git_dir=git_dir)
        if sha256(archive).hexdigest() != B19_SHA256:
            raise ValueError("frozen B19 archive hash differs")
    else:
        raise ValueError("only the registered public B06 and B19 exports may run")
    with tarfile.open(fileobj=BytesIO(archive)) as tar:
        members = {
            member.name: tar.extractfile(member).read()
            for member in tar.getmembers() if member.isfile() and (
                member.name.startswith(f"{design}/geometry/{revision}/")
                or member.name in {f"{design}/workbook.xlsx", f"{design}/intent.yaml"}
                or member.name.startswith(f"{catalog}/") and member.name.endswith(".json")
            )
        }
    return PublicInput(revision, design, catalog, members)


def public_declarations(revision):
    def point(speed, role=None):
        data = dict(speed_m_s=speed, source="M8 public test declaration", rationale="public fixed-speed role")
        return dict(data, id=role) if role else data

    base = dict(schema="fw-routine-declaration-v1", revision=revision, low_speed=point(8), static=True)
    return {
        "original": dict(base, launch=[point(8, "initial"), point(10, "established")]),
        "repeated_speed": dict(base, launch=[point(8, "initial"), point(8, "established")]),
        "missing_speed": dict(base, launch=[point(None, "initial"), point(10, "established")]),
        "no_launch": dict(base, launch=[]),
        "duplicate_role": dict(base, launch=[point(8, "initial"), point(10, "initial")]),
        "contradictory_cruise": dict(base, launch=[], cruise=point(25)),
    }


def _fresh_roster(source, model, declaration, intent):
    protocol = json.loads((M0 / "plan-protocol.json").read_bytes())
    requirements = {
        check: row.get("numbers", {}) for row in intent["requirements"]
        for check in (row["check"] if isinstance(row["check"], list) else [row["check"]])
    }
    band = requirements["pitch_trim_throw"]["pitch_trim_band"]["value"]
    protocol["pitch_settings_deg"] = [-band, 0, band]
    protocol["helix_target"] = requirements["helix_angle"]["wingtip_helix_min"]["value"]
    mission_input = intent["flight_cases"]
    offsets = {name[:-4]: row["temperature"]["value"] + 273.15 for name, row in mission_input.items()
               if name.endswith("_day") and "temperature" in row}
    elevation = mission_input["field_elevation"]["value"]
    pressure = 101325 * (1 - 0.0065 * elevation / 288.15) ** (9.80665 / (287.05287 * 0.0065))
    days = sorted(offsets, key=lambda day: (-offsets[day], day))
    originals = sorted(model.placements, key=lambda case: model.placements[case]["battery"][0])
    grid = _model_grid(model)
    slots = {name: model.placements[name]["battery"] for name in originals} | grid
    contexts = []
    for day in days:
        temperature = offsets[day]
        air = dict(day=day, temperature_k=temperature, pressure_pa=pressure,
                   density_kg_m3=pressure / (287.05287 * temperature),
                   dynamic_viscosity_pa_s=1.458e-6 * temperature**1.5 / (temperature + 110.4))
        for level in ("expected", "low", "high"):
            places = []
            for place, battery in slots.items():
                mass = model.evaluate(place if place in originals else originals[0], level, battery=battery)
                places.append(dict(id=place, battery_x_m=battery[0], battery_xyz_m=battery, **mass))
            contexts.append(dict(id=f"{day}-{level}", atmosphere=air, mass_case=level, placements=places))
    candidate = json.loads(source.geometry["candidate.json"])
    sections = json.loads(source.geometry["sections.json"])
    main = sections[candidate["wing_key"]]
    fin = sections[candidate["tip_fin"]["sections_key"]]
    area, mac, span = _references(main, main + fin[1:], candidate)
    reference = dict(
        area_m2=area, chord_m=mac, span_m=span, coordinates="geometry: x aft, y right, z up",
        moment_reference="actual installed CG in geometry axes",
    )
    controls = {}
    for side in ("left", "right"):
        key = f"elevon_{side}"
        entries = [row for row in model.parts.values() if row.get("control_id") == key]
        if len(entries) != 1 or entries[0].get("positive_direction") != "trailing_edge_down":
            raise ValueError("workbook control sign or inventory disagrees with the light export")
        travel = [entries[0].get(field) for field in ("min_deflection", "max_deflection")]
        limits = [candidate["elevons"][key]["travel_deg"][edge] for edge in ("min", "max")]
        locked = requirements["pitch_trim_throw"]["elevon_throw"]["value"]
        if not _close(travel, limits) or not _close(travel, [-locked, locked]):
            raise ValueError("workbook, geometry and intent control stop bindings disagree")
        controls[side] = travel
    def position(row, prefix):
        return [row[f"{prefix}_{axis}"] for axis in "xyz"]
    motor, prop = model.parts["motor"], model.parts["prop"]
    prop_catalog = model.catalog[prop["catalog_id"]]
    if prop_catalog.get("geometry_mm"):
        raise ValueError("public binding replay expects the declared nominal disc representation")
    diameter = 25.4 * prop_catalog["diameter_in"]
    motor_dimensions = model.catalog[motor["catalog_id"]]["geometry_mm"]["envelope"]
    rotation = position(motor, "rotation")
    vertices = product(*zip(motor_dimensions["min"], motor_dimensions["max"], strict=True))
    motor_x = [motor["station_x"] + _turn(corner, rotation)[0] / 1000 for corner in vertices]
    radial_x = diameter / 2000 * sqrt(max(0, 1 - motor["thrust_axis_x"]**2))
    disc_x = prop["station_x"] - radial_x, prop["station_x"] + radial_x
    def interference(interval):
        low, high = model.root_chord
        return "possible_overlap" if max(low, interval[0]) <= min(high, interval[1]) else "separate_at_root_chord"
    installation = dict(
        motor_catalog_id=motor["catalog_id"], propeller_catalog_id=prop["catalog_id"],
        motor_xyz_m=position(motor, "station"), thrust_point_xyz_m=position(motor, "thrust_point"),
        thrust_axis=position(motor, "thrust_axis"), disc_center_xyz_m=position(prop, "station"),
        disc_diameter_mm=diameter, motor_x_bounds_m=(min(motor_x), max(motor_x)), disc_x_bounds_m=disc_x,
        root_chord_x_bounds_m=model.root_chord, motor_interference=interference((min(motor_x), max(motor_x))),
        disc_interference=interference(disc_x), motor_rotation_xyz_deg=rotation,
        prop_rotation_xyz_deg=None if position(prop, "rotation") == [None] * 3 else position(prop, "rotation"),
    )
    def fixed(role):
        key = f"{role}_speed_ms"
        return dict(speed_m_s=candidate["study"][key], source=f"candidate.json study.{key}")
    clearance = requirements["envelope_fit"]["propeller_disc_clearance_min"]["value"]
    mission = dict(
        schema="fw-mission-v1", revision=source.revision,
        source_hashes=dict(model.bindings, intent=sha256(source.members[f"{source.design}/intent.yaml"]).hexdigest()),
        primary=contexts[0], variations=contexts[1:], grid=list(grid), cruise_placements=originals,
        forward=originals[0], aft=originals[-1], installation=installation,
        signed_control_stops_deg=controls, reference=reference,
        climb_path_limit_deg=mission_input["climb_angle_max"]["value"],
        climb_target_m_s=requirements["hand_launch_screen"]["climb_rate_min"]["value"],
        static=declaration["static"], launch=declaration["launch"], low_speed=declaration["low_speed"],
        cruise=fixed("cruise"), fast=fixed("fast"),
    )
    expected = enumerate_roster(
        mission, protocol, geometry_sha256=sha256(source.geometry["sections.json"]).hexdigest(),
        flow5_supported=source.revision == "b19",
    )
    return mission, tuple(row for row in expected if row.phase in CORE_PHASES), protocol, clearance


def _close(actual, expected, tolerance=1e-8):
    if isinstance(expected, (tuple, list)):
        return isinstance(actual, (list, tuple)) and len(actual) == len(expected) and all(
            _close(left, right, tolerance) for left, right in zip(actual, expected, strict=True)
        )
    if type(expected) in (int, float):
        return type(actual) in (int, float) and isclose(actual, expected, rel_tol=0, abs_tol=tolerance)
    return actual == expected


def audit_binding(expectation, observed, model=None):
    expected_mission, expected_rows, protocol, clearance = expectation
    mission, roster, preview = (observed[key] for key in ("mission", "roster", "preview"))
    expected = {row.case_id: row for row in expected_rows}
    diagnostics = {case["case_id"]: case for case in preview["cases"] if case["category"] not in CORE_PHASES}
    issues = []
    def check(actual, wanted, label, tolerance=1e-8):
        if not _close(actual, wanted, tolerance):
            issues.append(label)
    if model is not None:
        try:
            compare_mission(model, mission)
        except (ValueError, KeyError) as error:
            issues.append(f"mass binding: {error}")
    for key in (
        "revision", "source_hashes", "grid", "forward", "aft", "cruise_placements",
        "signed_control_stops_deg", "static", "launch", "low_speed", "climb_path_limit_deg", "climb_target_m_s",
    ):
        check(mission.get(key), expected_mission[key], f"mission {key}")
    for role in ("cruise", "fast"):
        check({key: mission[role].get(key) for key in expected_mission[role]}, expected_mission[role], f"mission {role}")
    check(preview.get("revision"), expected_mission["revision"], "preview revision")
    check(preview.get("configuration"), "stock-direct-v1", "preview configuration")
    check(preview.get("engine"), "fw-successor-routine-v1", "preview engine")
    identity = {"mission": mission, "preview": {key: value for key, value in preview.items() if key != "plan_fingerprint"}}
    fingerprint = sha256(json.dumps(identity, sort_keys=True, allow_nan=False).encode()).hexdigest()
    check(preview.get("plan_fingerprint"), fingerprint, "preview plan fingerprint")
    for key in ("installation", "reference"):
        check(preview.get(key), mission.get(key), f"preview {key} differs from mission")
    for field, wanted in expected_mission["reference"].items():
        check(mission.get("reference", {}).get(field), wanted, f"independent reference {field}")
    install = mission["installation"]
    motor, disc = install["motor"], install["propeller_disc"]
    wanted = expected_mission["installation"]
    for actual, label in (
        (motor["station_xyz_m"], "motor_xyz_m"), (motor["thrust_point_xyz_m"], "thrust_point_xyz_m"),
        (motor["thrust_axis_xyz"], "thrust_axis"), (disc["station_xyz_m"], "disc_center_xyz_m"),
        (motor["catalog_id"], "motor_catalog_id"), (disc["catalog_id"], "propeller_catalog_id"),
        (disc["diameter_mm"], "disc_diameter_mm"), (motor["envelope_x_bounds_m"], "motor_x_bounds_m"),
        (disc["sweep_x_bounds_m"], "disc_x_bounds_m"),
        (install["interference"]["root_chord_x_bounds_m"], "root_chord_x_bounds_m"),
        (install["interference"]["motor"], "motor_interference"), (install["interference"]["disc"], "disc_interference"),
        (motor["rotation_xyz_deg"], "motor_rotation_xyz_deg"), (disc["rotation_xyz_deg"], "prop_rotation_xyz_deg"),
    ):
        check(actual, wanted[label], f"installation {label}")
    check(disc["axis_xyz"], wanted["thrust_axis"], "installation nominal disc axis")
    check(disc["sweep_endpoints_xyz_m"], None, "installation nominal disc has undeclared sweep endpoints")
    check(disc["geometry_basis"], "nominal zero-thickness disc", "installation nominal disc basis")
    check(motor["part_id"], "motor", "installation workbook motor part")
    check(disc["part_id"], "prop", "installation workbook propeller part")
    check(install["frame"], expected_mission["reference"]["coordinates"], "installation geometry frame")
    check(install["model"], "uncut", "installation cutout assumed in model")
    check(install["cutout"]["state"], "unresolved", "installation final CAD cutout state")
    check(install["W9"], "open", "W9 closed before installed CAD")
    check(install["cutout"]["required_disc_clearance_mm"], clearance, "installation final disc clearance")
    expected_contexts = {row["id"]: row for row in [expected_mission["primary"], *expected_mission["variations"]]}
    actual_contexts = [mission["primary"], *mission["variations"]]
    check([row["id"] for row in actual_contexts], list(expected_contexts), "atmosphere/mass context order or identity")
    expected_places = {
        (row["id"], place["id"]): place
        for row in expected_contexts.values() for place in row["placements"]
    }
    atmosphere_fields = (("day", 0), ("temperature_k", 1e-8), ("pressure_pa", 0.01),
                         ("density_kg_m3", 1e-6), ("dynamic_viscosity_pa_s", 1e-10))
    for row in actual_contexts:
        target = expected_contexts.get(row["id"])
        if target:
            for key, width in atmosphere_fields:
                check(row["atmosphere"].get(key), target["atmosphere"][key], f"{row['id']} {key}", width)
    preview_core = [case for case in preview["cases"] if case["category"] in CORE_PHASES]
    preview_rows = {case["case_id"]: case for case in preview_core}
    roster_rows = {row["id"]: row for row in roster}
    if len(preview_rows) != len(preview_core) or len(roster_rows) != len(roster) or len(diagnostics)+len(preview_core) != len(preview["cases"]):
        issues.append("duplicate roster or preview case")
    check(set(preview_rows), set(expected), "preview case inventory")
    check(set(roster_rows), set(expected), "roster case inventory")
    aliases = {}
    core_gaps = {key: "declared_case_gap" for key, row in expected.items() if row.gap}
    primary = expected_mission["primary"]["id"]
    common_travel = {
        key for key, row in expected.items()
        if (row.phase in {"cruise", "fast", "launch"} and row.mode in {"off", "level"}
            and expected_contexts[row.context_id]["mass_case"] == "expected")
        or (row.phase == "launch" and row.context_id == primary)
    }
    core_native_budget = 0
    for key in expected.keys() & roster_rows.keys() & preview_rows.keys():
        row, case, logical = expected[key], preview_rows[key], roster_rows[key]
        condition = logical["condition"]
        for payload in (logical, case):
            check(payload.get("mode"), row.mode, f"{key} mode")
            check(bool(payload.get("dispatch_gap", payload.get("gap"))), bool(row.gap), f"{key} declared gap")
        for field, value in (
            ("speed_m_s", row.speed_m_s), ("placement", row.placement_id),
            ("role", row.role_id if row.phase in {"launch", "roll"} else row.phase),
        ):
            check(condition.get(field), value, f"{key} {field}")
        if row.phase == "static":
            if not isinstance(condition.get("speed_source"), str) or not condition["speed_source"].strip():
                issues.append(f"{key} static source")
        else:
            check(condition.get("speed_source"), row.speed_source, f"{key} speed source")
        check(logical.get("context"), row.context_id, f"{key} context")
        check(logical.get("phase"), row.phase, f"{key} category")
        check(case.get("category"), row.phase, f"{key} preview category")
        check(case.get("condition"), condition, f"{key} preview condition")
        context = expected_contexts[row.context_id]
        check(condition.get("mass_case"), context["mass_case"], f"{key} condition mass case")
        check(condition.get("day"), context["atmosphere"]["day"], f"{key} condition day")
        check(condition.get("phase"), "launch" if row.phase == "roll" else row.phase, f"{key} condition phase")
        for field, width in atmosphere_fields:
            check(condition.get("atmosphere", {}).get(field), context["atmosphere"][field], f"{key} atmosphere {field}", width)
        for field, wanted in expected_mission["reference"].items():
            check(condition.get("reference", {}).get(field), wanted, f"{key} condition reference {field}")
        check(condition.get("climb_target_m_s"), expected_mission["climb_target_m_s"], f"{key} climb target")
        check(condition.get("climb_path_limit_deg"), expected_mission["climb_path_limit_deg"], f"{key} climb path")
        check(condition.get("power_mode"), expected[row.parent_id].mode if row.parent_id else row.mode, f"{key} power mode")
        reference = expected_places[row.context_id, row.placement_id]
        for field in ("mass_kg", "cg_xyz_m", "inertia_kg_m2", "battery_xyz_m", "battery_x_m"):
            check(condition.get(field), reference[field], f"{key} {field}")
        if row.phase == "roll":
            for actual, wanted, field in (
                (logical.get("parent"), row.parent_id, "parent"), (logical.get("sign"), row.sign, "sign"),
                (condition.get("pitch_offset_deg"), row.pitch_offset_deg, "roll pitch offset"),
                (condition.get("signed_helix_target"), row.helix_target, "helix target"),
            ):
                check(actual, wanted, f"{key} {field}")
            check(condition.get("pitch_setting"), key.rsplit(".", 1)[-1], f"{key} signed pitch setting")
        else:
            check(logical.get("seed"), row.seed_id, f"{key} roster seed")
        dependencies = set()
        parent = row.parent_id or row.seed_id
        comparison_seed = parent if row.mode == "full" else None
        check(case.get("comparison_seed"), comparison_seed, f"{key} comparison seed")
        if parent and not row.gap and parent != comparison_seed:
            dependencies.add(parent)
        if row.phase == "roll" and not row.gap:
            dependencies.update(common_travel)
        alias = case.get("alias_of")
        if alias:
            aliases[key] = alias
            dependencies.add(alias)
            producer = expected.get(alias)
            if row.mode != "off" or row.gap or producer is None or producer.mode != "off" or producer.gap or (
                producer.physical_sha256 != row.physical_sha256 or alias == key
                or alias not in case.get("depends_on", [])
            ):
                issues.append(f"{key} invalid exact-work alias")
        observed_dependencies = case.get("depends_on", [])
        check(set(observed_dependencies), dependencies, f"{key} preview dependency binding")
        check(len(observed_dependencies), len(dependencies), f"{key} preview dependency count")
        check(case.get("reason_code"), core_gaps.get(key), f"{key} preview gap reason code")
        cap = 0 if row.gap or alias or row.phase == "static" else 9 if row.phase == "roll" else 12
        check(case.get("max_native_invocations"), cap, f"{key} native allowance")
        check(case.get("max_native_operating_points"), cap, f"{key} operating point allowance")
        core_native_budget += cap
    check(preview.get("aliases"), aliases, "preview alias ledger")
    if aliases.keys() & aliases.values():
        issues.append("preview alias does not resolve directly to a producer")
    diag_ids = {"low-speed.vsm", "flow5.cruise"} | ({"flow5.climb"} if expected_mission["launch"] else set())
    check(set(diagnostics), diag_ids, "diagnostic case inventory")
    if vsm := diagnostics.get("low-speed.vsm"):
        check(vsm["condition"].get("angles_deg"), protocol["vsm_angles_deg"], "VSM sweep angles")
        for field in ("speed_m_s", "source"):
            check(vsm["condition"].get(field), expected_mission["low_speed"][field], f"VSM {field}")
        check(vsm["limits"].get("refinements"), protocol["limits"]["vsm_refinements"], "VSM refinement allowance")
        check(vsm.get("max_native_invocations"), 104, "VSM native allowance")
        check(vsm.get("max_native_operating_points"), 13, "VSM operating point allowance")
    for phase, condition_phase, mode in (("cruise", "cruise", "level"), ("climb", "launch", "steady")):
        case = diagnostics.get(f"flow5.{phase}")
        if case:
            dependencies = {key for key, row in expected.items() if row.context_id == expected_mission["primary"]["id"]
                            and row.phase == condition_phase and row.mode == mode}
            observed = case.get("depends_on", [])
            check(set(observed), dependencies, f"flow5 {phase} prerequisites")
            check(len(observed), len(dependencies), f"flow5 {phase} prerequisite count")
            check(case.get("reason_code"), "flow5_worker_unavailable" if mission["revision"] == "b19"
                  else "flow5_geometry_unqualified", f"flow5 {phase} declared gap")
            check(case.get("max_native_invocations"), 0, f"flow5 {phase} gap dispatch allowance")
            check(case.get("max_native_operating_points"), 0, f"flow5 {phase} gap point allowance")
            core_gaps[f"flow5.{phase}"] = "flow5_worker_unavailable" if mission["revision"] == "b19" else "flow5_geometry_unqualified"
    observed_gaps = [row for row in preview.get("gaps", []) if "case_id" in row]
    check({row["case_id"]: row["reason_code"] for row in observed_gaps}, core_gaps, "preview case gap ledger")
    check(len(observed_gaps), len(core_gaps), "preview case gap ledger count")
    bounds = dict(logical_cases=len(expected)+len(diag_ids), native_processes_started=core_native_budget,
                  max_native_operating_points=core_native_budget+13, vsm_native_invocations=104,
                  vsm_method_retries=13, native_retries_started=0, flow5_selections=0,
                  task_dispatches=len(expected)+len(diag_ids)-len(core_gaps)-len(aliases))
    for field, wanted in bounds.items():
        check(preview.get("work_bounds", {}).get(field), wanted, f"preview work bound {field}")
    for field, wanted in (("logical_cases", len(expected)), ("diagnostics", len(diag_ids)), ("estimate_only", 0),
                          ("declared_gaps", len(core_gaps)), ("aliases", len(aliases))):
        check(preview.get("counts", {}).get(field), wanted, f"preview case count {field}")
    return dict(
        expected_by_phase=dict(Counter(row.phase for row in expected_rows)),
        core_cases=len(preview_core), grid_stations=len(expected_mission["grid"]), aliases=aliases,
        declared_core_gaps=sum(bool(row.gap) for row in expected_rows), diagnostics=sorted(diagnostics),
        interference=install["interference"], findings=sorted(set(issues)),
    )


def _historical_grid(current):
    archive = json.loads((M0 / "plan-b19.json").read_bytes())
    historical = {
        (row["atmosphere"]["temperature_k"], row["mass_case"]): row
        for row in [archive["primary"], *archive["variations"]]
    }
    result = {}
    for context in [current["primary"], *current["variations"]]:
        previous = historical[context["atmosphere"]["temperature_k"], context["mass_case"]]
        old = {row["id"]: row["battery_x_m"] for row in previous["placements"]}
        differences = [
            abs(row["battery_x_m"] - old[row["id"]])
            for row in context["placements"] if row["id"] in current["grid"]
        ]
        result[context["id"]] = dict(
            changed_grid_stations=sum(difference > 1e-8 for difference in differences),
            maximum_battery_shift_mm=round(1000 * max(differences), 6),
        )
    return result


def run_public_replay(*, git_dir=None, python=sys.executable, temporary_parent=None):
    import os
    import yaml

    env = os.environ | {key: "1" for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")}
    results = {}
    with TemporaryDirectory(prefix="fw-m8-public-binding-", dir=temporary_parent) as location:
        root = Path(location)
        pinned = root / "pinned"
        pinned.mkdir()
        archived = _git("archive", REVISION, "src", git_dir=git_dir)
        with tarfile.open(fileobj=BytesIO(archived)) as code:
            code.extractall(pinned, filter="data")
        for revision in ("b06", "b19"):
            source = public_inputs(revision, git_dir)
            fixture = root / revision
            for name, data in source.members.items():
                path = fixture / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            declarations = public_declarations(revision)
            reply = subprocess.run(
                [python, "-I", "-B", "-c", _SUBJECT, str(pinned / "src"), str(fixture / source.design),
                 revision, str(fixture / source.catalog_dir)],
                input=json.dumps(declarations), env=env, text=True, capture_output=True, timeout=45, check=False,
            )
            if reply.returncode:
                raise RuntimeError(f"pinned public preview failed for {revision}: {reply.stderr}")
            observed = dict(json.loads(line) for line in reply.stdout.splitlines())
            model = reconstruct_model(source.geometry, source.workbook, source.catalog)
            intent = yaml.safe_load(source.members[f"{source.design}/intent.yaml"])
            rows = {}
            for name, declaration in declarations.items():
                response = observed[name]
                if name in {"duplicate_role", "contradictory_cruise"}:
                    reason = "Duplicate routine launch" if name == "duplicate_role" else "conflicts with the bound export"
                    rows[name] = dict(rejected=response.get("rejected"), findings=[] if reason in response.get("rejected", "")
                                      else ["invalid declaration was not rejected for the declared reason"])
                elif "rejected" in response:
                    rows[name] = dict(findings=[f"valid declaration was rejected: {response['rejected']}"])
                else:
                    expected = _fresh_roster(source, model, declaration, intent)
                    rows[name] = audit_binding(expected, response, model)
                    if revision == "b19" and name == "original":
                        rows[name]["historical_m0_grid"] = _historical_grid(expected[0])
            results[revision] = rows
    return dict(subject_commit=REVISION, solver_dispatches=0, results=results)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git-dir", type=Path)
    parser.add_argument("--temporary-parent", type=Path)
    args = parser.parse_args()
    report = run_public_replay(git_dir=args.git_dir, temporary_parent=args.temporary_parent)
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    raise SystemExit(any(row["findings"] for case in report["results"].values() for row in case.values()))
