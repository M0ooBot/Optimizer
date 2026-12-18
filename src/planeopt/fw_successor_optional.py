"""Internal policies for the dormant stock flying-wing experiments."""

from copy import deepcopy
from dataclasses import dataclass

from .fw_successor_direct import MAX_TRIM_STATES
from .fw_successor_mission import fingerprint
from .fw_successor_mission_roll import ROLL_CALL_LIMIT
from .fw_successor_reduction import ROLL_COMMAND_BAND_DEG, ROLL_RECOVERY_METHOD
from .fw_successor_reduction_powered import (
    DIRECT_CHECK_LIMIT, LOCAL_ITERATION_LIMIT, POWER_LOOKUP_LIMIT, TOTAL_LOCAL_ITERATION_LIMIT,
)
from .fw_successor_routine_plan import (
    CONFIGURATION, VSM_CASE_ID, RoutinePlan, _aliases, _counts, _direct_cases, _opening, avl_case_limits,
)


POWERED_MODES = frozenset({"level", "full", "steady"})
POWERED_RECOVERY_METHOD = "bounded-local-powered-with-direct-recovery-v2"
DELIVERED_THRUST_METHOD = "stock-avl-direct-delivered-thrust-v2"
_NAMES = {
    "stock-powered-v1": ("powered",),
    "stock-roll-v1": ("roll",),
    "stock-reduced-v1": ("powered", "roll"),
    "stock-direct-v2": (),
    "stock-powered-v2": ("powered",),
    "stock-roll-v2": ("roll",),
    "stock-reduced-v2": ("powered", "roll"),
}


@dataclass(frozen=True)
class OptionalRoutinePolicy:
    configuration: str
    switches: tuple[str, ...]

    @property
    def delivered_thrust(self):
        return self.configuration.endswith("-v2")

    @property
    def recover_roll(self):
        return self.delivered_thrust and "roll" in self.switches

    @property
    def recover_powered(self):
        return self.delivered_thrust and "powered" in self.switches

    def binding(self):
        """Numerical policy fields for the service's complete configuration fingerprint."""
        return dict(
            configuration=self.configuration, reductions=list(self.switches),
            powered=dict(method=POWERED_RECOVERY_METHOD if self.recover_powered else "bounded-local-powered-v1",
                         direct_points=DIRECT_CHECK_LIMIT,
                         electrical_lookups=POWER_LOOKUP_LIMIT, local_iterations_per_solve=LOCAL_ITERATION_LIMIT,
                         total_local_iterations=TOTAL_LOCAL_ITERATION_LIMIT) if "powered" in self.switches else None,
            roll=dict(method=ROLL_RECOVERY_METHOD if self.recover_roll else "signed-parent-selection-v1",
                      command_band_deg=ROLL_COMMAND_BAND_DEG,
                      direct_points_per_setting=ROLL_CALL_LIMIT,
                      selection_scope=["speed", "sign", "pitch setting"]) if "roll" in self.switches else None,
            **({"direct_powered_method": DELIVERED_THRUST_METHOD} if self.delivered_thrust else {}),
        )

    def case_bounds(self, row, *, direct_recheck=False, alias=False):
        """Reserve the worst case until observations determine the eligible direct work."""
        if alias or row["dispatch_gap"] or row["phase"] == "static":
            return dict(native_points=0)
        if row["phase"] == "roll":
            return dict(native_points=ROLL_CALL_LIMIT,
                        estimate_possible="roll" in self.switches and not self.recover_roll and not direct_recheck)
        predicted = "powered" in self.switches and row["mode"] in POWERED_MODES and not direct_recheck
        limits = avl_case_limits(row, trim_limit=DIRECT_CHECK_LIMIT if predicted else MAX_TRIM_STATES)
        bounds = dict(native_points=sum(limits.values()))
        if row["phase"] == "cruise":
            bounds.update(limits)
        if predicted:
            bounds.update(electrical_lookups=POWER_LOOKUP_LIMIT, local_iterations_per_solve=LOCAL_ITERATION_LIMIT,
                          local_iterations=TOTAL_LOCAL_ITERATION_LIMIT)
        return bounds


def optional_policy(configuration):
    """Resolve a known experiment without admitting the public selector or starting work."""
    switches = _NAMES.get(configuration) if isinstance(configuration, str) else None
    if switches is None:
        raise ValueError(f"Unknown optional routine configuration {configuration!r}")
    return OptionalRoutinePolicy(configuration, switches)


def _optional_opening(roster, mission, vsm_ready, policy):
    opening = _opening(roster, mission, vsm_ready)
    if "powered" not in policy.switches:
        return opening
    rows = {row["id"]: row for row in roster}
    prerequisites = {row["id"]: row["seed"] for row in roster if row["mode"] == "full"}
    ordered = dict.fromkeys(prerequisites.get(key, key) for key in opening)
    return [key for key in ordered if key == VSM_CASE_ID or not rows[key]["dispatch_gap"]]


def plan_optional(direct, policy):
    """Project an optional execution policy from the same frozen direct declaration."""
    if policy != optional_policy(policy.configuration) or direct.preview["configuration"] != CONFIGURATION:
        raise ValueError("Expected a reviewed optional policy and a stock-direct plan")
    mission, roster = direct.mission, direct.roster
    preview = deepcopy(direct.preview)
    cases = {row["id"]: row for row in roster}
    diagnostics = [case for case in preview["cases"] if case["case_id"] not in cases]
    opening = _optional_opening(roster, mission, any(
        case["case_id"] == VSM_CASE_ID and not case["gap"] for case in diagnostics
    ), policy)
    aliases = _aliases(roster, opening)
    planned = _direct_cases(roster, aliases)
    estimates = []
    for case in planned:
        row = cases[case["case_id"]]
        bounds = policy.case_bounds(row, alias=bool(case["alias_of"]))
        recheck = policy.case_bounds(row, direct_recheck=True)
        points = bounds["native_points"]
        case["avl_limits"]["direct_points"] = bounds.get("direct_points", points)
        case.update(max_native_invocations=points, max_native_operating_points=points,
                    direct_recheck_native_limit=recheck["native_points"],
                    direct_recheck_depends_on=list(case["depends_on"]))
        if "local_iterations" in bounds:
            operation = "bounded local powered prediction with stock AVL direct verification"
            if policy.recover_powered:
                operation = "bounded local powered prediction with stock AVL verification and seedless direct recovery"
            case.update(operation=operation, method_bounds=bounds)
            if row["mode"] == "full":
                case["depends_on"].append(row["seed"])
        if (policy.delivered_thrust and not policy.recover_powered
                and row["mode"] in POWERED_MODES and not row["dispatch_gap"]):
            case.update(operation="stock AVL direct trim with delivered-thrust evidence")
        if policy.recover_roll and row["phase"] == "roll" and not row["dispatch_gap"]:
            case.update(operation="signed roll recovery with stock AVL direct checks", method_bounds=bounds)
        if bounds.get("estimate_possible"):
            case.update(operation="selective signed roll with stock AVL direct checks", method_bounds=bounds)
            estimates.append(case["case_id"])
    workers = preview["resources"]["workers"]
    memory_mib = preview["resources"]["memory_mib"]
    counts, work, resources = _counts(roster, planned, diagnostics, workers, memory_mib)
    work["powered_prediction"] = dict(
        direct_points=sum(case["avl_limits"]["direct_points"] for case in planned
                          if "local_iterations" in case.get("method_bounds", {})),
        electrical_lookups=sum(case.get("method_bounds", {}).get("electrical_lookups", 0) for case in planned),
        local_iterations=sum(case.get("method_bounds", {}).get("local_iterations", 0) for case in planned),
    ) if "powered" in policy.switches else None
    work["possible_roll_estimates"] = len(estimates)
    all_cases = [*planned, *diagnostics]
    preview.update(configuration=policy.configuration, policy=policy.binding(), resources=resources,
                   opening=[key for key in opening if key not in aliases], aliases=aliases, cases=all_cases,
                   counts=counts, work_bounds=work)
    preview["methods"].update(
        methods_used=sorted({case["operation"] for case in all_cases if not case["gap"]}),
        approximation_switches=list(policy.switches),
    )
    del preview["plan_fingerprint"]
    preview["plan_fingerprint"] = fingerprint(dict(mission=mission, preview=preview))
    return RoutinePlan(mission, roster, preview)


def optional_work_counts(records, work, bounds, policy):
    """Reconcile experimental estimates, local work and verification for settled cases."""
    powered = dict(cases=0, supported_cases=0, direct_checks=0, native_points=0,
                   electrical_lookups=0, local_iterations=0)
    roll = dict(direct_settings=0, estimate_only=0)
    if policy.recover_roll:
        roll.update(native_probed_settings=0, analytical_stops=0, unprobed_settings=0)
    for key in work:
        row = records[key]
        case_bounds = bounds[key]
        state, counts = row["state"], row["counts"]
        derivatives = 0
        for name in ("profile_baseline_points", "profile_signed_points"):
            value = counts.get(name, 0)
            if type(value) is not int or not 0 <= value <= case_bounds.get(name, 0):
                raise ValueError(f"Profile derivative work exceeded its saved allowance: {key}")
            derivatives += value
        direct_points = counts.get("operating_points", 0) - derivatives
        limit = case_bounds.get("direct_points", case_bounds["native_points"])
        if not 0 <= direct_points <= limit:
            raise ValueError(f"Direct work exceeded its saved allowance: {key}")
        if "local_iterations" in case_bounds:
            prediction = state.get("powered_prediction")
            if prediction is None:
                raise ValueError(f"Bounded powered case has no prediction ledger: {key}")
            values = dict(direct_checks=state["direct_evaluations"], native_points=direct_points,
                          electrical_lookups=prediction["power_lookups"], local_iterations=prediction["local_iterations"])
            if (any(type(value) is not int or value < 0 for value in values.values())
                    or values["direct_checks"] > limit
                    or values["native_points"] > values["direct_checks"]
                    or counts.get("direct_evaluations", values["direct_checks"] + derivatives)
                       != values["direct_checks"] + derivatives
                    or any(values[name] > case_bounds[name] for name in ("local_iterations", "electrical_lookups"))):
                raise ValueError(f"Powered prediction exceeded its saved allowance: {key}")
            powered["cases"] += 1
            powered["supported_cases"] += state["status"] == "supported"
            for name, value in values.items():
                powered[name] += value
        if "roll" in policy.switches and row["phase"] == "roll":
            if row["execution"] == "estimate-only":
                if (not case_bounds.get("estimate_possible") or counts.get("operating_points", 0)
                        or counts.get("process_starts", 0) or counts.get("direct_evaluations", 0)):
                    raise ValueError(f"Estimate-only roll case claims direct work or did not satisfy its recheck: {key}")
                roll["estimate_only"] += 1
            elif row["execution"] == "dispatched":
                roll["direct_settings"] += 1
                if policy.recover_roll:
                    interval = state.get("available_roll_range_deg")
                    if counts.get("process_starts", 0):
                        roll["native_probed_settings"] += 1
                    elif interval and interval[0] > interval[1]:
                        roll["analytical_stops"] += 1
                    else:
                        roll["unprobed_settings"] += 1
    output = {}
    if "powered" in policy.switches:
        output["powered_prediction"] = powered
    if "roll" in policy.switches:
        output["selective_roll"] = roll
    return output


class RollEstimateStream:
    """Track each provisional signed estimate and what superseded it."""

    def __init__(self, rows):
        self.rows = {row["id"]: row for row in rows}
        self.active = {}
        self.generation = {}
        self.finalized = set()

    def update(self, *, records, estimates, direct, common_deg, authority, at, emit):
        visible = {}
        for key, estimate in estimates.items():
            if key in self.finalized or estimate["status"] != "estimated" or self.rows[key]["dispatch_gap"]:
                continue
            row = self.rows[key]
            parent = records[row["parent"]]
            visible[key] = deepcopy(dict(
                case_id=key, sign=row["sign"], pitch_setting=row["edge"],
                role=row["condition"].get("role"), speed_m_s=row["condition"]["speed_m_s"],
                source_ids=[row["parent"]], source_sha256=parent["observation_hashes"]["full"],
                estimate=estimate, diagnostic_common_roll_deg=common_deg, authority_basis=authority,
                direct_candidate_reason=direct.get(key),
            ))
        for key in list(self.active):
            if visible.get(key) != self.active[key][1]:
                self.retract(key, reason="Signed roll estimate authorizing evidence or selection changed", at=at, emit=emit)
        for key, data in visible.items():
            if key not in self.active:
                generation = self.generation.get(key, 0) + 1
                self.generation[key] = generation
                observation_id = f"roll-estimate:{key}:{generation}"
                self.active[key] = observation_id, data
                emit(event="observation", observation_id=observation_id, observation_kind="signed-roll-estimate",
                     support="estimated", provisional=True, at=at, **deepcopy(data))

    def retract(self, key, *, reason, at, emit, finalize=False):
        if finalize:
            self.finalized.add(key)
        active = self.active.pop(key, None)
        if active is not None:
            emit(event="retraction", observation_id=active[0], at=at, reason=reason, case_id=key)

    def final_observation(self, key):
        self.finalized.add(key)
        active = self.active.pop(key, None)
        return active[0] if active is not None else None

    def retract_unfinished(self, *, at, emit):
        for key in list(self.active):
            self.retract(key, reason="Request stopped before the signed roll case was accounted for",
                         at=at, emit=emit, finalize=True)
