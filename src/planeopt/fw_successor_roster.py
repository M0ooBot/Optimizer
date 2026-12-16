"""Pure mission roster construction for dispatch and saved-result readers."""

from math import isfinite


STATIC_POINT = {"speed_m_s": 0, "source": "static test"}


def _finite(value, *, positive=False):
    return type(value) in (int, float) and isfinite(value) and (not positive or value > 0)


def _named(rows, label):
    names = [row.get("id") for row in rows]
    if any(not isinstance(name, str) or not name.strip() or "." in name for name in names):
        raise ValueError(f"Invalid mission {label} ID")
    if len(set(names)) != len(names):
        raise ValueError(f"Duplicate mission {label} ID")
    return dict(zip(names, rows, strict=True))


def validate_mission(mission, *, max_grid_stations=None):
    """Reject contradictory mission identities before deriving cases or looking up placements."""
    primary = mission["primary"]
    contexts = [primary, *mission.get("variations", ())]
    _named(contexts, "context")
    days = {}
    seen = set()
    placements = _named(primary["placements"], "placement")
    for context in contexts:
        atmosphere = context["atmosphere"]
        day, level = atmosphere["day"], context["mass_case"]
        if not isinstance(day, str) or not day.strip() or level not in ("low", "expected", "high"):
            raise ValueError("Invalid mission atmosphere or mass case ID")
        if (day, level) in seen:
            raise ValueError("Duplicate mission atmosphere and mass context")
        seen.add((day, level))
        if days.setdefault(day, atmosphere) != atmosphere:
            raise ValueError("Contradictory atmosphere declarations for the same day")
        if any(not _finite(atmosphere.get(key), positive=True) for key in
               ("density_kg_m3", "temperature_k", "pressure_pa", "dynamic_viscosity_pa_s")):
            raise ValueError("Invalid mission atmosphere values")
        if _named(context["placements"], "placement").keys() != placements.keys():
            raise ValueError("Mass and atmosphere contexts must account for every placement")
    if primary["mass_case"] != "expected" or any(
        context["atmosphere"]["temperature_k"] > primary["atmosphere"]["temperature_k"]
        for context in contexts
    ):
        raise ValueError("Primary mission context must be expected mass on the warmest day")

    grid = mission.get("grid", ())
    cruise = mission["cruise_placements"]
    if ((not grid and not mission.get("grid_gap")) or len(grid) != len(set(grid))
            or (max_grid_stations is not None and len(grid) > max_grid_stations)):
        raise ValueError("CG grid must be nonempty, unique and within the station limit or have a declared gap")
    if not cruise or len(set(cruise)) != len(cruise):
        raise ValueError("Cruise placements must be nonempty and unique")
    if set([*grid, *cruise, mission["forward"], mission["aft"]]) - placements.keys():
        raise ValueError("Unknown placement in mission roster")
    battery_stations = [placements[key]["battery_x_m"] for key in grid]
    if not all(map(_finite, battery_stations)) or sorted(set(battery_stations)) != battery_stations:
        raise ValueError("Grid battery stations must be finite and increasing")
    launch = mission["launch"]
    if type(mission["static"]) is not bool or not isinstance(launch, list):
        raise ValueError("Declare static applicability and supply an airborne launch list")
    _named(launch, "launch condition")
    climb_path = mission.get("climb_path_limit_deg")
    if launch and climb_path is not None and (not _finite(climb_path, positive=True) or climb_path >= 90):
        raise ValueError("Invalid climb path limit: expected an angle strictly between 0 and 90 degrees")
    target = mission.get("climb_target_m_s")
    if launch and target is not None and not _finite(target, positive=True):
        raise ValueError("Invalid climb target: expected a finite positive speed")


def ready_off_signature(row):
    """Physical inputs for reusing power-off direct work inside a bound routine."""
    condition = row["condition"]
    atmosphere = condition["atmosphere"]
    cg = condition["cg_xyz_m"]
    return (
        *(atmosphere[key] for key in ("pressure_pa", "temperature_k", "density_kg_m3")),
        condition["mass_kg"], condition["mass_case"], condition["speed_m_s"], tuple(cg),
        tuple(condition.get("native_reference_xyz_m") or cg),
    )


def build_roster(mission):
    """Return every case in deterministic dispatch order. Missing inputs remain rows."""
    validate_mission(mission)
    primary = mission["primary"]
    contexts = [primary, *mission.get("variations", ())]
    forward, aft = mission["forward"], mission["aft"]
    launch = mission["launch"]
    routine = bool(mission.get("routine_declaration"))
    rows = {}
    roll = []

    for context in contexts:
        expected = context["mass_case"] == "expected"
        is_primary = context is primary
        places = {value["id"]: value for value in context["placements"]}
        day = context["atmosphere"]["day"]

        def add(phase, suffix, place, point, mode, *, seed=None, coverage_gap=None, nominal=False):
            key = ".".join((context["id"], phase, *suffix))
            if key in rows:
                raise ValueError(f"Duplicate mission case ID {key}")
            placement = places.get(place, {})
            point = point or {}
            condition = dict(phase=phase, day=day, mass_case=context["mass_case"], placement=place,
                             atmosphere=context["atmosphere"], speed_m_s=point.get("speed_m_s"),
                             speed_source=point.get("source"), cg_xyz_m=placement.get("cg_xyz_m"),
                             mass_kg=placement.get("mass_kg"),
                             battery_x_m=placement.get("battery_x_m"),
                             climb_path_limit_deg=mission.get("climb_path_limit_deg"),
                             climb_target_m_s=mission.get("climb_target_m_s"))
            if routine:
                condition.update(
                    role=suffix[0] if phase == "launch" else phase,
                    rationale=point.get("rationale"), power_mode=mode,
                    battery_xyz_m=placement.get("battery_xyz_m"), inertia_kg_m2=placement.get("inertia_kg_m2"),
                    reference=mission["reference"],
                )
            speed = condition["speed_m_s"]
            cg = condition["cg_xyz_m"]
            gap = coverage_gap
            if phase != "static" and (not _finite(speed, positive=True) or not condition["speed_source"]):
                gap = "Required speed or declaration source missing or invalid"
            elif (not _finite(condition["mass_kg"], positive=True) or not isinstance(cg, (list, tuple))
                  or len(cg) != 3 or not all(map(_finite, cg))):
                gap = "Declared installed mass or CG missing or invalid"
            elif any(not _finite(condition["atmosphere"].get(name), positive=True)
                     for name in ("density_kg_m3", "temperature_k", "pressure_pa")):
                gap = "Declared atmosphere missing or invalid"
            elif mode in ("full", "steady") and (
                not _finite(condition["climb_path_limit_deg"], positive=True)
                or condition["climb_path_limit_deg"] >= 90
            ):
                gap = "Declared climb path limit missing or invalid"
            rows[key] = dict(id=key, context=context["id"], primary=is_primary, phase=phase, mode=mode,
                             seed=seed, condition=condition, dispatch_gap=gap, w4_nominal=nominal)
            return key

        if mission["static"]:
            add("static", (), forward, STATIC_POINT, "static")
        if mission.get("cruise") is not None:
            placements = mission["cruise_placements"]
            ordered = sorted(placements, key=lambda place: place != forward)
            for place in ordered:
                off = add("cruise", (place, "off"), place, mission["cruise"], "off", nominal=expected)
                add("cruise", (place, "level"), place, mission["cruise"], "level", seed=off, nominal=expected)
        for launch_point in launch:
            name = launch_point["id"]
            off = add("launch", (name, "off"), forward, launch_point, "off", nominal=expected)
            level = add("launch", (name, "level"), forward, launch_point, "level", seed=off, nominal=expected)
            gap = None if expected else "Full-thrust and steady launch remain unchecked at this mass variation"
            full = add("launch", (name, "full"), forward, launch_point, "full", seed=off, coverage_gap=gap)
            steady = add("launch", (name, "steady"), forward, launch_point, "steady", seed=full, coverage_gap=gap)
            if is_primary and (not routine or "helix_angle" in mission["quantities"]):
                for parent in (off, level, full, steady):
                    for edge in ("low", "nominal", "high"):
                        for sign, label in ((-1, "minus"), (1, "plus")):
                            case = dict(rows[parent], id=f"{parent}.roll.{label}.{edge}", phase="roll",
                                        mode="roll", parent=parent, edge=edge, sign=sign, w4_nominal=False)
                            if routine:
                                band = mission["quantities"].get("pitch_trim_throw", {}).get("pitch_trim_band")
                                helix = mission["quantities"].get("helix_angle", {}).get("wingtip_helix_min")
                                band_known = _finite(band) and band >= 0
                                if not band_known or not _finite(helix, positive=True):
                                    case["dispatch_gap"] = case["dispatch_gap"] or "Signed roll pitch band or helix target is missing"
                                case["condition"] = dict(
                                    case["condition"], power_mode="off", parent_power_mode=rows[parent]["mode"],
                                    diagnostic_basis="power-off aerodynamic response at the parent matched lift",
                                    pitch_setting=edge,
                                    pitch_offset_deg={"low": -band, "nominal": 0., "high": band}[edge]
                                    if band_known else None,
                                    signed_helix_target=sign * helix if _finite(helix, positive=True) else None,
                                )
                            roll.append(case)
        if mission.get("fast") is not None:
            off = add("fast", ("off",), aft, mission["fast"], "off", nominal=expected)
            add("fast", ("level",), aft, mission["fast"], "level", seed=off, nominal=expected)
        if is_primary:
            for place in mission.get("grid", ()):
                add("grid", (place, "off"), place, mission.get("cruise"), "off")
    rows.update((row["id"], row) for row in roll)
    return list(rows.values())
