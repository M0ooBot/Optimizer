"""Print the disposable guard child's identity and optionally wait for SIGINT."""

import argparse
import errno
import json
import os
from pathlib import Path
import signal
from threading import Event


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("identity", "cancel"))
    args = parser.parse_args()
    stopping = Event()
    signal.signal(signal.SIGINT, lambda _sig, _frame: stopping.set())
    pid = os.getpid()
    stat_fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    affinity = os.sched_getaffinity(0)
    if affinity != set(range(8)):
        raise ValueError("Unexpected inherited affinity")
    try:
        os.sched_setaffinity(0, affinity)
    except OSError as error:
        if error.errno != errno.EPERM:
            raise
    else:
        raise ValueError("Affinity setter unexpectedly succeeded")
    print(json.dumps(dict(state="ready", pid=pid, start_ticks=int(stat_fields[19]),
                          cgroup=Path(f"/proc/{pid}/cgroup").read_text().strip(),
                          affinity=sorted(affinity), setter="denied")), flush=True)
    if args.mode == "identity":
        if stopping.wait(2):
            return 130
        return 0
    cancelled = stopping.wait(45)
    print(json.dumps({"state": "cancelled" if cancelled else "cancel_not_received", "pid": pid}), flush=True)
    return 130 if cancelled else 3


if __name__ == "__main__":
    raise SystemExit(main())
