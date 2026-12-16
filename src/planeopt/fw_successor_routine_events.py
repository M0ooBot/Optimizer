"""Routine event envelope and reconciled accounting."""

from copy import deepcopy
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
    def __init__(self, started, callback):
        self.started = started
        self.callback = callback
        self.sequence = 0
        self.elapsed = 0.
        self.counters = dict.fromkeys(COUNTER_KEYS, 0)
        self.dispatched = set()
        self.accounted = set()
        self.started_attempts = {}
        self.reaped_attempts = set()
        self.observations = {}
        self.milestones = {}
        self.last = None
        self.work_started = False

    def emit(self, event, *, at=None, increments=None, **fields):
        self.elapsed = max(self.elapsed, (perf_counter() if at is None else at) - self.started)
        self.sequence += 1
        for counter, amount in (increments or {}).items():
            self.counters[counter] += amount
        message = {
            "schema": SCHEMA, "sequence": self.sequence, "event": event,
            "elapsed_s": self.elapsed, "counters": self.counters.copy(), **fields,
        }
        self.last = event
        if self.callback:
            self.callback(deepcopy(message))

    def account(self, case_id, support, *, at=None, **fields):
        if case_id not in self.accounted:
            self.accounted.add(case_id)
            self.emit("case_accounted", at=at, increments={"logical_cases_accounted": 1},
                      case_id=case_id, support=support, **fields)

    def observe(self, *, observation_id, milestone, source_ids, provisional, at=None, **fields):
        if milestone not in MILESTONES or observation_id in self.observations:
            return
        self.observations[observation_id] = milestone
        self.emit("observation", at=at, increments={"estimates_published": 1}
                  if fields.get("support") == "estimated" else None,
                  observation_id=observation_id, milestone=milestone, source_ids=source_ids,
                  provisional=provisional, **fields)
        self.milestones.setdefault(milestone + "_s", self.elapsed)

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
            source = row.get("source_id") or row.get("shared_from") or row.get("source")
            self.emit(event, at=at, increments={"native_reuses": 1},
                      **{**row, "case_id": case, "source_id": source, "work_id": row.get("work_id") or source})
        elif event == "observation":
            milestone = row.pop("milestone", None)
            source_ids = row.pop("source_ids", None) or ([case] if case else [])
            provisional = row.pop("provisional", milestone == "provisional_cg")
            observation_id = row.pop("observation_id", None) or milestone
            self.observe(observation_id=observation_id, milestone=milestone,
                         source_ids=source_ids, provisional=provisional, at=at, **row)
        elif event == "retraction" and row.get("observation_id") in self.observations:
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
            self.started_attempts[attempt_id] = row
            self.emit("native_started", at=at, increments={
                "native_processes_started": 1, "native_operating_points_attempted": points,
                "native_retries_started": int(bool(row.get("retry_of"))),
            }, **{**row, "case_id": case})
        elif attempt_id in self.started_attempts and attempt_id not in self.reaped_attempts:
            self.reaped_attempts.add(attempt_id)
            returned = row.get("point_returned", row.get("status") == "returned")
            status = "returned" if returned else "no_point"
            self.emit("native_finished", at=at, increments={
                "native_processes_reaped": 1, "native_operating_points_completed": points if returned else 0,
            }, **{**row, "status": status})
