"""Hold the host-wide M7 native-work reservation until its owner confirms cleanup."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import socket
import sys


def hold(common_dir, owner, input_stream, output):
    if not common_dir.is_absolute() or not common_dir.is_dir():
        raise ValueError("Supply the existing absolute Git common directory")
    if not owner.strip():
        raise ValueError("Supply a nonempty reservation owner")
    lock = common_dir.resolve(strict=True) / "fw-solver-native.lock"
    lock.mkdir()
    directory_identity = lock.stat()
    path = lock / "owner.json"
    marker = {
        "owner": owner, "host": socket.gethostname(), "pid": os.getpid(),
        "start_utc": datetime.now(timezone.utc).isoformat(),
    }
    encoded = (json.dumps(marker, sort_keys=True) + "\n").encode()
    with path.open("xb") as stream:
        stream.write(encoded)
    marker_identity = path.stat()
    print(json.dumps({"state": "reserved", "path": str(lock), **marker}), file=output, flush=True)
    try:
        for line in input_stream:
            if line.strip() != "release":
                print("Type release after native work and cleanup finish.", file=output, flush=True)
                continue
            if (lock.is_symlink() or path.is_symlink() or not os.path.samestat(lock.stat(), directory_identity)
                    or not os.path.samestat(path.stat(), marker_identity) or path.read_bytes() != encoded):
                raise ValueError("Reservation identity changed. The reservation was preserved.")
            if set(lock.iterdir()) != {path}:
                raise ValueError("Reservation contains unexpected files. The reservation was preserved.")
            path.unlink()
            lock.rmdir()
            print(json.dumps({"state": "released", "path": str(lock)}), file=output, flush=True)
            return 0
    except KeyboardInterrupt:
        pass
    print("Reservation preserved because its owner did not confirm cleanup.", file=output, flush=True)
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("common_dir", type=Path)
    parser.add_argument("owner")
    args = parser.parse_args()

    def interrupted(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    try:
        return hold(args.common_dir, args.owner, sys.stdin, sys.stdout)
    except FileExistsError:
        print("Native reservation already exists. Confirm its status with its owner.", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
