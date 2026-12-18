"""Compare two independently saved stock-direct-v2 routine evaluations."""

from collections import defaultdict
from math import isfinite

from . import fw_results as reader
from . import fw_results_adapters as adapters
from .fw_archive_comparison import _describe, _distribution_gaps, _integrate
from .fw_successor_mission import fingerprint
from .fw_successor_routine_bindings import ENGINE
from .fw_successor_routine_store import read_parent
from .fw_successor_store import EvidenceError


SCHEMA = "fw-routine-comparison-v1"
_CONFIGURATION = "stock-direct-v2"
_TRIM = {"launch", "cruise", "fast", "grid"}
_OPERATING = _TRIM | {"static", "roll"}
_POWERED = {"level", "full", "steady"}
_ATMOSPHERE = ("pressure_pa", "temperature_k", "density_kg_m3", "dynamic_viscosity_pa_s")
_INSTALLED = ("mass_kg", "cg_xyz_m", "inertia_kg_m2", "native_reference_xyz_m")
_PROVENANCE = {"day", "speed_source", "rationale"}
_REFERENCE_AXES = "geometry: x aft, y right, z up"
_OUTER_START_FRACTION = 0.6


def _finite(value):
    return type(value) in (int, float) and isfinite(value)


def _by_case(rows):
    indexed = {row["case_id"]: row for row in rows}
    if len(indexed) != len(rows):
        raise EvidenceError("Duplicate saved case identity")
    return indexed


class _Arm:
    def __init__(self, design, run_id):
        self.record, self.route, self.digest = read_parent(design, run_id)
        record = self.record
        config = record.get("configuration") or {}
        if record.get("engine") != ENGINE or config.get("id") != _CONFIGURATION:
            raise EvidenceError(f"{run_id} must be a {_CONFIGURATION} routine run")
        if record.get("status") != "completed" or record.get("parent_run_id") or record.get("investigation"):
            raise EvidenceError(f"{run_id} must be a complete independent evaluation")
        plan, mission, bindings = (record[key] for key in ("plan_fingerprint_input", "mission", "bindings"))
        revision = record.get("revision")
        if (not revision or revision != mission.get("revision") or revision != bindings.get("revision")
                or config != plan.get("configuration") or config != bindings.get("configuration")
                or not config.get("fingerprint") or not bindings.get("model_sha256")
                or not (record.get("input_hashes") or {}).get("catalog")
                or record.get("input_hashes") != bindings.get("input_hashes")
                or fingerprint(plan) != record.get("plan_fingerprint")
                or fingerprint(mission) != plan.get("mission_sha256")
                or plan["mission_sha256"] != bindings.get("mission_sha256")):
            raise EvidenceError(f"{run_id} has inconsistent saved revision, mission or plan bindings")
        planned = _by_case(plan["cases"])
        self.cases = _by_case(record["cases"])
        observed = record["mission_result"]["records"]
        work = record["work"]
        if (planned.keys() != self.cases.keys() or observed.keys() - planned.keys()
                or work["bounds"] != plan["work_bounds"] or work["bounds"]["logical_cases"] != len(planned)
                or work["actual"]["logical_cases_accounted"] != len(planned)):
            raise EvidenceError(f"{run_id} has incomplete or inconsistent case accounting")
        for key, case in self.cases.items():
            if any(case.get(field) != planned[key].get(field) for field in ("category", "mode", "condition")):
                raise EvidenceError(f"{run_id} case {key} does not match its saved plan")
            point = observed.get(key)
            if case["category"] in _OPERATING and point is not None and (
                point.get("id") != key or point.get("phase") != case["category"]
                or point.get("mode") != case["mode"] or point.get("condition") != case["condition"]
            ):
                raise EvidenceError(f"{run_id} observation {key} does not match its saved case")
        self.catalog = reader._catalog(self.route, self.route / "result.json", record)

    def overview(self):
        run = self.catalog["run"]
        summary = self.catalog["summary"]
        return dict(run=run, result_sha256=self.digest, plan_fingerprint=self.record["plan_fingerprint"],
                    mission_sha256=self.record["bindings"]["mission_sha256"],
                    coverage=summary.get("coverage"), margins=summary.get("margins"),
                    requirements=summary.get("requirements"),
                    installation=self.catalog["geometry"].get("installation"),
                    cruise_stability=summary.get("cruise_stability"), cg=summary["mission"].get("grid"),
                    warnings=self.catalog["warnings"], gaps=self.catalog["gaps"])

    def point(self, case_id):
        return reader._operating_point(self.catalog, self.route, self.record, case_id)

    def strips(self, view):
        case = view["case"]
        evidence_id = f"{case['case_id']}:native-strips"
        if not _supported(case) or evidence_id not in view["evidence_ids"]:
            return dict(status="unavailable", reason="Verified direct trim and native strips are required")
        try:
            dataset = reader._get(self.catalog["series"], "evidence_id", evidence_id)
            rows = reader._all_rows(dataset, self.route, self.record)
            native, rows, series = adapters.native_comparison(case, dataset, rows, self.record)
        except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
            return dict(status="unavailable", evidence_id=evidence_id, reason=str(error))
        metadata = native["comparison_conditions"]
        span = metadata["projected_semispan_m"]
        cl = native["aircraft_cl"]
        result = dict(evidence_id=evidence_id, status="unavailable")
        if series["support"] != "available" or not _finite(span) or span <= 0:
            return result | {"reason": series.get("comparison_gap", "Unverified wing strip support or span")}
        if (metadata["speed_ms"] != case["condition"]["speed_m_s"] or metadata["sideslip_deg"] != 0
                or not _finite(cl) or metadata["power"] is None):
            return result | {"reason": "Saved AVL speed, sideslip, propulsion or lift basis is unavailable"}
        series = {**series, "evidence_id": evidence_id, "rows": rows}
        surface_ids = set(metadata["surface_inclusion"])
        full = _describe(native, series, surface_ids, (-span, span), _OUTER_START_FRACTION * span, (-span, span))
        gaps = list(_distribution_gaps(full))
        if gaps or full["center_share_pct"] is None:
            return result | {"reason": gaps or "Wing lift is insufficient for a regional share"}
        strips = sorted((row["y_left_m"], row["y_right_m"], row["lift_n"]) for row in rows
                        if row["surface"] == "wing")
        return dict(status="available", evidence_id=evidence_id, span_m=span, strips=strips,
                    fin_loads_n=full["fin_loads_n"], closure_residual_n=full["closure_residual_n"])


def _key(value):
    if isinstance(value, dict):
        return tuple((key, _key(item)) for key, item in sorted(value.items()))
    if isinstance(value, list):
        return tuple(map(_key, value))
    return value


def _role(case):
    condition = case["condition"]
    return (case["category"], case.get("mode"), condition.get("role"), condition.get("placement"),
            condition.get("mass_case"), condition.get("parent_power_mode"), condition.get("pitch_setting"))


def _physical(case):
    condition = case["condition"]
    physical = {key: value for key, value in condition.items() if key not in _PROVENANCE | {"reference"}}
    physical["atmosphere"] = {key: condition["atmosphere"].get(key) for key in _ATMOSPHERE}
    reference = condition.get("reference", {})
    physical["reference_axes"] = reference.get("coordinates")
    if case["category"] != "grid":
        for field in _INSTALLED:
            physical.pop(field, None)
    return physical


def _condition_key(case):
    if case["category"] not in _OPERATING:
        return None, "non_operating_case"
    try:
        physical = _physical(case)
        source = case["condition"]
        mass = source.get("mass_kg")
        cg = source.get("cg_xyz_m")
        speed = physical.get("speed_m_s")
        if (not _finite(speed) or (speed != 0 if case["category"] == "static" else speed <= 0)
                or not all(_finite(value) and value > 0 for value in physical["atmosphere"].values())
                or not _finite(mass) or mass <= 0 or not isinstance(cg, list) or len(cg) != 3
                or not all(map(_finite, cg)) or physical.get("reference_axes") != _REFERENCE_AXES):
            return None, "incomplete_physical_condition"
        if case["category"] == "roll" and (not _finite(physical.get("pitch_offset_deg"))
                                           or not _finite(physical.get("signed_helix_target"))):
            return None, "incomplete_roll_condition"
        return _role(case), _key(physical)
    except (KeyError, AttributeError, TypeError):
        return None, "incomplete_physical_condition"


def _match(arms):
    groups = [defaultdict(list), defaultdict(list)]
    unmatched = [[], []]
    for arm, by_condition, rejected in zip(arms, groups, unmatched, strict=True):
        for case in arm.cases.values():
            role, condition = _condition_key(case)
            if role is None:
                rejected.append(dict(case=case, reason=condition))
            else:
                by_condition[role, condition].append(case)
    baseline, edited = groups
    pairs = []
    for key in dict.fromkeys([*baseline, *edited]):
        a, b = baseline.get(key, []), edited.get(key, [])
        if len(a) == len(b) == 1:
            pairs.append((a[0], b[0]))
            continue
        ambiguous = len(a) > 1 or len(b) > 1
        for group, other, rejected in ((a, edited, unmatched[0]), (b, baseline, unmatched[1])):
            candidates = [case for (role, _), rows in other.items() if role == key[0] for case in rows]
            for case in group:
                physical = _physical(case)
                related = []
                for row in candidates:
                    candidate = _physical(row)
                    changes = sorted(field for field in physical.keys() | candidate.keys()
                                     if physical.get(field) != candidate.get(field))
                    related.append(dict(case_id=row["case_id"], changed_fields=changes))
                rejected.append(dict(case=case, reason="ambiguous_match" if ambiguous else "no_matching_condition",
                                     other_role_candidates=related))
    return pairs, unmatched


def _supported(case):
    return (case.get("support") == "available" and case.get("status") == "supported"
            and case.get("observation_verified") is True and case.get("dense_binding") != "incomplete"
            and case.get("execution") in ("dispatched", "reused"))


def _state(view):
    case = view["case"]
    if case.get("observation_verified") is True and case.get("dense_binding") != "incomplete":
        return case.get("point", {}).get("state", {})
    return {}


def _sample(value, basis, supported):
    number = value if _finite(value) else None
    return dict(value=number, basis=basis, supported=number is not None and supported)


def _power_sample(state, mode, supported):
    installed = state.get("installed_propulsion") or {}
    power = state.get("electrical_power_w")
    released = (installed.get("mode") == mode and installed.get("electrical_equilibrium_supported") is True
                and installed.get("electrical_power_w") == power and _finite(power) and power >= 0)
    return _sample(power, f"{mode} modeled electrical input", supported and released)


def _metric(a, b, units, compatible):
    if not a["supported"] or not b["supported"]:
        status = "unavailable"
    elif not compatible or a["basis"] != b["basis"]:
        status = "incompatible"
    else:
        status = "matched"
    return dict(baseline=a, edited=b, units=units, status=status,
                delta=b["value"] - a["value"] if status == "matched" else None)


def _roll_basis(state):
    limits = state.get("available_roll_range_deg")
    if (isinstance(limits, list) and len(limits) == 2 and all(map(_finite, limits)) and limits[0] > limits[1]):
        return "empty signed travel interval (upper minus lower bound)"
    if _finite(state.get("required_roll_deg")) and state.get("assessment") == "pass":
        return "clearance from balanced command to nearest signed stop"
    residuals = state.get("endpoint_residuals")
    if isinstance(residuals, list) and len(residuals) == 2 and all(map(_finite, residuals)):
        return "signed travel does not bracket balance (equivalent command shortfall)"
    return None


def _load_share(arms, views, compatible):
    sides = [arm.strips(view) for arm, view in zip(arms, views, strict=True)]
    spans = [side.get("span_m") for side in sides]
    common = min(spans) if all(map(_finite, spans)) else None
    outer = _OUTER_START_FRACTION * common if common else None
    basis = "Wind-axis lift integrated over the outer 40% of the shared projected main-wing span, at each revision's own trim"
    for side in sides:
        if side["status"] != "available":
            continue
        span = common or side["span_m"]
        start = _OUTER_START_FRACTION * span
        strips = side.pop("strips")
        total = _integrate(strips, -span, span)[1]
        outboard = _integrate(strips, -span, -start)[1] + _integrate(strips, start, span)[1]
        share = 100 * outboard / total if abs(total) > 1e-8 else None
        side.update(integrated_span_m=span, main_wing_lift_n=total, outer_lift_n=outboard, outer_share_pct=share)
    shares = [_sample(side.get("outer_share_pct"), basis, common is not None) for side in sides]
    return dict(basis=basis, within_strip_assumption="Uniform force per projected unit span",
                common_semispan_m=common, outer_start_y_m=outer, baseline=sides[0], edited=sides[1],
                outer_share=_metric(*shares, "percentage points", compatible))


def _pair(arms, a, b, compatible):
    views = [arm.point(row["case_id"]) for arm, row in zip(arms, (a, b), strict=True)]
    phase, mode = a["category"], a["mode"]
    cases, states = [view["case"] for view in views], list(map(_state, views))
    conditions = [row["condition"] for row in (a, b)]
    installed = {key: dict(baseline=conditions[0].get(key), edited=conditions[1].get(key))
                 for key in (*_INSTALLED, "reference") if conditions[0].get(key) != conditions[1].get(key)}
    result = dict(phase=phase, mode=mode, matched_condition=_physical(a), installed_input_changes=installed,
                  metrics={})
    for label, planned, view in zip(("baseline", "edited"), (a, b), views, strict=True):
        case = view["case"]
        point = case.get("point", {}) if case.get("observation_verified") is True else {}
        result[label] = dict(case_id=case["case_id"], condition=planned["condition"],
                             support=case["support"], status=case["status"], execution=case.get("execution"),
                             planned_support=planned.get("support"), reason=case.get("reason") or planned.get("reason"),
                             evidence_ids=view["evidence_ids"], gaps=view["gaps"],
                             observation_verified=case.get("observation_verified"),
                             dense_binding=case.get("dense_binding"), dense_binding_reason=case.get("dense_binding_reason"),
                             checks=point.get("checks"), stall_eligibility=point.get("stall_eligibility"))
    metrics = result["metrics"]
    supported = list(map(_supported, cases))
    if phase in _TRIM:
        samples = [_sample(state.get("elevator_deg"), f"{mode} equilibrium symmetric command",
                           ok and not (case.get("point", {}).get("checks", {}).get("W3") or {}).get("conditional"))
                   for state, case, ok in zip(states, cases, supported, strict=True)]
        metrics["pitch_trim_deg"] = _metric(*samples, "deg", compatible)
    if mode in _POWERED or phase == "static":
        samples = [_power_sample(state, mode, ok) for state, ok in zip(states, supported, strict=True)]
        metrics["electrical_power_w"] = _metric(*samples, "W", compatible)
    if phase == "roll":
        for label, state in zip(("baseline", "edited"), states, strict=True):
            result[label]["roll"] = adapters.fields(state, ("assessment", "parent_supported", "sign", "pitch_deg",
                                                             "available_roll_range_deg", "required_roll_deg", "gap"))
        samples = []
        for state, ok, condition in zip(states, supported, conditions, strict=True):
            basis = _roll_basis(state)
            resolved = state.get("parent_supported") is True and state.get("assessment") in ("pass", "fail")
            signed_setting = (state.get("helix") == condition["signed_helix_target"]
                              and state.get("band_offset_deg") == condition["pitch_offset_deg"])
            samples.append(_sample(state.get("travel_margin_deg"), basis,
                                   ok and basis is not None and resolved and signed_setting))
        metrics["signed_roll_travel_margin_deg"] = _metric(*samples, "deg", compatible)
    if phase == "cruise":
        result["load_distribution"] = _load_share(arms, views, compatible)
    return result


def compare_saved_routines(design, baseline_run_id, edited_run_id, *, edited_design=None):
    """Read each independent saved evaluation once and compare its declared operating conditions."""
    if baseline_run_id == edited_run_id:
        raise EvidenceError("Supply two distinct saved routine run IDs")
    try:
        arms = (_Arm(design, baseline_run_id), _Arm(edited_design or design, edited_run_id))
    except (OSError, KeyError, TypeError, AttributeError, ValueError) as error:
        if isinstance(error, EvidenceError):
            raise
        raise EvidenceError(f"Cannot read saved routine comparison inputs: {error}") from error
    baseline, edited = [arm.overview() for arm in arms]
    warnings = []
    for field in ("configuration", "model_sha256", "solver"):
        if baseline["run"].get(field) != edited["run"].get(field):
            warnings.append(dict(reason="changed_model_binding", field=field))
    if baseline["run"]["input_hashes"].get("catalog") != edited["run"]["input_hashes"].get("catalog"):
        warnings.append(dict(reason="changed_catalog_binding"))
    pairs, unmatched = _match(arms)
    return dict(schema=SCHEMA, delta_convention="edited minus baseline", baseline=baseline, edited=edited,
                warnings=warnings, matched_count=len(pairs),
                matched=[_pair(arms, a, b, not warnings) for a, b in pairs],
                unmatched=dict(baseline=unmatched[0], edited=unmatched[1]))
