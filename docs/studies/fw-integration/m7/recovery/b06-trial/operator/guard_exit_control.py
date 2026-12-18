"""Exercise the actual guard census on a synchronized, disposable child exit."""

import ctypes
import json
import os
from pathlib import Path
import platform
import signal
import sys
from threading import Event, Thread, get_native_id
from time import monotonic, sleep


sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard


def publish(root, name, value):
    temporary = root / f".{name}.tmp"
    guard.record(temporary, value)
    os.link(temporary, root / name)
    temporary.unlink()


def wait_for(predicate, seconds=8):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        value = predicate()
        if value:
            return value
        sleep(0.01)
    raise TimeoutError("Disposable exit control missed its synchronization window")


def child(root, mode):
    if mode == "known":
        wait_for((root / "trigger.json").exists)
        os._exit(0)

    sibling_ready = Event()

    def sibling():
        tid = get_native_id()
        start = guard.identity(tid)[0]
        publish(root, "sibling.json", dict(pid=os.getpid(), tid=tid, start_ticks=start))
        sibling_ready.set()
        try:
            wait_for((root / "release-sibling.json").exists)
        except TimeoutError:
            os._exit(124)
        os._exit(0)

    thread = Thread(target=sibling)
    thread.start()
    guard.require(sibling_ready.wait(4), "Live sibling never became visible")
    wait_for((root / "trigger.json").exists)
    # In this x86-64 Linux disposable child, SYS_exit terminates only the caller.
    # CDLL releases the GIL so the sibling can continue without the group leader.
    ctypes.CDLL(None).syscall(ctypes.c_long(60), ctypes.c_int(0))
    os._exit(125)


def workload(root, mode):
    stopped, sigchld = Event(), Event()
    signal.signal(signal.SIGINT, lambda _sig, _frame: stopped.set())
    signal.signal(signal.SIGCHLD, lambda _sig, _frame: sigchld.set())
    pid = os.fork()
    if pid == 0:
        try:
            child(root, mode)
        finally:
            os._exit(125)
    original = guard.identity(pid)
    guard.require(original is not None and original[1] == os.getpid(), "Disposable child identity was lost")
    publish(root, "child.json", dict(pid=pid, start_ticks=original[0], parent_pid=os.getpid()))
    if mode == "known":
        wait_for(lambda: (root / "retirement-branch.json").exists() or stopped.is_set(), seconds=12)
    else:
        wait_for(stopped.is_set, seconds=12)
        publish(root, "release-sibling.json", {"cooperative_cancel_received": True})
    guard.require(sigchld.wait(8), "Disposable parent did not receive SIGCHLD")
    preview = os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
    waited_pid, status = os.waitpid(pid, 0)
    guard.require((preview.si_pid, preview.si_code, preview.si_status) == (pid, os.CLD_EXITED, 0)
                  and waited_pid == pid and status == 0, "Original disposable child did not have a genuine zero wait")
    publish(root, "original-child-wait.json", dict(pid=pid, start_ticks=original[0], sigchld=True, status=status,
            previously_observed_waitid_status=preview.si_status, cooperative_cancel_received=stopped.is_set()))
    return 130 if stopped.is_set() else 0


def launch_control(root, mode, command):
    original_scope = guard.Scope

    class DisposableScope(original_scope):
        def process_rows(self):
            marker = root / "child.json"
            if (root / "trigger.json").exists() or not marker.is_file():
                return super().process_rows()
            row = json.loads(marker.read_bytes())
            pid, ticks = row["pid"], row["start_ticks"]
            if (pid, ticks) not in self.owned_parents:
                return super().process_rows()
            if mode == "sibling" and not (root / "sibling.json").is_file():
                return super().process_rows()
            member_read = self.read_members
            original = self.known[pid]

            def between_census_and_stat():
                self.read_members = member_read
                members = member_read()
                before = guard.identity(pid)
                guard.require(pid in members and before is not None and before[:2] == (ticks, row["parent_pid"])
                              and before[2] != "Z" and original.fd_pid() == pid and not original.exited(),
                              "Disposable process did not have a verified live generation in the first real census")
                publish(root, "trigger.json", dict(first_census=sorted(members), original_stat=before, pid=pid))
                after = wait_for(lambda: (current if (current := guard.identity(pid)) is not None
                                           and current[:2] == before[:2] and current[2] == "Z"
                                           and (mode != "known" or original.exited()) else None), seconds=2)
                ready = original.exited()
                witness = dict(pid=pid, stat=after, fd_pid=original.fd_pid(), whole_process_ready=ready)
                guard.require(ready == (mode == "known") and witness["fd_pid"] == pid,
                              "Unexpected original pidfd state at the synchronized zombie sample")
                if mode == "sibling":
                    sibling = json.loads((root / "sibling.json").read_bytes())
                    sibling_stat = guard.identity(sibling["tid"])
                    fields = Path(f"/proc/{sibling['tid']}/status").read_text().splitlines()
                    tgid, = [int(line.split()[1]) for line in fields if line.startswith("Tgid:")]
                    guard.require(sibling_stat is not None and sibling_stat[0] == sibling["start_ticks"]
                                  and sibling_stat[2] != "Z" and tgid == pid
                                  and self.stock.member_group(sibling["tid"]) == self.group,
                                  "The same sibling generation did not remain live in the scope")
                    witness["live_sibling"] = sibling
                publish(root, "zombie-observation.json", witness)
                return members

            self.read_members = between_census_and_stat
            try:
                result = super().process_rows()
            except ValueError as error:
                if mode == "sibling" and str(error) == f"Zombie leader has an unready whole-process pidfd for {pid}":
                    publish(root, "retirement-branch.json", dict(rejected=True, reason=str(error), pid=pid))
                raise
            finally:
                self.read_members = member_read
            proof, = [item for item in result[-1] if item["pid"] == pid]
            guard.require(mode == "known" and proof["proof"] == "group-pidfd-exited" and proof["listed_before"]
                          and not proof["listed_after"], "Disposable control did not exercise the exact retirement branch")
            publish(root, "retirement-branch.json", proof)
            return result

    guard.Scope = DisposableScope
    sys.argv = [sys.argv[0], *command]
    return guard.main()


def main():
    role, mode, directory, *command = sys.argv[1:]
    root = Path(directory)
    guard.require(sys.platform == "linux" and platform.machine() == "x86_64" and sys.flags.isolated
                  and sys.dont_write_bytecode and mode in ("known", "sibling")
                  and root.is_absolute() and root.resolve(strict=True) == root, "Use the reviewed disposable Linux scope")
    if role == "guard":
        return launch_control(root, mode, command)
    guard.require(role == "workload" and not command, "Unexpected disposable control role")
    return workload(root, mode)


if __name__ == "__main__":
    raise SystemExit(main())
