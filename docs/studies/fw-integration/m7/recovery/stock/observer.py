"""Observe one trusted developmental user service from outside. No signalling or cgroup writes."""

import argparse
import os
from pathlib import Path, PurePosixPath
import resource
import select
import subprocess
from time import monotonic_ns, sleep
from importlib.util import module_from_spec, spec_from_file_location


SPEC = spec_from_file_location("stock_supervisor_observer_contract", Path(__file__).with_name("supervisor.py"))
stock = module_from_spec(SPEC)
SPEC.loader.exec_module(stock)
CGROUP = Path("/sys/fs/cgroup")
FIELDS = ("Id", "InvocationID", "ControlGroup", "MainPID", "Delegate", "KillMode", "ActiveState", "Transient", "Restart")
INTERVAL = 1
CENSUS_SCHEMA = "fw-m7-stock-thread-census-v2"
CENSUS_ATTEMPTS = 3
DIAGNOSTIC_IDS = 24


class InactiveUnit(stock.SupervisorError):
    """The queried unit is shutting down or inactive with no main PID."""


class VerifiedShutdown(ProcessLookupError):
    """The bound scope and its known processes and threads have stopped."""


class ObservedMembershipViolation(stock.SupervisorError):
    """An inherited-affinity observation found unknown or migrated members."""

    def __init__(self, details):
        super().__init__("Unknown or migrated process observed")
        self.details = details


class MembershipReadFailure(stock.SupervisorError):
    """A census could not be reconciled within its observation window."""


def unit_state(unit):
    received = subprocess.check_output(("/usr/bin/systemctl", "--user", "--no-pager", "show",
                                        *(f"--property={key}" for key in FIELDS), "--", unit),
                                       timeout=3, text=True)
    pairs = [line.split("=", 1) for line in received.splitlines()]
    value = dict(pairs)
    stock.must(len(pairs) == len(FIELDS) and set(value) == set(FIELDS) and value["Id"] == unit,
               "Unexpected transient service response")
    if value["ActiveState"] in {"inactive", "deactivating"} and value["MainPID"] == "0":
        raise InactiveUnit("Trusted observer requires the unique active transient service policy")
    stock.must(value["Delegate"] == "no" and value["KillMode"] == "process"
               and value["ActiveState"] == "active" and value["Transient"] == "yes" and value["Restart"] == "no",
               "Trusted observer requires the unique active transient service policy")
    return value


def process_identity(pid):
    current = stock.live_process(pid)
    stock.must(current is not None and current[0] > 0 and current[1] != "Z", "Observed process no longer live")
    return {"pid": pid, "start_ticks": current[0]}


def read_members(path):
    return {int(pid) for pid in (path / "cgroup.procs").read_text().split()}


def scope_limits(path, device, inode, affinity_policy=None):
    info = path.stat()
    stock.must(path.resolve(strict=True) == path and (info.st_dev, info.st_ino) == (device, inode)
               and not any(node.is_dir() for node in path.iterdir())
               and stock.integer(path / "memory.max") == stock.MEMORY
               and stock.integer(path / "memory.swap.max") == 0,
               "Observed cgroup identity, children or memory limits changed")
    stock.verify_cpuset(path, affinity_policy)


def record_member(pid, group, pending=None):
    try:
        path = Path(f"/proc/{pid}/stat")
        first = path.read_text().rsplit(")", 1)[1].split()
        if pending is not None:
            pending.identity("process", pid, int(first[19]), first[0])
        observed = stock.member_group(pid)
        if pending is not None:
            pending.require(observed == group, "Observed process left the bound scope", "process", pid,
                            conflicting={"group": observed})
        last = path.read_text().rsplit(")", 1)[1].split()
        if pending is not None:
            pending.identity("process", pid, int(last[19]), last[0])
        if first[19] == last[19] and first[1] == last[1] and observed == group:
            return {"start_ticks": int(first[19]), "ppid": int(first[1])}
    except (FileNotFoundError, ProcessLookupError):
        return None
    return None


def read_threads(path):
    values = (path / "cgroup.threads").read_text().split()
    stock.must(all(value.isdecimal() and int(value) > 1 for value in values), "Malformed cgroup thread membership")
    return {int(value) for value in values}


def record_thread(tid, binding, pending=None):
    before = stock.live_process(tid)
    prior_owner = None
    if before is not None and pending is not None:
        pending.identity("thread", tid, *before)
        prior_owner = pending.thread_owner(tid, before[0])
    if before is None or before[1] == "Z":
        return None
    try:
        status = {}
        for line in (Path("/proc") / str(tid) / "status").read_text().splitlines():
            key, _, value = line.partition(":")
            if key in ("Tgid", "NoNewPrivs", "Seccomp", "Seccomp_filters"):
                status[key] = int(value)
        tgid = status.get("Tgid", 0)
        if pending is not None:
            pending.require(tgid > 1 and (not prior_owner or prior_owner[0] == tgid),
                            "Observed thread identity has invalid or changed ownership", "thread", tid,
                            conflicting={"owner_pid": tgid})
            pending.require(status.get("NoNewPrivs") == 1 and status.get("Seccomp") == 2
                            and status.get("Seccomp_filters", 0) >= binding["supervisor_affinity_filters"],
                            "Observed live thread has invalid inherited filter", "thread", tid,
                            conflicting={"no_new_privs": status.get("NoNewPrivs"), "seccomp": status.get("Seccomp"),
                                         "seccomp_filters": status.get("Seccomp_filters")})
        leader = stock.live_process(tgid) if tgid > 1 else None
        if pending is not None and leader is not None:
            pending.generation("process", tgid, *leader, source="thread-group leader")
            pending.require(leader[0] <= before[0] and (not prior_owner or prior_owner[1] == leader[0]),
                            "Observed thread identity has invalid or changed ownership", "thread", tid,
                            conflicting={"owner_pid": tgid, "owner_start_ticks": leader[0]})
        group = stock.member_group(tid)
        if pending is not None:
            pending.require(group == binding["group"], "Observed thread left the bound scope", "thread", tid,
                            conflicting={"group": group})
        paired = stock.live_process(tid) if pending is not None else before
        if paired is not None and pending is not None:
            pending.identity("thread", tid, *paired)
        affinity = os.sched_getaffinity(tid)
        if pending is not None:
            pending.require(affinity == set(stock.CPUS), "Observed live thread has invalid affinity", "thread", tid,
                            conflicting={"cpu_affinity": sorted(affinity)})
    except (FileNotFoundError, ProcessLookupError):
        return None
    after = stock.live_process(tid)
    if after is not None and pending is not None:
        pending.identity("thread", tid, *after)
        pending.require(paired is not None, "Observed thread returned after an incomplete identity read", "thread", tid)
    if after is None or after[0] != before[0] or after[1] == "Z":
        return None
    valid = (group == binding["group"] and leader is not None and leader[0] <= after[0]
             and affinity == set(stock.CPUS) and status.get("NoNewPrivs") == 1 and status.get("Seccomp") == 2
             and status.get("Seccomp_filters", 0) >= binding["supervisor_affinity_filters"])
    reason = "Observed live thread has uncertain ownership or invalid affinity, scope or filter"
    if pending is None:
        stock.must(valid, reason)
    else:
        pending.require(valid, reason, "thread", tid)
    return {"tid": tid, "start_ticks": after[0], "tgid": tgid, "leader_start_ticks": leader[0],
            "cpu_affinity": sorted(affinity), "seccomp_filters": status["Seccomp_filters"]}


def not_alive(pid):
    current = stock.live_process(pid)
    return current is None or current[1] == "Z"


class PendingMembers:
    """Retain unresolved raw membership even if the scope vanishes mid-sample."""

    def __init__(self):
        self.tids = set()
        self.pids = set()
        self.identities = {}
        self.generations = {}
        self.diagnostic_retirements = {}
        self.live_sightings = set()
        self.owned_processes = set()
        self.sightings = {}
        self.owners = {}
        self.process_owners = {}
        self.active_owners = {}
        self.active_processes = set()
        self.departed = {}
        self.departed_thread_owners = {}
        self.attempt = 0
        self.phase = ""
        self.failure = None

    def mark(self, kind, ids):
        seen = self.sightings
        for member in sorted(ids):
            key = (kind, member)
            if key not in seen and len(seen) >= DIAGNOSTIC_IDS:
                continue
            seen.setdefault(key, set()).add((self.attempt, self.phase))

    def threads(self, path):
        tids = read_threads(path)
        self.tids.update(tids)
        self.mark("thread", tids)
        return tids

    def processes(self, path):
        pids = read_members(path)
        self.pids.update(pids)
        self.mark("process", pids)
        return pids

    def generation(self, kind, member, ticks, state=None, *, source):
        previous = self.generations.get(member)
        if previous is not None and previous["start_ticks"] != ticks:
            self.require(False, "Observed membership ID changed generation", previous["kind"], member,
                         conflicting={"kind": kind, "start_ticks": ticks, "state": state, "source": source,
                                      "attempt": self.attempt, "phase": self.phase})
        if previous is None or (previous["state"] is None and state is not None):
            self.generations[member] = {"kind": kind, "start_ticks": ticks, "state": state, "source": source,
                                        "attempt": self.attempt, "phase": self.phase}

    def identity(self, kind, member, ticks, state):
        self.generation(kind, member, ticks, state, source="membership identity")
        key = (kind, member)
        past = self.identities.get(key)
        self.require(state is None or past is None or past[1] != "Z" or state == "Z",
                     "Observed zombie identity returned to a live state", kind, member,
                     conflicting={"start_ticks": ticks, "state": state})
        proof = self.departed.get((kind, member, ticks))
        current_state = state if state is not None or past is None else past[1]
        self.require(proof is None or (proof != "absent" and current_state == "Z"),
                     "A retired membership identity returned", kind, member,
                     conflicting={"start_ticks": ticks, "state": current_state, "prior_retirement": proof})
        self.identities[key] = (ticks, current_state)
        if state is not None and state != "Z":
            self.live_sightings.add((kind, member, ticks))

    def owner(self, row):
        tid = row["tid"]
        owner = (row["tgid"], row["leader_start_ticks"])
        self.require(self.owners.setdefault(tid, owner) == owner,
                     "Observed thread identity changed owner", "thread", tid,
                     conflicting={"owner_pid": owner[0], "owner_start_ticks": owner[1]})

    def thread_owner(self, tid, ticks):
        return (self.owners.get(tid) or self.active_owners.get((tid, ticks))
                or self.departed_thread_owners.get((tid, ticks)))

    def require(self, valid, reason, kind=None, member=None, *, conflicting=None):
        if not valid:
            affected = ((kind, member),) if kind is not None else ()
            self.diagnose(reason, affected, conflicting=conflicting)
            raise MembershipReadFailure(reason)

    def diagnose(self, reason, affected=(), *, conflicting=None):
        if self.failure is not None:
            return
        keys = list(dict.fromkeys([*affected, *sorted(self.sightings)]))[:DIAGNOSTIC_IDS]
        rows = []
        for kind, member in keys:
            generation = self.generations.get(member, {})
            if generation.get("kind") != kind:
                generation = {}
            ticks, state = self.identities.get((kind, member), (generation.get("start_ticks"), generation.get("state")))
            seen = self.sightings.get((kind, member), set())
            if not seen and (kind, member) in affected:
                seen = {(generation.get("attempt", self.attempt), generation.get("phase", self.phase))}
            row = {"kind": kind, "id": member, "start_ticks": ticks, "state": state,
                   "sightings": [{"attempt": attempt, "phase": phase} for attempt, phase in sorted(seen)]}
            if generation:
                row["generation_reading"] = {name: generation[name] for name in ("source", "attempt", "phase")}
            if (kind, member) in self.diagnostic_retirements:
                row["retirement_proof"] = self.diagnostic_retirements[(kind, member)]
            owner = self.thread_owner(member, ticks) if kind == "thread" else self.process_owners.get((member, ticks))
            if owner is not None:
                fields = ("owner_pid", "owner_start_ticks") if kind == "thread" else ("parent_pid", "parent_start_ticks")
                row.update(zip(fields, owner))
            if conflicting is not None and (kind, member) in affected:
                row["conflicting_reading"] = conflicting
            rows.append(row)
        self.failure = {"schema": "fw-m7-stock-membership-failure-v1", "reason": reason,
                        "attempt": self.attempt, "phase": self.phase, "members": rows,
                        "process_id_count": len(self.pids), "thread_id_count": len(self.tids)}

    def clear(self):
        self.tids.clear()
        self.pids.clear()
        self.identities.clear()
        self.generations.clear()
        self.diagnostic_retirements.clear()
        self.live_sightings.clear()
        self.owned_processes.clear()
        self.sightings.clear()
        self.owners.clear()
        self.process_owners.clear()

    def unresolved(self):
        # A zombie TID cannot execute, but a zombie process leader can have live siblings.
        return {"unresolved_tids": sorted(tid for tid in self.tids if not not_alive(tid)),
                "unresolved_pids": sorted(pid for pid in self.pids if stock.live_process(pid) is not None)}


def group_pidfd_exited(pid, ticks, pending=None):
    """Require readiness on a whole-thread-group pidfd and recheck its generation."""
    before = stock.live_process(pid)
    if before is not None and pending is not None:
        pending.identity("process", pid, *before)
    if before != (ticks, "Z") or not hasattr(os, "pidfd_open"):
        return False
    try:
        fd = os.pidfd_open(pid, 0)
    except ProcessLookupError:
        return False
    try:
        poll = select.poll()
        poll.register(fd, select.POLLIN)
        ready = poll.poll(0)
        if not any(source == fd and flags & select.POLLIN and not flags & (select.POLLERR | select.POLLNVAL)
                   for source, flags in ready):
            return False
        after = stock.live_process(pid)
        if after is not None and pending is not None:
            pending.identity("process", pid, *after)
        return after == before
    finally:
        os.close(fd)


def retirement(pending, kind, member, *, still_listed=False, group=None):
    found = stock.live_process(member)
    previous = pending.identities.get((kind, member))
    field = "tid" if kind == "thread" else "pid"
    if found is None:
        if still_listed:
            return None
        ticks = previous[0] if previous else None
        if kind == "thread":
            owner = pending.thread_owner(member, ticks)
            if owner is None and previous is not None:
                pending.require(previous[1] == "Z", "Observed thread lineage could not be attributed", kind, member)
                return {"tid": member, "start_ticks": ticks, "proof": "zombie", "thread_owner": None}
            return thread_retirement(pending, member, ticks, "absent", owner)
        return {field: member, "start_ticks": ticks, "proof": "absent"}
    pending.identity(kind, member, *found)
    if kind == "process":
        pending.require((member, found[0]) in pending.owned_processes,
                        "Unknown process observed in the bound scope", kind, member)
    if previous is None:
        pending.require(found[1] == "Z", "Live membership could not be attributed", kind, member)
        return None
    if group is not None:
        try:
            observed_group = stock.member_group(member)
        except (FileNotFoundError, ProcessLookupError):
            return None
        pending.require(observed_group == group, "Observed member left the bound scope", kind, member,
                        conflicting={"group": observed_group})
        after = stock.live_process(member)
        if after is None:
            return None
        pending.identity(kind, member, *after)
        found = after
    if found[1] != "Z":
        return None
    if kind == "thread":
        return thread_retirement(pending, member, found[0], "zombie", pending.thread_owner(member, found[0]))
    if group_pidfd_exited(member, found[0], pending):
        return {field: member, "start_ticks": found[0], "proof": "group-pidfd-exited"}
    return None


def thread_retirement(pending, tid, ticks, proof, owner):
    if owner is not None:
        pending.generation("process", *owner, source="thread retirement owner")
    ownership = {"tgid": owner[0], "leader_start_ticks": owner[1]} if owner is not None else None
    return {"tid": tid, "start_ticks": ticks, "proof": proof, "thread_owner": ownership}


def prior_retirements(pending, kind, missing, final, group):
    retired = {}
    for member, ticks in sorted(missing):
        pending.generation(kind, member, ticks, source="previously observed identity")
        if (kind, member) not in pending.identities:
            pending.identity(kind, member, ticks, None)
        pending.require(pending.identities[(kind, member)][0] == ticks,
                        "Previously active membership ID changed generation", kind, member)
        retired[member] = retirement(pending, kind, member, still_listed=member in final, group=group)
    return retired


def census_members(tids, pids, binding, pending, known, thread_owners):
    threads = {tid: row for tid in sorted(tids) if (row := record_thread(tid, binding, pending)) is not None}
    for row in threads.values():
        pending.generation("process", row["tgid"], row["leader_start_ticks"], source="sampled thread owner")
    leaders = {row["tgid"] for row in threads.values()}
    for leader in sorted(leaders & threads.keys()):
        pending.require(threads[leader]["tgid"] == leader,
                        "A live nonleader was observed as another thread group's leader", "thread", leader,
                        conflicting={"owner_pid": threads[leader]["tgid"],
                                     "owner_start_ticks": threads[leader]["leader_start_ticks"]})
    rows = {pid: row for pid in sorted(pids | leaders)
            if (row := record_member(pid, binding["group"], pending)) is not None}
    for pid, row in rows.items():
        pending.identity("process", pid, row["start_ticks"], None)
    root = binding["supervisor"]
    root_id = (root["pid"], root["start_ticks"])
    past_zombies = {pid for pid, row in rows.items()
                    if pending.departed.get(("process", pid, row["start_ticks"])) == "group-pidfd-exited"}
    for pid in sorted(past_zombies & leaders):
        pending.require(False, "A retired process still has a live thread", "process", pid)
    eligible = {pid: row for pid, row in rows.items() if pid not in past_zombies}
    owned = stock.own_lineage(eligible, known, root_id)
    for pid in sorted(eligible.keys() - owned):
        pending.require(False, "Unknown process observed in the bound scope", "process", pid,
                        conflicting={"parent_pid": eligible[pid]["ppid"]})
    for pid in sorted(owned):
        identity = (pid, rows[pid]["start_ticks"])
        if identity not in known and identity != root_id:
            parent = rows[pid]["ppid"]
            pending.generation("process", parent, rows[parent]["start_ticks"], source="lineage parent")
            pending.process_owners[identity] = (parent, rows[parent]["start_ticks"])
        known.add(identity)
    pending.owned_processes.update(known)
    pending.owned_processes.update((pid, rows[pid]["start_ticks"]) for pid in past_zombies)
    for tid, row in threads.items():
        owner = (row["tgid"], row["leader_start_ticks"])
        pending.identity("thread", tid, row["start_ticks"], None)
        pending.require(owner[0] in owned and rows[owner[0]]["start_ticks"] == owner[1],
                        "Observed thread has uncertain owned lineage", "thread", tid,
                        conflicting={"owner_pid": owner[0], "owner_start_ticks": owner[1]})
        pending.require(thread_owners.get((tid, row["start_ticks"]), owner) == owner,
                        "Observed thread identity changed owner", "thread", tid,
                        conflicting={"owner_pid": owner[0], "owner_start_ticks": owner[1]})
        pending.owner(row)
    for (kind, member), (ticks, _) in sorted(pending.identities.items()):
        if kind == "process":
            pending.require((member, ticks) in pending.owned_processes,
                            "Observed process lineage could not be attributed", kind, member)
    for kind, member, ticks in sorted(pending.live_sightings):
        if kind == "thread":
            pending.require(member in pending.owners or (member, ticks) in thread_owners,
                            "Live membership could not be attributed", kind, member)
    return threads, rows


def thread_census(path, binding, known_threads, pending, known=None):
    known = set() if known is None else known
    pending.owned_processes.update(known)
    thread_owners = pending.active_owners
    for attempt in range(1, CENSUS_ATTEMPTS + 1):
        pending.attempt = attempt
        pending.phase = "initial"
        tids = pending.threads(path)
        pids = pending.processes(path)
        early_threads, _ = census_members(tids, pids, binding, pending, known, thread_owners)
        known_threads.update((row["tid"], row["start_ticks"]) for row in early_threads.values())
        pending.phase = "final"
        final_tids, final_pids = pending.threads(path), pending.processes(path)
        pending.phase = "reconcile"
        threads, rows = census_members(final_tids, final_pids, binding, pending, known, thread_owners)
        known_threads.update((row["tid"], row["start_ticks"]) for row in threads.values())
        leaders = {row["tgid"] for row in threads.values()}
        group = binding["group"]
        retired_threads = {tid: retirement(pending, "thread", tid, still_listed=tid in final_tids, group=group)
                           for tid in sorted(pending.tids - threads.keys())}
        process_ids = pending.pids | {pid for pid, _ in pending.process_owners}
        retired_processes = {pid: retirement(pending, "process", pid, still_listed=pid in final_pids, group=group)
                             for pid in sorted(process_ids - leaders)}
        current = {(row["tid"], row["start_ticks"]) for row in threads.values()}
        current_processes = {(pid, rows[pid]["start_ticks"]) for pid in leaders & rows.keys()}
        missing_threads = prior_retirements(pending, "thread", known_threads - current, final_tids, group)
        missing_processes = prior_retirements(pending, "process", known - current_processes, final_pids, group)
        if (final_tids <= tids and final_pids <= pids
                and all(value is not None for value in (*retired_threads.values(), *retired_processes.values(),
                                                        *missing_threads.values(), *missing_processes.values()))
                and all(row["tgid"] in rows and row["leader_start_ticks"] == rows[row["tgid"]]["start_ticks"]
                        for row in threads.values())):
            break
    else:
        unresolved = [("process", pid) for source in (retired_processes, missing_processes)
                      for pid, row in source.items() if row is None]
        unresolved.extend(("thread", tid) for source in (retired_threads, missing_threads)
                          for tid, row in source.items() if row is None)
        reason = "An observed live process or thread could not be reconciled"
        pending.diagnose(reason, unresolved)
        raise MembershipReadFailure(reason)

    prior_threads = [missing_threads[tid] for tid, _ in sorted(thread_owners.keys() - current)]
    prior_processes = [missing_processes[pid] for pid, _ in sorted(pending.active_processes - current_processes)]
    for kind, key, intra, prior in (("thread", "tid", retired_threads, missing_threads),
                                    ("process", "pid", retired_processes, missing_processes)):
        for row in (*intra.values(), *prior.values()):
            if row["start_ticks"] is not None:
                pending.departed[(kind, row[key], row["start_ticks"])] = row["proof"]
    for row in (*retired_threads.values(), *missing_threads.values()):
        if row["proof"] == "zombie" and (owner := row["thread_owner"]) is not None:
            pending.departed_thread_owners[(row["tid"], row["start_ticks"])] = (owner["tgid"], owner["leader_start_ticks"])
    known_threads.intersection_update(current)
    known.intersection_update(current_processes)
    pending.active_processes = current_processes
    thread_owners.clear()
    thread_owners.update({(row["tid"], row["start_ticks"]): pending.owners[tid] for tid, row in threads.items()})
    affinity = {}
    for tid in sorted(threads):
        row = threads[tid]
        counts = affinity.setdefault(str(row["tgid"]), {
            "sampled_threads": 0, "vanished_threads": 0, "minimum_seccomp_filters": row["seccomp_filters"],
            "cpu_affinity": row["cpu_affinity"]})
        counts["sampled_threads"] += 1
        counts["minimum_seccomp_filters"] = min(counts["minimum_seccomp_filters"], row["seccomp_filters"])
    census = {"schema": CENSUS_SCHEMA, "attempts": attempt, "observed_tids": sorted(pending.tids),
              "retired_tids": sorted(retired_threads), "members": [threads[tid] for tid in sorted(threads)],
              "observed_pids": sorted(final_pids & leaders), "process_sightings": sorted(pending.pids),
              "new_process_owners": [{"pid": pid, "start_ticks": ticks, "parent_pid": parent, "parent_start_ticks": parent_ticks}
                                     for (pid, ticks), (parent, parent_ticks) in sorted(pending.process_owners.items())],
              "retired_processes": list(retired_processes.values()), "thread_retirements": list(retired_threads.values()),
              "prior_retirements": {"processes": prior_processes, "threads": prior_threads}}
    owners = {pid: rows[pid] for pid in map(int, affinity)}
    pending.clear()
    return owners, affinity, census


def watch_members(path, binding, known, known_threads=None, pending=None):
    group = binding["group"]
    root = binding["supervisor"]
    affinity, census = {}, None
    if binding.get("affinity_policy") == stock.TASKSET_POLICY:
        stock.must(known_threads is not None, "Missing cross-sample thread identities")
        rows, affinity, census = thread_census(path, binding, known_threads, pending or PendingMembers(), known)
    else:
        rows = {pid: row for pid in read_members(path) if (row := record_member(pid, group)) is not None}
        still = read_members(path)
        rows = {pid: row for pid, row in rows.items() if pid in still}
    owned = stock.own_lineage(rows, known, (root["pid"], root["start_ticks"]))
    known.update((pid, rows[pid]["start_ticks"]) for pid in owned)
    unknown = [{"pid": pid, "start_ticks": rows[pid]["start_ticks"]} for pid in sorted(rows.keys() - owned)]
    escaped = []
    for pid, ticks in tuple(known):
        if pid in rows and (binding.get("affinity_policy") != stock.TASKSET_POLICY or rows[pid]["start_ticks"] == ticks):
            continue
        identity = {"pid": pid, "start_ticks": ticks}
        try:
            if not stock.identity_live(identity):
                known.remove((pid, ticks))
            elif stock.member_group(pid) != group and stock.identity_live(identity):
                escaped.append(identity)
        except (FileNotFoundError, ProcessLookupError):
            continue
    return unknown, escaped, affinity, census


def monitor_memory(path):
    status = Path("/proc/self/status").read_text().splitlines()
    values = {line.split(":", 1)[0]: int(line.split()[1]) * 1024
              for line in status if line.startswith(("VmRSS:", "VmHWM:"))}
    try:
        peak = stock.integer(path / "memory.peak")
    except FileNotFoundError:
        peak = None
    return {"observer_rss_bytes": values.get("VmRSS"), "observer_peak_rss_bytes": values.get("VmHWM"),
            "query_completed_peak_rss_bytes": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024,
            "scope_memory_current_bytes": stock.integer(path / "memory.current"), "scope_memory_peak_bytes": peak}


def living_identities(known):
    return sorted({pid for pid, ticks in known if stock.identity_live({"pid": pid, "start_ticks": ticks})})


def bound_scope_present(path, binding):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    stock.must((info.st_dev, info.st_ino) == (binding["cgroup_device"], binding["cgroup_inode"]),
               "Observed cgroup was replaced during shutdown")
    return True


def verified_shutdown(path, binding, known, known_threads, pending):
    if (stock.identity_live(binding["supervisor"]) or living_identities(known) or living_identities(known_threads)
            or any(pending.unresolved().values())):
        return False
    if not bound_scope_present(path, binding):
        return True
    return not pending.processes(path) and not pending.threads(path)


def leaf_read_disappeared(error, path, binding):
    return (error.filename is not None and Path(error.filename).is_relative_to(path)
            and not bound_scope_present(path, binding))


def watch_sample(unit, path, binding, baseline, known, known_threads=None, pending=None):
    known_threads = set() if known_threads is None else known_threads
    pending = pending or PendingMembers()
    try:
        live = unit_state(unit)
    except (InactiveUnit, subprocess.CalledProcessError) as error:
        if binding.get("affinity_policy") == stock.TASKSET_POLICY and verified_shutdown(path, binding, known, known_threads, pending):
            raise VerifiedShutdown from error
        raise
    stock.must((live["InvocationID"], live["ControlGroup"], live["MainPID"]) ==
               (binding["invocation_id"], binding["group"], str(binding["supervisor"]["pid"])),
               "Systemd unit invocation, cgroup or main PID changed")
    scope_limits(path, binding["cgroup_device"], binding["cgroup_inode"], binding.get("affinity_policy"))
    stock.must(stock.member_group(binding["observer"]["pid"]) != binding["group"]
               and os.sched_getaffinity(0) == {binding["observer_cpu"]}
               and stock.identity_live(binding["holder"])
               and stock.member_group(binding["holder"]["pid"]) != binding["group"],
               "Holder identity or external observation scope changed")
    events = stock.cgroup_events(path / "memory.events")
    stock.must(not any(events.get(key, 0) - baseline.get(key, 0) for key in stock.LIMIT_EVENTS)
               and stock.integer(path / "memory.swap.current") == 0, "Observed swap, memory charge limit or OOM event")
    unknown, escaped, affinity, census = watch_members(path, binding, known, known_threads, pending)
    sample = {"unknown": unknown, "escaped": escaped, "memory_events": events}
    inherited = binding.get("affinity_policy") == stock.TASKSET_POLICY
    if inherited and (unknown or escaped):
        raise ObservedMembershipViolation(sample | {"thread_census": census})
    sample.update(monitor_memory(path))
    if inherited:
        quota = stock.cpu_bandwidth(path)
        stock.must(quota == binding["cpu_bandwidth"], "Observed effective CPU quota chain changed")
        independent = stock.locked_threads(binding["observer"]["pid"], {binding["observer_cpu"]},
                                           binding["observer_affinity_filters"],
                                           start_ticks=binding["observer"]["start_ticks"])
        supervisor = binding["supervisor"]
        if (supervisor["pid"] not in census["observed_pids"]
                or not any(row["tid"] == row["tgid"] == supervisor["pid"]
                           and row["start_ticks"] == supervisor["start_ticks"] for row in census["members"])
                or not stock.identity_live(supervisor)):
            if verified_shutdown(path, binding, known, known_threads, pending):
                raise VerifiedShutdown
            raise stock.SupervisorError("Supervisor thread affinity was not observed")
        sample.update(affinity_policy=stock.TASKSET_POLICY, cpu_bandwidth=quota,
                      thread_affinity={"observer": independent, "scope_members": affinity}, thread_census=census)
    return sample


def publish_watch(root, ledger, pin, issue, details):
    row = {"schema": stock.OBSERVER_WATCH, "admission_sha256": pin, "at_ns": monotonic_ns(),
           "status": "observed" if issue is None else "held", "issue": issue, **details}
    raw = stock.preflight.canonical(row)
    ledger.write(raw)
    ledger.flush()
    staged = root / ".watch.pending"
    stock.preflight.write_json(staged, row)
    os.replace(staged, root / "watch.json")


def supervised_watch(unit, path, binding, baseline, known, known_threads, pending=None):
    pending = pending or PendingMembers()
    try:
        return watch_sample(unit, path, binding, baseline, known, known_threads, pending)
    except (OSError, ValueError, TypeError, KeyError) as error:
        if binding.get("affinity_policy") == stock.TASKSET_POLICY:
            if (isinstance(error, FileNotFoundError) and leaf_read_disappeared(error, path, binding)
                    and verified_shutdown(path, binding, known, known_threads, pending)):
                raise VerifiedShutdown from error
            if pending.tids or pending.pids:
                reason = str(error) if isinstance(error, MembershipReadFailure) else type(error).__name__
                pending.diagnose(reason)
        raise


def closure(root, path, binding, pin, known, baseline, issue, known_threads=(), pending=None):
    pending = pending or PendingMembers()
    terminal = Path(binding["output"]) / "supervisor-receipt.json"
    supervisor = binding["supervisor"]
    remaining = []
    unknown = []
    terminal_sha = None
    inherited = binding.get("affinity_policy") == stock.TASKSET_POLICY
    thread_closure = {"known_remaining": [], "scope_remaining": [], "scope_present": None}
    try:
        remaining = living_identities(known)
        if stock.identity_live(supervisor):
            remaining.append(supervisor["pid"])
            raise stock.SupervisorError("Observer stopped before the supervisor exited")
        if inherited:
            thread_closure["known_remaining"] = living_identities(known_threads)
            thread_closure["scope_present"] = bound_scope_present(path, binding)
        scope_present = thread_closure["scope_present"] if inherited else path.exists()
        if scope_present:
            try:
                if inherited:
                    thread_closure["scope_remaining"] = sorted(pending.threads(path))
                scope_limits(path, binding["cgroup_device"], binding["cgroup_inode"], binding.get("affinity_policy"))
                unknown = sorted(pending.processes(path) if inherited else read_members(path))
                if inherited:
                    stock.must(stock.cpu_bandwidth(path) == binding["cpu_bandwidth"], "Final effective CPU quota chain changed")
                events = stock.cgroup_events(path / "memory.events")
                stock.must(not any(events.get(key, 0) - baseline.get(key, 0) for key in stock.LIMIT_EVENTS)
                           and stock.integer(path / "memory.swap.current") == 0, "Observed final swap, memory limit or OOM event")
            except FileNotFoundError as error:
                if (not inherited or unknown or thread_closure["scope_remaining"]
                        or not leaf_read_disappeared(error, path, binding)
                        or not verified_shutdown(path, binding, known, known_threads, pending)):
                    raise
                thread_closure["scope_present"] = False
        stock.must(not remaining and not unknown, "Observed scope or known process survives")
        stock.must(not thread_closure["known_remaining"] and not thread_closure["scope_remaining"],
                   "Observed scope thread or known thread survives")
        stock.must(stock.identity_live(binding["holder"]) and
                   stock.member_group(binding["holder"]["pid"]) != binding["group"], "Holder lost before observer closure")
        stock.must(terminal.resolve(strict=True) == terminal and terminal.is_file(),
                   "Supervisor terminal receipt is missing or unsafe")
        terminal_sha = stock.preflight.checksum(terminal)
        receipt = stock.preflight.read_json(terminal, terminal_sha, exact=True)
        result = receipt["result"]
        stock.must(receipt["schema"] == stock.REPORT and receipt["resource_profile"] == stock.TRUSTED_PROFILE
                   and receipt["observer"]["admission_sha256"] == pin and result["status"] == "completed"
                   and receipt["observer"].get("affinity_policy") == binding.get("affinity_policy")
                   and (binding.get("affinity_policy") != stock.TASKSET_POLICY or receipt.get("timing_eligible") is False)
                   and result["cleanup_verified"] is True
                   and result["final_resource_sample"]["independent_observer"]["admission_sha256"] == pin,
                   "Supervisor terminal receipt is held or has a different observer")
        log = terminal.parent / "supervision.jsonl"
        stock.must(log.resolve(strict=True) == log and log.is_file() and
                   receipt["files"]["supervision.jsonl"] == {"sha256": stock.preflight.checksum(log),
                                                              "bytes": log.stat().st_size},
                   "Supervisor terminal receipt does not own the observation log")
    except (OSError, ValueError, TypeError, KeyError) as error:
        issue = issue or (str(error) if isinstance(error, stock.SupervisorError) else type(error).__name__)
    evidence = {path.name: {"sha256": stock.preflight.checksum(path), "bytes": path.stat().st_size}
                for name in ("admission.json", "observations.jsonl", "watch.json") if (path := root / name).is_file()}
    body = {"schema": stock.OBSERVER_CLOSURE, "admission_sha256": pin, "terminal_path": str(terminal),
            "terminal_sha256": terminal_sha, "processes_remaining": sorted(set(remaining) | set(unknown)),
            "evidence": evidence, "status": "observed_clear" if issue is None else "held", "issue": issue,
            **{key: binding[key] for key in ("unit", "invocation_id", "cgroup_device", "cgroup_inode",
                                             "group", "supervisor", "observer")}, **stock.clocks()}
    if inherited:
        thread_closure.update(pending.unresolved())
        if any(thread_closure[key] for key in ("unresolved_tids", "unresolved_pids")):
            issue = issue or "An unresolved observed process or thread may survive"
            body.update(status="held", issue=issue)
        body.update({key: binding[key] for key in ("affinity_policy", "affinity_launcher_sha256", "affinity_guard_sha256")},
                    thread_closure=thread_closure)
        if issue is not None and pending.failure is not None:
            body["membership_failure"] = pending.failure
    return stock.preflight.write_json(root / "closure.json", body), issue is None


def authenticated_waiting_launcher(supervisor, binding):
    launcher = stock.preflight.artifact(binding)
    proc = Path("/proc") / str(supervisor["pid"])
    argv = (proc / "cmdline").read_bytes().split(b"\0")
    interpreter = Path("/usr/bin/python3")
    must_match = [os.fsencode(interpreter), b"-I", b"-B", b"-S", os.fsencode(launcher), b"_waiting-bootstrap"]
    stock.must(launcher.resolve(strict=True) == launcher and argv[:len(must_match)] == must_match
               and (proc / "exe").resolve(strict=True) == interpreter.resolve(strict=True)
               and stock.identity_live(supervisor), "Waiting process does not match the exact reviewed affinity launcher")


def sole_bootstrap(pending, supervisor_pid, *, pids, tids=None, reason):
    expected = {supervisor_pid}
    offending = [("process", pid) for pid in sorted(pids ^ expected)]
    if tids is not None:
        offending.extend(("thread", tid) for tid in sorted(tids ^ expected))
    if offending:
        pending.diagnose(reason, offending)
        raise MembershipReadFailure(reason)


def verify_initial_census(pending, census, supervisor_pid):
    pids, tids = set(census["process_sightings"]), set(census["observed_tids"])
    leaders = set(census["observed_pids"])
    ancestry = census["new_process_owners"]
    expected = {supervisor_pid}
    if pids == tids == leaders == expected and not ancestry:
        return
    pending.attempt = census["attempts"]
    pending.phase = "bootstrap-census"
    pending.pids.update(pids)
    pending.tids.update(tids)
    pending.mark("process", pids)
    pending.mark("thread", tids)
    for row in census["members"]:
        pending.identities[("thread", row["tid"])] = (row["start_ticks"], None)
        pending.owners[row["tid"]] = (row["tgid"], row["leader_start_ticks"])
    for row in ancestry:
        identity = (row["pid"], row["start_ticks"])
        pending.identities[("process", identity[0])] = (identity[1], None)
        pending.process_owners[identity] = (row["parent_pid"], row["parent_start_ticks"])
    for kind, key, field in (("process", "pid", "retired_processes"), ("thread", "tid", "thread_retirements")):
        for row in census[field]:
            member = row[key]
            proof = row["proof"]
            state = "Z" if proof in ("group-pidfd-exited", "zombie") else None
            pending.identities[(kind, member)] = (row["start_ticks"], state)
            pending.diagnostic_retirements[(kind, member)] = proof
            if kind == "thread" and (owner := row["thread_owner"]) is not None:
                pending.owners[member] = (owner["tgid"], owner["leader_start_ticks"])
    affected = [("process", pid) for pid in sorted((pids ^ expected) | (leaders ^ expected))]
    affected.extend(("thread", tid) for tid in sorted(tids ^ expected))
    affected.extend(("process", row["pid"]) for row in ancestry)
    reason = "First observer census must record only the admitted waiting bootstrap"
    pending.diagnose(reason, affected)
    raise MembershipReadFailure(reason)


def observe(root, unit, output, holder, duration, *, affinity_policy=None, affinity_launcher=None):
    stock.must(os.geteuid() != 0 and stock.UNIT_NAME.fullmatch(unit) and 10 <= duration <= 86400
               and root != output and not root.is_relative_to(output) and not output.is_relative_to(root),
               "Use a nonprivileged external observer with unique unit and disjoint paths")
    stock.preflight.private_path(root, fresh=True)
    stock.preflight.private_path(output, fresh=True)
    cpus = sorted(os.sched_getaffinity(0))
    stock.must(len(cpus) == 1 and cpus[0] in stock.CPUS
               and stock.preflight.filesystem(root.parent) == stock.preflight.filesystem(output.parent),
               "Observer requires one CPU in the reviewed mask and storage on the arm ext4 device")
    stock.must(affinity_policy in (None, stock.TASKSET_POLICY) and
               (affinity_policy == stock.TASKSET_POLICY) == (affinity_launcher is not None),
               "Explicit inherited affinity requires its reviewed waiting launcher")
    inherited = affinity_policy == stock.TASKSET_POLICY
    self_affinity = stock.lock_taskset(set(cpus)) if inherited else None
    pending = PendingMembers()
    direct = unit_state(unit)
    name = direct["ControlGroup"]
    parsed = PurePosixPath(name)
    stock.must(parsed.is_absolute() and parsed.as_posix() == name and ".." not in parsed.parts and parsed.name == unit
               and stock.INVOCATION_ID.fullmatch(direct["InvocationID"]) and direct["InvocationID"] != "0" * 32,
               "Unexpected kernel group path or systemd invocation ID")
    path = CGROUP / name.lstrip("/")
    info = path.stat()
    scope_limits(path, info.st_dev, info.st_ino, affinity_policy)
    supervisor = process_identity(int(direct["MainPID"]))
    observer = process_identity(os.getpid())
    stock.must(len({supervisor["pid"], observer["pid"], holder["pid"]}) == 3
               and stock.identity_live(holder) and stock.member_group(holder["pid"]) != name
               and stock.member_group(observer["pid"]) != name
               and stock.member_group(supervisor["pid"]) == name
               and (inherited or read_members(path) == {supervisor["pid"]}),
               "Require sole supervisor under observation and live external holder and observer")
    baseline = stock.cgroup_events(path / "memory.events")
    stock.must(not any(baseline.get(key, 0) for key in stock.LIMIT_EVENTS),
               "Trusted transient scope has pre-existing memory limit or OOM events")
    binding = {"schema": stock.OBSERVER_ADMISSION, "unit": unit, "invocation_id": direct["InvocationID"], "group": name,
               "cgroup_device": info.st_dev, "cgroup_inode": info.st_ino, "output": str(output),
               "holder": holder, "supervisor": supervisor, "observer": observer,
               "address_cap_bytes": stock.OBSERVER_ADDRESS_CAP, "observer_cpu": cpus[0]}
    if inherited:
        binding.update(affinity_policy=affinity_policy,
                       observer_affinity_filters=self_affinity["minimum_seccomp_filters"],
                       affinity_launcher_sha256=affinity_launcher["sha256"],
                       affinity_guard_sha256=stock.preflight.checksum(Path(stock.__file__)),
                       cpu_bandwidth=stock.cpu_bandwidth(path))
    pin = None
    known = {(supervisor["pid"], supervisor["start_ticks"])}
    known_threads = set()
    end = monotonic_ns() + duration * stock.NS
    issue = None
    admitted = False
    failure_recorded = False
    root.mkdir(mode=0o700)
    with (root / "observations.jsonl").open("xb") as ledger:
        details = {}
        try:
            if inherited:
                pending.phase = "bootstrap"
                members = pending.processes(path)
                sole_bootstrap(pending, supervisor["pid"], pids=members,
                               reason="Require sole supervisor under observation")
                authenticated_waiting_launcher(supervisor, affinity_launcher)
                main_affinity = stock.locked_threads(supervisor["pid"], set(stock.CPUS), 1,
                                                     start_ticks=supervisor["start_ticks"])
                reason = "Trusted waiting bootstrap must be one locked thread at independent admission"
                sole_bootstrap(pending, supervisor["pid"], pids=members, tids=pending.threads(path), reason=reason)
                stock.must(main_affinity["sampled_threads"] == 1 and main_affinity["vanished_threads"] == 0, reason)
                binding["supervisor_affinity_filters"] = main_affinity["minimum_seccomp_filters"]
            binding.update(stock.clocks())
            pin = stock.preflight.digest(stock.preflight.canonical(binding))
            details = supervised_watch(unit, path, binding, baseline, known, known_threads, pending)
            stock.must(not details["unknown"] and not details["escaped"], "Unexpected process at independent admission")
            if inherited:
                verify_initial_census(pending, details["thread_census"], supervisor["pid"])
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
            if not inherited:
                raise
            issue = str(error) if isinstance(error, stock.SupervisorError) else type(error).__name__
            if isinstance(error, ObservedMembershipViolation):
                details = error.details
            else:
                details = {}
            pending.diagnose(issue)
            publish_watch(root, ledger, pin, issue, details | {"membership_failure": pending.failure})
        else:
            publish_watch(root, ledger, pin, None, details)
            stock.preflight.write_json(root / "admission.json", binding)
            admitted = True
            print(pin, flush=True)
        while stock.identity_live(supervisor) and monotonic_ns() < end:
            sleep(INTERVAL)
            if not stock.identity_live(supervisor):
                break
            if not admitted:
                continue
            details = {}
            try:
                details = supervised_watch(unit, path, binding, baseline, known, known_threads, pending)
                if details["unknown"] or details["escaped"]:
                    issue = issue or "Unknown or migrated process observed"
            except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
                if isinstance(error, ObservedMembershipViolation):
                    details = error.details
                elif isinstance(error, VerifiedShutdown) or (affinity_policy is None and not stock.identity_live(supervisor)):
                    break
                issue = issue or (str(error) if isinstance(error, stock.SupervisorError) else type(error).__name__)
                if pending.failure is not None and not failure_recorded:
                    details["membership_failure"] = pending.failure
                    failure_recorded = True
            publish_watch(root, ledger, pin, issue, details)
    return closure(root, path, binding, pin, known, baseline, issue, known_threads, pending)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("unit")
    parser.add_argument("supervisor_output", type=Path)
    parser.add_argument("--holder-pid", type=int, required=True)
    parser.add_argument("--holder-start-ticks", type=int, required=True)
    parser.add_argument("--timeout-s", type=int, required=True)
    parser.add_argument("--affinity-policy", choices=(stock.TASKSET_POLICY,))
    parser.add_argument("--affinity-launcher", type=Path)
    parser.add_argument("--affinity-launcher-sha256")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        os.environ.update(stock.preflight.THREADS)
        resource.setrlimit(resource.RLIMIT_AS, (stock.OBSERVER_ADDRESS_CAP, stock.OBSERVER_ADDRESS_CAP))
        stock.must((args.affinity_launcher is not None) == (args.affinity_launcher_sha256 is not None),
                   "The waiting launcher path and digest must be supplied together")
        launcher = ({"path": str(args.affinity_launcher), "sha256": args.affinity_launcher_sha256}
                    if args.affinity_launcher is not None else None)
        pin, clean = observe(args.directory, args.unit, args.supervisor_output,
                             {"pid": args.holder_pid, "start_ticks": args.holder_start_ticks}, args.timeout_s,
                             affinity_policy=args.affinity_policy, affinity_launcher=launcher)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Stock observer held ({type(error).__name__}): {error}\n")
    if (args.directory / "admission.json").is_file():
        print(pin)
    return 0 if clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
