"""Exercise study-only progressive scheduling and publication with archived B19 rows."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tarfile
from threading import Thread
from time import monotonic, sleep


ARCHIVE = Path("docs/studies/fw3-issue-28/baseline/b19-frozen.tar.gz")
ARCHIVE_SHA = "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8"
RESULT_SHA = "58bdb380b625710ab1c8cafdb26c8849f0c7880b3cabbd35570e71d1e0df9a97"
SCENARIOS = (
    "cruise-first", "guard-first", "guard-failure", "high-mass-failure", "retry",
    "retry-exhausted", "memory-limited", "refinement-limit", "orderly-stop", "cancel",
    "worker-crash", "stale-input", "cleanup-failure",
)
FORBIDDEN = {"cancel", "worker-crash", "stale-input", "cleanup-failure"}
MAX_STATES_CASE = 16
MAX_STATES_REQUEST = 64
MAX_ATTEMPTS_STATE = 2
MAX_ATTEMPTS_CASE = 32
MAX_ATTEMPTS_REQUEST = 128
MAX_REFINEMENTS = 4
MAX_WORKERS = 2


def encode(obj) -> str:
    return json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def fresh(path: Path, obj) -> None:
    with path.open("x", encoding="utf-8") as out:
        out.write(encode(obj) + "\n")


def read(path: Path):
    return json.loads(path.read_bytes())


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


def emit(event, **fields) -> None:
    print(encode({"event": event, "server_s": monotonic(),
                  "server_utc": datetime.now(timezone.utc).isoformat(), **fields}), flush=True)


def get_rows(archive: Path) -> dict:
    require(digest(archive.read_bytes()) == ARCHIVE_SHA, "archive hash mismatch")
    with tarfile.open(archive) as source:
        raw = source.extractfile("result.json").read()
    require(digest(raw) == RESULT_SHA, "result hash mismatch")
    saved = json.loads(raw)
    evidence = {row["id"]: row["evidence"] for row in saved["categories"]}

    def select(category, predicate):
        row = next(row for row in evidence[category] if predicate(row))
        return {field: row[field] for field in (
            "case_id", "method", "condition", "row", "outcome", "source_run_id", "task_ids"
        )}

    def cruise(mode):
        return select("pitch_trim", lambda row: row["condition"]["phase"] == "cruise"
                      and row["condition"]["power_mode"] == mode)

    return {
        "source_run_id": saved["run_id"], "source_result_sha256": RESULT_SHA,
        "source_archive_sha256": ARCHIVE_SHA, "source_snapshot_hashes": saved["snapshot_hashes"],
        "geometry": select("geometry_mass", lambda row: row["criterion"] == "installed_geometry_mass"),
        "stall.expected": select("stall", lambda row: row["criterion"] == "stall_speed"
                                 and row["case_id"] == "warm/expected"),
        "cruise.off": cruise("off"), "cruise.on": cruise("on"),
        "grid": select("cg", lambda row: row["criterion"] == "cg_grid"),
    }


class Budget:
    def __init__(self):
        self.attempts = Counter()
        self.case_attempts = Counter()
        self.states = set()
        self.case_states = Counter()

    def reserve(self, case, state):
        key = case, state
        if self.attempts[key] >= MAX_ATTEMPTS_STATE:
            return "state_attempt_limit"
        if self.case_attempts[case] >= MAX_ATTEMPTS_CASE:
            return "case_attempt_limit"
        if self.attempts.total() >= MAX_ATTEMPTS_REQUEST:
            return "request_attempt_limit"
        if key not in self.states:
            if self.case_states[case] >= MAX_STATES_CASE:
                return "case_state_limit"
            if len(self.states) >= MAX_STATES_REQUEST:
                return "request_state_limit"
            self.states.add(key)
            self.case_states[case] += 1
        self.attempts[key] += 1
        self.case_attempts[case] += 1
        return None

    def report(self):
        return {"states": len(self.states), "attempts": self.attempts.total(),
                "case_attempts": dict(self.case_attempts), "case_states": dict(self.case_states),
                "cg_splits": 0, "equilibrium_iterations": 0}


def work(directory: Path, task: str, attempt: int, seconds: float, fault: str, output: Path):
    sleep(seconds)
    if fault == "crash":
        os._exit(23)
    raw = (directory / "snapshot.json").read_bytes()
    binding = digest(raw)
    snapshot = json.loads(raw)
    response = {"task_id": task, "attempt": attempt, "binding": binding}
    if fault in {"numeric", "unsupported", "refine"}:
        response["status"] = fault
    elif task not in snapshot:
        response["status"] = "not_archived"
    else:
        response.update(status="completed", evidence=snapshot[task])
    fresh(output, response)


class Server:
    def __init__(self, case: str, directory: Path):
        self.case = case
        self.directory = directory
        self.snapshot = directory / "snapshot.json"
        self.binding = digest(self.snapshot.read_bytes())
        self.request_id = digest(encode([case, self.binding]).encode())[:20]
        self.scratch = directory / "workers"
        self.scratch.mkdir()
        self.pending = ["stall.expected", "cruise.off", "geometry", "stall.high"]
        if case in {"orderly-stop", "cancel", "worker-crash"}:
            self.pending[1:3] = ["geometry", "cruise.off"]
        if case == "refinement-limit":
            self.pending.append("refine.0")
        self.budget = Budget()
        self.memory = 2 if case == "memory-limited" else 3
        self.memory_wait = set()
        self.active = {}
        self.outcomes = {}
        self.shared = False
        self.provisional = False
        self.refinements = 0
        self.stop = False
        self.block_publication = None
        self.ran_pids = set()

    def settings(self, task, attempt):
        if task == "stall.expected":
            seconds = 0.02 if self.case == "guard-first" else 0.45
            return seconds, "unsupported" if self.case == "guard-failure" else ""
        if task == "stall.high":
            return 0.01, "numeric" if self.case == "high-mass-failure" else ""
        if task == "cruise.off":
            if self.case == "worker-crash":
                return 0.03, "crash"
            if self.case == "retry-exhausted" or (self.case == "retry" and attempt == 1):
                return 0.02, "numeric"
            return (0.35 if self.case == "guard-first" else 0.02), ""
        return 0.02, "refine" if task.startswith("refine.") else ""

    def dispatch(self):
        for task in list(self.pending):
            if len(self.active) >= MAX_WORKERS:
                break
            reservation = 2 if task == "cruise.off" else 1
            used = sum(job["reservation"] for job in self.active.values())
            if used + reservation > self.memory:
                if task not in self.memory_wait:
                    emit("memory_wait", task_id=task, used=used, requested=reservation,
                         capacity=self.memory, running=len(self.active))
                    self.memory_wait.add(task)
                continue
            case = "refinement" if task.startswith("refine.") else task
            refusal = self.budget.reserve(case, task)
            self.pending.remove(task)
            if refusal:
                self.outcomes[task] = {"status": refusal}
                emit("budget_stop", task_id=task, reason=refusal)
                continue
            attempt = self.budget.attempts[case, task]
            duration, fault = self.settings(task, attempt)
            path = self.scratch / f"{task}-{attempt}.json"
            process = subprocess.Popen(
                [sys.executable, __file__, "--worker", str(self.directory), task, str(attempt),
                 str(duration), fault, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            self.ran_pids.add(process.pid)
            self.active[task] = {"process": process, "reservation": reservation, "path": path, "attempt": attempt}
            emit("dispatch", task_id=task, attempt=attempt, pid=process.pid, reserved=used + reservation,
                 capacity=self.memory, request_id=self.request_id, input_identity=self.binding)

    def cruise_guard(self):
        sample = self.outcomes.get("stall.expected", {})
        if sample.get("status") != "completed":
            return False
        stall = sample["evidence"]["row"]["value"]
        cruise_speed = self.outcomes["cruise.off"]["evidence"]["condition"]["speed_ms"]
        return 0 < stall < cruise_speed

    def share_prerequisite(self):
        if self.shared or "cruise.off" not in self.outcomes or "stall.expected" not in self.outcomes:
            return
        self.shared = True
        completed = self.outcomes["cruise.off"]["status"] == "completed"
        admitted = completed and self.cruise_guard()
        if self.provisional:
            emit("correction", task_id="cruise.off", status="guarded" if admitted else "superseded",
                 request_id=self.request_id, input_identity=self.binding, depends_on="stall.expected")
        if admitted and not self.stop:
            for task in ("cruise.on", "grid"):
                emit("shared_prerequisite", task_id=task, predecessor="cruise.off")
                self.pending.append(task)
        elif not admitted:
            for task in ("cruise.on", "grid"):
                self.outcomes[task] = {"status": "unresolved_dependency"}

    def finished(self, task, job, code):
        process = job["process"]
        process.wait()
        emit("worker_exit", task_id=task, pid=process.pid, attempt=job["attempt"], returncode=code)
        if code != 0 or not job["path"].is_file():
            self.outcomes[task] = {"status": "worker_crash", "exit_code": code}
            self.block_publication = "worker_crash"
            self.stop = True
            return
        response = read(job["path"])
        require(response["task_id"] == task and response["attempt"] == job["attempt"]
                and response["binding"] == self.binding, "worker output identity mismatch")
        status = response["status"]
        if status == "numeric" and task == "cruise.off" and job["attempt"] < MAX_ATTEMPTS_STATE and not self.stop:
            emit("retry", task_id=task, failed_attempt=job["attempt"], reason="transient numerical failure")
            self.pending.insert(0, task)
            return
        if status == "refine" and self.refinements < MAX_REFINEMENTS and not self.stop:
            self.refinements += 1
            self.pending.append(f"refine.{self.refinements}")
            emit("refinement", task_id=task, new_state=f"refine.{self.refinements}", step=self.refinements)
        elif status == "refine":
            response["status"] = "refinement_limit"
            emit("budget_stop", task_id=task, reason="refinement_limit")
        if status == "numeric":
            response["status"] = "retry_exhausted" if task == "cruise.off" else "numerical_gap"
        self.outcomes[task] = {key: value for key, value in response.items()
                               if key in ("status", "evidence")}
        if status == "completed":
            label = "observed"
            if task == "cruise.off":
                if "stall.expected" not in self.outcomes:
                    label = "provisional"
                    self.provisional = True
                else:
                    label = "guarded" if self.cruise_guard() else "superseded"
            emit("observation", task_id=task, status=label, evidence=response["evidence"],
                 request_id=self.request_id, input_identity=self.binding)
        else:
            emit("gap", task_id=task, status=self.outcomes[task]["status"])
        if task == "geometry" and self.case in {"orderly-stop", "cancel"}:
            emit("await_client_command", task_id=task, active=list(self.active), pending=list(self.pending))
            command = sys.stdin.readline().strip()
            require(command == ("stop" if self.case == "orderly-stop" else "cancel"),
                    "expected a matching real client command")
            emit("client_command_applied", command=command)
            self.stop = True
            if command == "cancel":
                self.block_publication = "cancelled"

    def run(self):
        emit("accepted", case=self.case, request_id=self.request_id, input_identity=self.binding)
        while self.active or (self.pending and not self.stop):
            if not self.stop:
                self.dispatch()
            if self.block_publication:
                break
            for task, job in list(self.active.items()):
                code = job["process"].poll()
                if code is not None:
                    del self.active[task]
                    self.finished(task, job, code)
                    self.share_prerequisite()
                if self.block_publication:
                    break
            sleep(0.005)

    def cleanup(self):
        for task, job in self.active.items():
            process = job["process"]
            if process.poll() is None:
                process.terminate()
            code = process.wait(timeout=5)
            emit("worker_exit", task_id=task, pid=process.pid, attempt=job["attempt"],
                 returncode=code, interrupted=True)
        self.active.clear()
        for path in self.scratch.glob("*.json"):
            path.unlink()
        if self.case == "cleanup-failure":
            bad = self.scratch / "unexpected-directory"
            bad.mkdir()
            try:
                bad.unlink()
            except OSError as error:
                self.block_publication = "cleanup_failed"
                emit("cleanup_failed", error=type(error).__name__)
                return
        self.scratch.rmdir()
        emit("cleanup_complete", reaped_pids=sorted(self.ran_pids))

    def final(self):
        decision = self.block_publication
        temporary = self.directory / "result.tmp"
        if decision is None:
            observations = dict(self.outcomes)
            if observations.get("cruise.off", {}).get("status") == "completed" and not self.cruise_guard():
                observations["cruise.off"] = {"status": "unresolved_guard"}
            for task in self.pending:
                observations[task] = {"status": "stopped_before_dispatch"}
            partial = self.stop
            record = {
                "record_kind": "study_fault_replay", "input_identity": self.binding,
                "work_complete": not partial, "eligible_for_verification": False,
                "day_stall_coverage_complete": False, "w9": "open",
                "observations": dict(sorted(observations.items())),
            }
            fresh(temporary, record)
            if self.case == "stale-input":
                with self.snapshot.open("ab") as snapshot:
                    snapshot.write(b"\n")
            same_binding = digest(self.snapshot.read_bytes()) == self.binding
            emit("binding_rechecked", matches=same_binding)
            if same_binding:
                os.replace(temporary, self.directory / "result.json")
                decision = "partial_saved" if partial else "saved"
                emit("published", status=decision, coverage_complete=False)
            else:
                temporary.unlink()
                decision = "stale_input"
        emit("final", status=decision, attempts=self.budget.report(), refinements=self.refinements,
             automatic_investigations=0, request_id=self.request_id)


def serve(case: str, directory: Path):
    server = Server(case, directory)
    try:
        server.run()
    finally:
        server.cleanup()
    server.final()


def collect(case: str, directory: Path, source: dict):
    directory.mkdir()
    fresh(directory / "snapshot.json", source)
    messages = queue.Queue()
    start = monotonic()
    with (directory / "server.stderr").open("x", encoding="utf-8") as errors:
        with subprocess.Popen([sys.executable, __file__, "--server", case, str(directory)],
                              stdout=subprocess.PIPE, stdin=subprocess.PIPE, stderr=errors,
                              encoding="utf-8", text=True) as server:
            def receive():
                for line in server.stdout:
                    messages.put((monotonic(), datetime.now(timezone.utc).isoformat(), line))
                messages.put(None)

            thread = Thread(target=receive, daemon=True)
            thread.start()
            with (directory / "events.jsonl").open("x", encoding="utf-8") as out:
                print(encode({"event": "client_submit", "client_elapsed_s": 0}), file=out)
                try:
                    for item in iter(lambda: messages.get(timeout=10), None):
                        timestamp, received_utc, line = item
                        event = json.loads(line)
                        event.update(client_elapsed_s=timestamp - start, client_s=timestamp,
                                     client_utc=received_utc)
                        print(encode(event), file=out)
                        if event["event"] == "await_client_command":
                            command = "stop" if case == "orderly-stop" else "cancel"
                            print(encode({"event": "client_sent_command", "command": command,
                                          "client_s": monotonic()}), file=out)
                            server.stdin.write(command + "\n")
                            server.stdin.flush()
                except (ValueError, queue.Empty):
                    server.kill()
                    raise
            require(server.wait(timeout=5) == 0, f"{case} server failed")
            thread.join(timeout=5)


def audit(case: str, directory: Path) -> dict:
    events = [json.loads(line) for line in (directory / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    kinds = [event["event"] for event in events]
    final = events[-1]
    require(final["event"] == "final" and final["automatic_investigations"] == 0, case)
    dispatched = [event for event in events if event["event"] == "dispatch"]
    exited = [event for event in events if event["event"] == "worker_exit"]
    require(Counter(item["pid"] for item in dispatched) == Counter(item["pid"] for item in exited),
            "worker lifecycle ledger does not close")
    counts = Counter(event["task_id"] for event in dispatched)
    require(all(event["reserved"] <= event["capacity"] for event in dispatched), case)
    require(all(count <= MAX_ATTEMPTS_STATE for count in counts.values()), case)
    task_roster = {"stall.expected", "stall.high", "geometry", "cruise.off", "cruise.on", "grid",
                   *[f"refine.{step}" for step in range(MAX_REFINEMENTS + 1)]}
    require(set(counts) <= task_roster, "unrequested work was dispatched")
    require(final["attempts"]["attempts"] == len(dispatched)
            and final["attempts"]["states"] == len(counts), case)
    saved_path = directory / "result.json"
    require(saved_path.exists() == (case not in FORBIDDEN) and not (directory / "result.tmp").exists(), case)
    saved = read(saved_path) if saved_path.exists() else None
    if saved:
        require(kinds.index("cleanup_complete") < kinds.index("binding_rechecked") <
                kinds.index("published") < kinds.index("final"), case)
        require(not saved["eligible_for_verification"] and saved["w9"] == "open", case)
    else:
        require("published" not in kinds, case)
    observations = [event for event in events if event["event"] == "observation" and event["task_id"] != "geometry"]
    corrections = [event for event in events if event["event"] == "correction"]
    if case in {"cruise-first", "guard-first"}:
        first = observations[0]
        require(first["task_id"] == ("cruise.off" if case == "cruise-first" else "stall.expected"), case)
        require([item["status"] for item in corrections] == (["guarded"] if case == "cruise-first" else []), case)
        require(counts["cruise.off"] == 1 and kinds.count("shared_prerequisite") == 2, case)
    if case == "guard-failure":
        require([item["status"] for item in corrections] == ["superseded"]
                and saved["observations"]["cruise.off"] == {"status": "unresolved_guard"}
                and "cruise.on" not in counts and "grid" not in counts
                and saved["observations"]["geometry"]["status"] == "completed", case)
    if case == "high-mass-failure":
        stall = saved["observations"]["stall.expected"]["evidence"]["row"]
        require(stall["value"] > stall["limit"] and stall["status"] == "fail"
                and saved["observations"]["stall.high"] == {"status": "numerical_gap"}
                and not saved["day_stall_coverage_complete"]
                and saved["observations"]["cruise.off"]["status"] == "completed", case)
    if case in {"retry", "retry-exhausted"}:
        status = "completed" if case == "retry" else "retry_exhausted"
        require(counts["cruise.off"] == 2 and kinds.count("retry") == 1
                and saved["observations"]["cruise.off"]["status"] == status
                and saved["observations"]["geometry"]["status"] == "completed", case)
    if case == "memory-limited":
        require(any(event["event"] == "memory_wait" and event["running"] < MAX_WORKERS for event in events)
                and counts["cruise.off"] == 1, case)
    if case == "refinement-limit":
        require(final["refinements"] == MAX_REFINEMENTS and counts["refine.4"] == 1
                and saved["observations"]["refine.4"]["status"] == "refinement_limit"
                and saved["observations"]["geometry"]["status"] == "completed", case)
    if case in {"orderly-stop", "cancel"}:
        requested = next(event for event in events if event["event"] == "await_client_command")
        sent = next(event for event in events if event["event"] == "client_sent_command")
        applied = next(i for i, event in enumerate(events) if event["event"] == "client_command_applied")
        require("stall.expected" in requested["active"] and
                not any(event["event"] == "dispatch" for event in events[applied:]), case)
        require(sent["command"] == ("stop" if case == "orderly-stop" else "cancel"), case)
    if case == "orderly-stop":
        require(final["status"] == "partial_saved" and not saved["work_complete"]
                and saved["observations"]["geometry"]["status"] == "completed"
                and saved["observations"]["stall.expected"]["status"] == "completed", case)
    if case == "cancel":
        require(final["status"] == "cancelled" and any(event.get("interrupted") for event in exited), case)
    if case == "worker-crash":
        require(final["status"] == "worker_crash" and any(event["returncode"] == 23 for event in exited), case)
    if case == "stale-input":
        require(final["status"] == "stale_input" and any(event["event"] == "binding_rechecked"
                                                       and not event["matches"] for event in events), case)
    if case == "cleanup-failure":
        require(final["status"] == "cleanup_failed" and "cleanup_failed" in kinds, case)
    return {
        "status": final["status"], "saved_result": bool(saved),
        "saved_result_sha256": digest(saved_path.read_bytes()) if saved else None,
        "counts": final["attempts"], "refinements": final["refinements"], "memory_waits": kinds.count("memory_wait"),
        "first_aero_client_s": observations[0]["client_elapsed_s"] if observations else None,
        "correction_client_s": corrections[0]["client_elapsed_s"] if corrections else None,
        "final_client_s": final["client_elapsed_s"],
    }


def suite(archive: Path, output: Path):
    output.mkdir()
    source = get_rows(archive)
    summaries = {}
    for case in SCENARIOS:
        collect(case, output / case, source)
        summaries[case] = audit(case, output / case)
    require(summaries["cruise-first"]["saved_result_sha256"] == summaries["guard-first"]["saved_result_sha256"],
            "different completion order changed saved evidence bytes")
    fresh(output / "summary.json", summaries)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        _, _, directory, task, attempt, duration, fault, output = sys.argv
        work(Path(directory), task, int(attempt), float(duration), fault, Path(output))
    elif sys.argv[1:2] == ["--server"]:
        _, _, case, directory = sys.argv
        serve(case, Path(directory))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--archive", type=Path, default=ARCHIVE)
        parser.add_argument("--output", type=Path, required=True)
        args = parser.parse_args()
        suite(args.archive, args.output.resolve())
