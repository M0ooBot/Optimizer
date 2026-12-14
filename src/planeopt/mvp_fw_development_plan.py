"""The request-local dependency graph for flying-wing development work."""

from collections import defaultdict
from dataclasses import dataclass, field
from time import perf_counter

from .mvp_runtime import FOREGROUND, TaskResult, WorkDeadlineExceeded


@dataclass(frozen=True)
class Job:
    function: object
    value: object
    memory: int
    shared: object = None
    priority: int = FOREGROUND
    signature: object = None


@dataclass
class Task:
    id: str
    prepare: object = None
    dependencies: dict = field(default_factory=dict)
    external: object = None
    required_by: set = field(default_factory=set)


def skipped(reason):
    return TaskResult("skipped", reason=reason)


def unavailable(result):
    if result.error is not None:
        return str(result.error)
    if result.reason is not None:
        return result.reason
    if result.status == "interrupted":
        return "Interrupted at the request work cutoff"
    if result.status == "unstarted":
        return "Unstarted at the request work cutoff"
    return "Required evidence is unavailable"


class DevelopmentGraph:
    def __init__(self, runtime):
        self.runtime = runtime
        self.start = perf_counter()
        self.tasks = {}
        self.results = {}
        self.aliases = {}
        self.signatures = {}
        self.submitted = {}
        self.finished = {}
        self.pending = set()

    def add(self, task_id, prepare=None, dependencies=None, *, external=None):
        self.tasks.setdefault(task_id, Task(task_id, prepare, dependencies or {}, external))
        return task_id

    def require(self, task_id, reason):
        task = self.tasks[task_id]
        if reason in task.required_by:
            return
        task.required_by.add(reason)
        for dependency in task.dependencies:
            self.require(dependency, reason)

    def _settled(self, task_id, result):
        self.results[task_id] = result
        self.finished[task_id] = perf_counter()

    def _expired(self):
        return self.runtime.deadline is not None and self.runtime.deadline.expired()

    def _dispatch(self, grouped):
        for items in grouped.values():
            self.runtime.check()
            if self._expired():
                for key, _ in items:
                    self._settled(key, TaskResult("unstarted"))
                continue
            job = items[0][1]
            options = dict(worker_memory_bytes=job.memory, priority=job.priority)
            if job.shared is not None:
                options["shared"] = job.shared
            ids = self.runtime.submit_tasks(job.function, [(key, item.value) for key, item in items], **options)
            for key in ids:
                self.pending.add(key)
                self.submitted[key] = perf_counter()

    def _queue_ready(self):
        grouped = defaultdict(list)
        for task in tuple(self.tasks.values()):
            key = task.id
            if key in self.results or key in self.pending:
                continue
            if key in self.aliases:
                canonical = self.aliases[key]
                if canonical in self.results:
                    self.runtime.hit("development_identical_task")
                    self._settled(key, self.results[canonical])
                continue
            self.runtime.check()
            if self._expired():
                self._settled(key, TaskResult("unstarted"))
                continue
            if not all(dep in self.results for dep in task.dependencies):
                continue
            if task.external is not None:
                ids = task.external()
                if ids != (key,):
                    raise RuntimeError(f"Expected external task {key!r}, got {ids!r}")
                self.pending.add(key)
                self.submitted[key] = perf_counter()
                continue
            try:
                value = task.prepare()
            except WorkDeadlineExceeded:
                self._settled(key, TaskResult("interrupted"))
                continue
            if self._expired():
                state = "unstarted" if isinstance(value, Job) else "interrupted"
                self._settled(key, TaskResult(state))
                continue
            if isinstance(value, TaskResult):
                self._settled(key, value)
                continue
            if not isinstance(value, Job):
                self._settled(key, TaskResult("completed", value))
                continue
            if value.signature is not None:
                canonical = self.signatures.setdefault(value.signature, key)
                if canonical != key:
                    self.aliases[key] = canonical
                    continue
            group = value.function, id(value.shared), value.memory, value.priority
            grouped[group].append((key, value))
        self._dispatch(grouped)

    def add_external_batch(self, task_ids, dependencies, submit, reason):
        for key in task_ids:
            self.add(key, dependencies=dependencies)
            self.require(key, reason)
        self.runtime.check()
        if self._expired():
            for key in task_ids:
                self._settled(key, TaskResult("unstarted"))
            return
        ids = submit()
        if tuple(task_ids) != tuple(ids):
            raise RuntimeError("External development batch changed its planned task IDs")
        for key in ids:
            self.pending.add(key)
            self.submitted[key] = perf_counter()

    def run(self, ready_hook=None):
        while True:
            self.runtime.check()
            self._queue_ready()
            if ready_hook is not None:
                ready_hook()
            if self.pending:
                ready = self.runtime.wait_tasks(key for key in self.tasks if key in self.pending)
                for key, result in ready.items():
                    self.pending.remove(key)
                    self._settled(key, result)
            elif len(self.results) == len(self.tasks):
                return
            elif not any(key in self.aliases and self.aliases[key] in self.results or
                         all(dep in self.results for dep in task.dependencies)
                         for key, task in self.tasks.items() if key not in self.results):
                raise RuntimeError("Development tasks have an unresolved dependency cycle")

    def report(self):
        rows = []
        for key, task in self.tasks.items():
            result = self.results[key]
            submitted = self.submitted.get(key)
            rows.append(dict(
                id=key, state=result.status,
                reason=unavailable(result) if result.status != "completed" or result.error else result.reason,
                dependencies=[dict(id=dependency, reason=reason) for dependency, reason in task.dependencies.items()],
                required_by=sorted(task.required_by), reused_from=self.aliases.get(key),
                elapsed_s=self.finished[key] - submitted if submitted is not None else None,
                evidence_elapsed_s=self.finished[key] - self.start,
            ))
        return rows
