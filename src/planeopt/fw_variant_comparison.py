"""Read-only comparison of points from a bound geometry revision and its parent."""

from hashlib import sha256
import json
from math import isclose, isfinite
import re

from .fw_archive_comparison import _conditions


_SHA256 = re.compile(r"[0-9a-f]{64}")
_TERN_ENGINE = "controlled-fin-screen-v1"
_TERN_UNITS = {
    "cn_beta_per_rad": "1/rad", "cn_beta_error_per_rad": "1/rad", "cn_beta_lower_per_rad": "1/rad",
    "cd_fin": "1", "drag_fin_n": "N", "lift_n": "N",
    "symmetric_trim_deg": "deg", "reserve_deg": "deg", "up_reserve_deg": "deg", "down_reserve_deg": "deg",
    "up_limit_deg": "deg", "down_limit_deg": "deg", "mass_kg": "kg", "cg_x_m": "m",
}
_FIXED_POINT_FIELDS = frozenset((
    "surface_inclusion", "reference_frame", "normalization", "reference_dimensions", "axes_reference",
    "speed_ms", "atmosphere", "sideslip_deg", "power", "controls_deg", "trim_basis", "initialization", "alpha_deg",
))


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _named(value):
    return (isinstance(value, str) and bool(value.strip())
            and value.strip().lower() not in ("unknown", "unavailable", "unspecified", "n/a"))


def _number(value):
    if type(value) not in (int, float):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


def _digest(value):
    return isinstance(value, str) and bool(_SHA256.fullmatch(value))


def parent_result_sha256(record):
    """Return the explicit content binding for the named parent run."""
    value = _mapping(record.get("input_hashes")).get("parent_result_sha256")
    return value if _digest(value) else None


def _paired_geometry(catalog):
    if not catalog:
        return None
    run, geometry = catalog["run"], catalog["geometry"]
    encoded = json.dumps(geometry, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return dict(id=geometry.get("geometry_id") or run.get("revision"),
                sha256=sha256(encoded).hexdigest() if geometry else None)


def _parameters(geometry, key):
    rows = geometry.get(key)
    if not isinstance(rows, list) or not rows:
        return {}
    result = {}
    for row in rows:
        row = _mapping(row)
        name = row.get("id")
        if not _named(name) or name in result or not _named(row.get("units")) or not _number(row.get("value")):
            return {}
        result[name] = row
    return result


def _geometry_changes(parent, child, tern):
    if not _named(parent.get("axes")) or parent["axes"] != child.get("axes"):
        return [], "geometry_axes_missing_or_different"
    before, after = (_parameters(geometry, "edit_parameters") for geometry in (parent, child))
    declared = _parameters(child, "parameter_inputs")
    if not before or before.keys() != after.keys() or not declared or declared.keys() - before.keys():
        return [], "geometry_edit_binding_missing"
    changes = []
    for name, old in before.items():
        new, edit = after[name], declared.get(name)
        if {key: val for key, val in old.items() if key != "value"} != {
                key: val for key, val in new.items() if key != "value"}:
            return [], "geometry_parameter_definition_mismatch"
        if edit is not None and (not _number(edit.get("parent_value")) or edit["parent_value"] != old["value"]
                                 or edit["value"] != new["value"] or edit["units"] != new["units"]):
            return [], "geometry_edit_binding_mismatch"
        if old["value"] != new["value"]:
            if edit is None:
                return [], "geometry_edit_binding_missing"
            changes.append(dict(field=name, before=old["value"], after=new["value"], units=new["units"]))
    if not changes:
        return [], "no_declared_geometry_change"
    if tern:
        if not _tern_geometry(parent, child, before, after):
            return [], "geometry_edit_binding_mismatch"
    elif not _generic_geometry(parent, child, before, after):
        return [], "undeclared_geometry_change"
    return changes, None


def _geometry_contents(geometry):
    metadata = {"geometry_id", "edit_parameters", "parameter_inputs"}
    return {key: value for key, value in geometry.items() if key not in metadata}


def _changed_paths(before, after, prefix=()):
    for key in before.keys() | after.keys():
        path = (*prefix, key)
        if key in before and key in after:
            a, b = before[key], after[key]
            if isinstance(a, dict) and isinstance(b, dict):
                yield from _changed_paths(a, b, path)
                continue
            if a == b:
                continue
        yield path


def _generic_geometry(parent, child, before, after):
    declared_paths = set()
    for name, parameter in before.items():
        path = parameter.get("geometry_path")
        if path is None:
            continue
        if not isinstance(path, list) or not path or not all(_named(part) for part in path):
            return False
        for geometry, parameters in ((parent, before), (child, after)):
            value = _geometry_contents(geometry)
            for part in path:
                value = _mapping(value).get(part)
            if not _number(value) or value != parameters[name]["value"]:
                return False
        declared_paths.add(tuple(path))
    changed = set(_changed_paths(_geometry_contents(parent), _geometry_contents(child)))
    return changed.issubset(declared_paths)


def _close(value, expected, *, tolerance=1e-10):
    return _number(value) and isclose(value, expected, rel_tol=0, abs_tol=tolerance)


def _vector_close(value, expected):
    return isinstance(value, list) and len(value) == len(expected) and all(
        _close(actual, target) for actual, target in zip(value, expected))


def _tern_geometry(parent, child, before, after):
    # The frozen sizing model varies only the two fin dimensions and their derived geometry.
    fixed = ("planform", "wing", "controls", "fixed_airframe", "constraints")
    if any(not parent.get(key) or parent[key] != child.get(key) for key in fixed):
        return False
    derived_fins = {"height_m", "chord_m", "root_te_x_m", "quarter_chord_x_m", "pair_area_m2",
                    "pair_mass_kg", "pair_cg_xyz_m", "yaw_arm_m"}
    for path in _changed_paths(_geometry_contents(parent), _geometry_contents(child)):
        if path[0] != "installed" and (len(path) != 2 or path[0] != "fins" or path[1] not in derived_fins):
            return False
    return _tern_installation(parent, before) and _tern_installation(child, after)


def _tern_installation(geometry, parameters):
    fins, fixed, wing, installed = (_mapping(geometry.get(name))
                                    for name in ("fins", "fixed_airframe", "wing", "installed"))
    height, chord = (fins.get(f"{dimension}_m") for dimension in ("height", "chord"))
    for dimension, size in (("height", height), ("chord", chord)):
        item = parameters.get(f"fins.{dimension}_mm", {})
        if not _number(size) or size <= 0 or item.get("units") != "mm" or size != item["value"] / 1000:
            return False
    if fins.get("count") != 2 or fins.get("shape") != "vertical rectangle":
        return False
    root_x, root_y, root_z, density = (fins.get(name) for name in
                                      ("root_le_x_m", "root_abs_y_m", "root_z_m", "areal_density_kg_m2"))
    fixed_mass = fixed.get("mass_kg")
    fixed_cg = [fixed.get(f"cg_{axis}_m") for axis in "xyz"]
    span = wing.get("span_m")
    if (not all(map(_number, (root_x, root_y, root_z, density, fixed_mass, *fixed_cg, span)))
            or min(density, fixed_mass, span) <= 0 or root_y != span / 2):
        return False
    area = 2 * height * chord
    fin_mass, pair_cg = area * density, [root_x + chord / 2, 0., root_z + height / 2]
    mass = fixed_mass + fin_mass
    cg = [(fixed_mass * base + fin_mass * fin) / mass for base, fin in zip(fixed_cg, pair_cg)]
    quarter_chord = root_x + chord / 4
    required = {"pair_area_m2": area, "quarter_chord_x_m": quarter_chord}
    optional = {"pair_mass_kg": fin_mass, "root_te_x_m": root_x + chord, "yaw_arm_m": quarter_chord - cg[0]}
    return (all(_close(fins.get(key), value) for key, value in required.items())
            and all(key not in fins or _close(fins[key], value) for key, value in optional.items())
            and ("pair_cg_xyz_m" not in fins or _vector_close(fins["pair_cg_xyz_m"], pair_cg))
            and set(installed) == {"mass_kg", "cg_xyz_m"}
            and _close(installed["mass_kg"], mass) and _vector_close(installed["cg_xyz_m"], cg))


def _supported(case):
    return (case.get("support") in ("available", "supported")
            and case.get("status", "available") in ("ok", "available", "supported", "evaluated")
            and case.get("operating_supported", True) is True)


def _coverage(catalog, view):
    if not catalog:
        return dict(run_complete=None, case_support="unavailable", available_cases=None, total_cases=None)
    case = view.get("case", {})
    blocked = {row.get("case_id") for row in catalog["gaps"] if _operating_point_gap(row)}
    point_gap, _ = _declared_point_gaps(view, catalog)
    if point_gap:
        blocked.add(case.get("case_id"))
    coverage = case.get("support", "unavailable")
    if point_gap:
        coverage = "unavailable"
    elif coverage in ("available", "supported") and not _supported(case):
        coverage = "unsupported"
    return dict(
        run_complete=catalog["run"].get("completeness"), case_support=coverage,
        available_cases=sum(_supported(row) and row["case_id"] not in blocked for row in catalog["cases"])
        if None not in blocked else 0,
        total_cases=len(catalog["cases"]),
    )


def _models_agree(parent, child, parent_record, child_record):
    engine = parent.get("engine")
    if not _named(engine) or engine != child.get("engine"):
        return False
    if engine == _TERN_ENGINE:
        diagnostics = parent_record.get("diagnostics")
        return bool(diagnostics) and diagnostics == child_record.get("diagnostics")
    model = parent.get("model_sha256") or parent_record.get("model_sha256")
    child_model = child.get("model_sha256") or child_record.get("model_sha256")
    return (_digest(model) and model == child_model and parent.get("solver") == child.get("solver")
            and parent.get("solver_versions") == child.get("solver_versions")
            and parent.get("policy_version") == child.get("policy_version"))


def _condition_gaps(baseline, variant, baseline_geometry, variant_geometry, tern):
    cases = baseline, variant
    if tern:
        # In this retained level-flight model, the edit changes installed mass and CG.
        # Check them against each run and match the commanded state separately.
        if baseline.get("case_id") != variant.get("case_id") or baseline["case_id"] not in ("cruise", "slow"):
            return [{"reason": "condition_mismatch", "field": "case_id"}]
        conditions = [_mapping(case.get("condition")) for case in cases]
        if any(not all(_number(condition.get(name)) for name in ("speed_ms", "density_kg_m3", "beta_deg"))
               or condition["speed_ms"] <= 0 or condition["density_kg_m3"] <= 0
               or condition.get("basis") != "level, trim proxy" for condition in conditions):
            return [{"reason": "required_condition_missing"}]
        for case, condition, geometry in zip(cases, conditions, (baseline_geometry, variant_geometry)):
            installed = _mapping(geometry.get("installed"))
            cg = installed.get("cg_xyz_m")
            mass = installed.get("mass_kg")
            if (not _number(mass) or mass <= 0 or not isinstance(cg, list) or len(cg) != 3
                    or not all(map(_number, (*cg, condition.get("mass_kg"), condition.get("cg_x_m"))))
                    or condition["mass_kg"] != mass or condition["cg_x_m"] != cg[0]):
                return [{"reason": "installed_condition_binding_mismatch"}]
            if not _close(_mapping(case.get("point")).get("lift_n"), mass * 9.80665):
                return [{"reason": "installed_lift_binding_mismatch"}]
        ignored = {"mass_kg", "cg_x_m"}
    else:
        conditions = [_mapping(case.get("comparison_conditions")) for case in cases]
        for case, condition in zip(cases, conditions):
            if not _FIXED_POINT_FIELDS.issubset(_conditions(case)):
                return [{"reason": "required_condition_missing"}]
            if not _primary_condition_agrees(_mapping(case.get("condition")), condition):
                return [{"reason": "operating_condition_binding_mismatch"}]
        if cases[0].get("condition") != cases[1].get("condition"):
            return [{"reason": "condition_mismatch", "field": "condition"}]
        ignored = {"geometry_hash", "lift_n", "projected_semispan_m", "symmetric_state"}
    before, after = conditions
    return [dict(reason="condition_mismatch", field=field) for field in sorted((before.keys() | after.keys()) - ignored)
            if field not in before or field not in after or before[field] != after[field]]


def _primary_condition_agrees(primary, condition):
    if any(name in primary and primary[name] != value for name, value in condition.items()):
        return False
    aliases = {"speed_m_s": condition["speed_ms"], "beta_deg": condition["sideslip_deg"]}
    for name in ("pressure_pa", "temperature_k", "density_kg_m3"):
        aliases[name] = condition["atmosphere"][name]
    power = condition["power"]
    aliases["power_mode"] = power["mode"] if isinstance(power, dict) else power
    return all(alias not in record or record[alias] == value for record in (primary, condition)
               for alias, value in aliases.items())


def _condition_view(case, run):
    if run.get("engine") != _TERN_ENGINE and "comparison_conditions" in case:
        return case["comparison_conditions"]
    return case.get("condition")


def _quantity_supported(case, quantity):
    support = case.get("point_support", {})
    return isinstance(support, dict) and support.get(quantity, "available") in ("available", "supported")


def _point_values(case, geometry, tern, blocked_quantities):
    values = _mapping(case.get("point")).copy()
    if not tern:
        return values, _mapping(case.get("point_units")), {}
    explicit = case.get("point_units", {})
    units = {name: expected for name, expected in _TERN_UNITS.items()
             if isinstance(explicit, dict) and explicit.get(name, expected) == expected}
    values.pop("cn_beta_lower_per_rad", None)
    condition = case["condition"]
    area = _mapping(geometry.get("wing")).get("area_m2")
    coefficient = values.get("cd_fin")
    derivations = {}
    if (all(map(_number, (area, coefficient))) and area > 0 and "cd_fin" in units
            and "cd_fin" not in blocked_quantities and _quantity_supported(case, "cd_fin")):
        drag = .5 * condition["density_kg_m3"] * condition["speed_ms"] ** 2 * area * coefficient
        if "drag_fin_n" not in values:
            values["drag_fin_n"] = drag
            derivations["drag_fin_n"] = "Saved fin drag coefficient times freestream dynamic pressure and wing area."
        elif not _number(values["drag_fin_n"]) or not isclose(values["drag_fin_n"], drag, rel_tol=0, abs_tol=1e-10):
            values["drag_fin_n"] = None
    derivative, error = values.get("cn_beta_per_rad"), values.get("cn_beta_error_per_rad")
    if (all(map(_number, (derivative, error))) and error >= 0
            and all(name in units and name not in blocked_quantities and _quantity_supported(case, name)
                    for name in ("cn_beta_per_rad", "cn_beta_error_per_rad"))):
        values["cn_beta_lower_per_rad"] = derivative - error
        derivations["cn_beta_lower_per_rad"] = "Saved directional stability derivative minus its saved error bound."
    values.update(mass_kg=condition["mass_kg"], cg_x_m=condition["cg_x_m"])
    return values, units, derivations


def _point_deltas(baseline, variant, baseline_geometry, variant_geometry, tern, blocked_quantities):
    before, before_units, before_sources = _point_values(baseline, baseline_geometry, tern, blocked_quantities)
    after, after_units, after_sources = _point_values(variant, variant_geometry, tern, blocked_quantities)
    deltas, gaps = [], []
    for quantity in sorted(before.keys() | after.keys()):
        a, b = before.get(quantity), after.get(quantity)
        unit = before_units.get(quantity)
        if (not _number(a) or not _number(b) or not _named(unit) or unit != after_units.get(quantity)
                or quantity in blocked_quantities
                or not all(_quantity_supported(case, quantity) for case in (baseline, variant))
                or not _number(b - a)):
            gaps.append(dict(reason="missing_or_incompatible_paired_quantity", quantity=quantity))
            continue
        row = dict(quantity=quantity, baseline=a, variant=b, delta=b - a, units=unit)
        sources = {arm: values[quantity] for arm, values in (("baseline", before_sources), ("variant", after_sources))
                   if quantity in values}
        if sources:
            row["derivation"] = sources
        deltas.append(row)
    return deltas, gaps


def _operating_point_gap(row):
    quantity = row.get("quantity")
    return (_named(quantity) and quantity.casefold().startswith("operating point")
            and row.get("status", row.get("state")) not in ("available", "supported"))


def _declared_point_gaps(view, catalog):
    rows = [row for row in catalog["gaps"] if row.get("case_id") is None] + view.get("gaps", [])
    point_gap, quantities = None, set()
    for row in rows:
        if row.get("status", row.get("state")) in ("available", "supported"):
            continue
        quantity = row.get("quantity")
        if not _named(quantity):
            continue
        if _operating_point_gap(row):
            point_gap = row.get("reason") or "The saved operating point is unavailable."
        else:
            quantities.add(quantity)
    return point_gap, quantities


def compare_variant_point(variant, variant_catalog, variant_record, baseline, baseline_catalog, baseline_record,
                          *, baseline_run_id, baseline_case_id, binding_gap=None):
    """Describe one requested pair. Run selection and the parent byte binding are checked by the reader."""
    base_case, var_case = baseline.get("case", {}), variant["case"]
    var_run = variant_catalog["run"]
    base_run = baseline_catalog["run"] if baseline_catalog else {}
    result = dict(
        status="unavailable", baseline_run_id=baseline_run_id, baseline_case_id=baseline_case_id,
        variant_run_id=var_run["run_id"], variant_case_id=var_case["case_id"],
        geometry=dict(status="unavailable", baseline=_paired_geometry(baseline_catalog),
                      variant=_paired_geometry(variant_catalog), changes=[]),
        coverage=dict(baseline=_coverage(baseline_catalog, baseline), variant=_coverage(variant_catalog, variant),
                      paired_quantities=0),
        conditions=dict(baseline=_condition_view(base_case, base_run),
                        variant=_condition_view(var_case, var_run)),
        deltas=[], gaps=[],
    )
    gaps = result["gaps"]
    if binding_gap:
        gaps.append(dict(reason=binding_gap))
        return result
    if not all(run.get("owner_verified") and run.get("run_id_verified") for run in (base_run, var_run)):
        gaps.append(dict(reason="unverified_run_identity"))
        return result
    if (not _named(base_run.get("revision")) or not _named(var_run.get("revision"))
            or base_run["revision"] == var_run["revision"]):
        gaps.append(dict(reason="missing_or_identical_revisions"))
        return result

    baseline_geometry, variant_geometry = baseline_catalog["geometry"], variant_catalog["geometry"]
    tern = var_run.get("engine") == base_run.get("engine") == _TERN_ENGINE
    changes, geometry_gap = _geometry_changes(baseline_geometry, variant_geometry, tern)
    if geometry_gap:
        gaps.append(dict(reason=geometry_gap))
    else:
        result["geometry"].update(status="verified", changes=changes)
    if not _models_agree(base_run, var_run, baseline_record, variant_record):
        gaps.append(dict(reason="incompatible_model"))
    blocked_quantities = set()
    for arm, point, case, catalog in (("baseline", baseline, base_case, baseline_catalog),
                                      ("variant", variant, var_case, variant_catalog)):
        point_gap, quantities = _declared_point_gaps(point, catalog)
        blocked_quantities.update(quantities)
        if point_gap or not _supported(case):
            reason = point_gap or case.get("reason")
            result["coverage"][arm]["case_support"] = "unavailable"
            gaps.append(dict(reason="unsupported_operating_point", arm=arm, detail=reason))
    if gaps:
        return result

    gaps.extend(_condition_gaps(base_case, var_case, baseline_geometry, variant_geometry, tern))
    if gaps:
        return result
    deltas, unavailable = _point_deltas(
        base_case, var_case, baseline_geometry, variant_geometry, tern, blocked_quantities)
    gaps.extend(unavailable)
    if not deltas:
        gaps.append(dict(reason="no_supported_paired_quantities"))
        return result
    result.update(status="matched", deltas=deltas)
    result["coverage"]["paired_quantities"] = len(deltas)
    return result
