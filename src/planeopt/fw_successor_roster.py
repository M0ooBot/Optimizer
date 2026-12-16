"""Pure mission roster construction for dispatch and saved-result readers."""

from math import isfinite


STATIC_POINT = {"speed_m_s": 0, "source": "static test"}


def _finite(value, *, positive=False):
    return type(value) in (int, float) and isfinite(value) and (not positive or value > 0)


def build_roster(mission):
    """Return every case in deterministic dispatch order. Missing inputs remain rows."""
    primary = mission["primary"]
    contexts = [primary, *mission.get("variations", ())]
    references = {row["id"]: row for row in contexts}
    day_levels = {(row["atmosphere"]["day"], row["mass_case"]) for row in contexts}
    if len(references) != len(contexts) or len(day_levels) != len(contexts):
        raise ValueError("Duplicate mission atmosphere and mass context")
    if primary["mass_case"] != "expected" or any(
        context["atmosphere"]["temperature_k"] > primary["atmosphere"]["temperature_k"]
        for context in contexts
    ):
        raise ValueError("Primary mission context must be expected mass on the warmest day")
    forward, aft = mission["forward"], mission["aft"]
    launch = mission["launch"]
    if type(mission["static"]) is not bool or not isinstance(launch, list):
        raise ValueError("Declare static applicability and supply an airborne launch list")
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
            if is_primary:
                for parent in (off, level, full, steady):
                    for edge in ("low", "nominal", "high"):
                        for sign, label in ((-1, "minus"), (1, "plus")):
                            roll.append(dict(rows[parent], id=f"{parent}.roll.{label}.{edge}", phase="roll",
                                             mode="roll", parent=parent, edge=edge, sign=sign, w4_nominal=False))
        if mission.get("fast") is not None:
            off = add("fast", ("off",), aft, mission["fast"], "off", nominal=expected)
            add("fast", ("level",), aft, mission["fast"], "level", seed=off, nominal=expected)
        if is_primary:
            for place in mission.get("grid", ()):
                add("grid", (place, "off"), place, mission.get("cruise"), "off")
    rows.update((row["id"], row) for row in roll)
    return list(rows.values())
