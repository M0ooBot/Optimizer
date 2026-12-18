"""Routine event envelope and reconciled accounting."""

from copy import deepcopy
import re
from time import perf_counter


SCHEMA = "fw-routine-event-v1"
COUNTER_KEYS = (
    "logical_cases_planned", "logical_cases_dispatched", "logical_cases_accounted",
    "native_processes_started", "native_processes_reaped",
    "native_operating_points_attempted", "native_operating_points_completed",
    "native_retries_started", "native_reuses", "estimates_published",
)
MILESTONES = {"geometry", "aerodynamic", "launch", "low_speed", "provisional_cg", "complete_cg"}


class RoutineEvents:
    def __init__(self, started, callback, *, experiment_configuration=None, estimate_stream=False):
        self.started = started
        self.callback = callback
        self.sequence = 0
        self.elapsed = 0.
        self.counters = dict.fromkeys(COUNTER_KEYS, 0)
        self.dispatched = set()
        self.accounted = set()
        self.case_receipts = {}
        self.returned_sources = {}
        self.alias_sources = {}
        self.planned = {}
        self.provisional_cg = None
        self.scoped = False
        self.started_attempts = {}
        self.reaped_attempts = set()
        self.observations = {}
        self.milestones = {}
        self.last = None
        self.work_started = False
        self.experiment_configuration = experiment_configuration
        self.estimate_stream = estimate_stream
        self.active_estimates = {}
        self.estimate_source_digests = {}
        self.estimate_ids = set()

    def emit(self, event, *, at=None, increments=None, **fields):
        self.elapsed = perf_counter() - self.started
        if at is not None:
            fields["occurred_elapsed_s"] = at - self.started
        self.sequence += 1
        for counter, amount in (increments or {}).items():
            self.counters[counter] += amount
        message = {
            "schema": SCHEMA, "sequence": self.sequence, "event": event,
            "elapsed_s": self.elapsed, "counters": self.counters.copy(), **fields,
        }
        if self.experiment_configuration is not None:
            message["configuration"] = self.experiment_configuration
        self.last = event
        if self.callback:
            self.callback(deepcopy(message))

    def account(self, case_id, support, *, at=None, **fields):
        if case_id not in self.accounted:
            self.accounted.add(case_id)
            planned = self.planned.get(case_id, {})
            support = planned.get("support", support)
            reason = fields.pop("reason_code", None) or planned.get("reason_code")
            if reason is None and support in ("unresolved", "missing", "excluded"):
                reason = f"case_{support}"
            alias = self.alias_sources.get(case_id)
            sources = fields.pop("source_ids", None)
            if sources is None:
                sources = [alias] if alias else self.returned_sources.get(case_id, [])
            placement = fields.pop("estimate_observation_id", None)
            estimate_increment = int(support == "estimated")
            receipt = {"support": support, "source_ids": sources}
            if self.estimate_stream and support == "estimated":
                estimate = self.active_estimates.pop(placement, None)
                if estimate is None or estimate["case_id"] != case_id:
                    raise RuntimeError(f"Estimated case has no live bound observation: {case_id}")
                receipt.update(source_ids=estimate["source_ids"], estimate_observation_id=placement)
                estimate_increment = 0
            elif placement is not None:
                raise RuntimeError(f"Unexpected estimate observation on settled case: {case_id}")
            if reason is not None:
                receipt["reason_code"] = reason
            self.case_receipts[case_id] = receipt
            self.emit("case_accounted", at=at, increments={"logical_cases_accounted": 1,
                                                          "estimates_published": estimate_increment},
                      case_id=case_id, **receipt, **fields)

    def observe(self, *, observation_id, milestone, source_ids, provisional, at=None, **fields):
        if milestone not in MILESTONES or observation_id in self.observations:
            return
        self.observations[observation_id] = milestone
        if milestone == "provisional_cg":
            self.provisional_cg = observation_id
        if milestone == "complete_cg" and self.provisional_cg is not None:
            self.emit("retraction", at=at, observation_id=self.provisional_cg, replacement_id=observation_id,
                      reason="Complete direct CG and cruise stability superseded the provisional view")
            self.provisional_cg = None
        self.emit("observation", at=at,
                  observation_id=observation_id, milestone=milestone, source_ids=source_ids,
                  provisional=provisional, **fields)
        self.milestones.setdefault(milestone + "_s", self.elapsed)

    def _observe_estimate(self, row, at):
        observation_id, case_id = row.get("observation_id"), row.get("case_id")
        source_ids, source_digest = row.get("source_ids"), row.get("source_sha256")
        planned = self.planned.get(case_id, {})
        dependencies = planned.get("depends_on", ())
        condition = planned.get("condition", {})
        target, sign = condition.get("signed_helix_target"), row.get("sign")
        if (not self.estimate_stream or self.scoped or row.get("provisional") is not True
                or row.get("support") != "estimated" or "milestone" in row
                or not isinstance(observation_id, str) or not observation_id or observation_id in self.estimate_ids
                or planned.get("category") != "roll" or case_id in self.accounted
                or any(active["case_id"] == case_id for active in self.active_estimates.values())
                or not isinstance(source_ids, list) or len(source_ids) != 1
                or not dependencies or source_ids[0] != dependencies[0] or source_ids[0] not in self.accounted
                or any(row.get(key) != condition.get(key) for key in ("role", "pitch_setting", "speed_m_s"))
                or type(sign) is not int or sign not in (-1, 1)
                or type(target) not in (float, int) or not 0 < abs(target) < float("inf")
                or (target > 0) != (sign > 0)
                or source_digest is None or source_digest != self.estimate_source_digests.get(source_ids[0])):
            raise RuntimeError(f"Invalid or unbound provisional signed roll estimate: {case_id}")
        self.estimate_ids.add(observation_id)
        self.active_estimates[observation_id] = {"case_id": case_id, "source_ids": list(source_ids)}
        self.emit("observation", at=at, increments={"estimates_published": 1}, **row)

    def runtime(self, value):
        row = dict(value)
        event = row.pop("event")
        at = row.pop("at", None)
        case = row.get("case_id") or row.get("id") or row.get("job_id")
        if event == "case_dispatched" and case not in self.dispatched:
            self.dispatched.add(case)
            self.emit(event, at=at, increments={"logical_cases_dispatched": 1},
                      **{**row, "case_id": case})
        elif event == "case_accounted":
            digest = row.pop("observation_sha256", None)
            if digest is not None:
                if (not self.estimate_stream or self.scoped or case in self.accounted
                        or self.planned.get(case, {}).get("category") != "launch"
                        or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)):
                    raise RuntimeError(f"Invalid signed roll source evidence: {case}")
                self.estimate_source_digests[case] = digest
            support = row.pop("support", None)
            status = row.get("status")
            execution = row.get("execution")
            if support not in {"direct", "estimated", "marginal", "unresolved", "excluded", "missing"}:
                support = ("excluded" if execution == "declared-gap" else "estimated" if execution == "estimate-only"
                           else "direct" if status in ("supported", "compared") else "unresolved")
            row.pop("case_id", None)
            self.account(case, support, at=at, **row)
        elif event in ("native_started", "native_finished", "avl_start", "avl_reaped"):
            self._native(event, row, at, case)
        elif event == "native_reused":
            source_case = row.get("source_id") or row.get("shared_from") or row.get("source")
            sources = self.returned_sources.get(source_case, [])
            # Signed cruise cases run after trim. A grid alias shares the trim, never the final sign.
            if (point := row.get("source_operating_point")) is not None:
                sources = [key for key in sources if self.started_attempts[key].get("operating_point") == point]
            if sources:
                source = sources[-1]
                self.alias_sources[case] = source
                self.emit(event, at=at, increments={"native_reuses": 1},
                          **{**row, "case_id": case, "source_id": source, "source_case_id": source_case,
                             "work_id": self.started_attempts[source]["work_id"]})
        elif event == "observation":
            if row.get("observation_kind") == "signed-roll-estimate":
                self._observe_estimate(row, at)
                return
            milestone = row.pop("milestone", None)
            if self.scoped and milestone in ("provisional_cg", "complete_cg"):
                return
            source_ids = row.pop("source_ids", None) or ([case] if case else [])
            provisional = row.pop("provisional", milestone == "provisional_cg")
            observation_id = row.pop("observation_id", None) or milestone
            self.observe(observation_id=observation_id, milestone=milestone,
                         source_ids=source_ids, provisional=provisional, at=at, **row)
        elif event == "retraction":
            observation_id = row.get("observation_id")
            if observation_id in self.estimate_ids:
                estimate = self.active_estimates.pop(observation_id, None)
                if estimate is None or estimate["case_id"] != case or not row.get("reason"):
                    raise RuntimeError(f"Invalid signed roll estimate retraction: {observation_id}")
                self.emit(event, at=at, **row)
            elif observation_id in self.observations:
                self.emit(event, at=at, **row)

    def _native(self, event, row, at, case):
        method = row.get("method", "AVL")
        attempt_id = row.get("attempt_id") or f"{method}-{row.get('pid')}-{row.get('start_ticks', '')}"
        work_id = row.get("work_id") or attempt_id
        row.update(method=method, attempt_id=attempt_id, work_id=work_id)
        points = row.get("operating_points", 1)
        if event in ("native_started", "avl_start"):
            if attempt_id in self.started_attempts:
                raise RuntimeError(f"Duplicate routine native start {attempt_id}")
            self.started_attempts[attempt_id] = {**row, "case_id": case}
            self.emit("native_started", at=at, increments={
                "native_processes_started": 1, "native_operating_points_attempted": points,
                "native_retries_started": int(bool(row.get("retry_of"))),
            }, **{**row, "case_id": case})
        else:
            started = self.started_attempts.get(attempt_id)
            if (started is None or attempt_id in self.reaped_attempts
                    or started["method"] != method or started["work_id"] != work_id):
                raise RuntimeError(f"Unexpected routine native cleanup {attempt_id}")
            self.reaped_attempts.add(attempt_id)
            returned = row.get("point_returned", row.get("status") == "returned")
            status = "returned" if returned else row.get("status", "no_point")
            completed = row.get("operating_points_completed", points if returned else 0)
            if completed:
                self.returned_sources.setdefault(started["case_id"], []).append(attempt_id)
            self.emit("native_finished", at=at, increments={
                "native_processes_reaped": 1, "native_operating_points_completed": completed,
            }, **{**row, "status": status})
