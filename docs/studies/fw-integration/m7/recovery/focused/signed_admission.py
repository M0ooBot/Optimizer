"""Storage admission and failure receipts for the focused signed-roll stage."""

from collections import Counter
from contextlib import contextmanager
import json
import os
import shutil
import stat

from calibrate_signed_storage import allocated, require_calibrated_filesystem
from native_check import ARMS


MiB = 1024**2
GiB = 1024**3


def signed_storage_budget(ceilings, *, largest_attempt_bytes, largest_case_bytes, input_bytes,
                          policy_margin=2, host_reserve_bytes=2 * GiB):
    """Budget the full block using allocated-byte maxima from matched public evidence."""
    values = (largest_attempt_bytes, largest_case_bytes, input_bytes, policy_margin, host_reserve_bytes)
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("Signed-stage storage estimates must be positive integer byte counts and factors")
    if policy_margin < 2 or host_reserve_bytes < 2 * GiB:
        raise ValueError("Require a doubled evidence estimate and separate 2 GiB free host reserve")
    if ceilings.keys() != set(ARMS):
        raise ValueError("Signed-stage storage admission requires all five arms")
    role_set = set(ceilings[ARMS[0]])
    if len(role_set) != 72:
        raise ValueError("Signed-stage storage admission requires the full 72-role closure")
    if any(roles.keys() != role_set or any(type(count) is not int or not 0 <= count <= 12
                                         for count in roles.values())
           or sum(roles.values()) > 720 for roles in ceilings.values()):
        raise ValueError("Signed-stage work exceeds the registered matched-role ceiling")

    # Every arm retains its own evidence. Count shared payloads per attempt even
    # where the object store deduplicates them, and reserve a second input copy.
    attempts = policy_margin * largest_attempt_bytes
    cases = policy_margin * largest_case_bytes
    by_arm = {
        arm: {"estimated_bytes": cases * len(roles) + attempts * sum(roles.values()),
              "starts_bound": sum(roles.values())}
        for arm, roles in ceilings.items()
    }
    shared_input = 2 * input_bytes
    before_staging = host_reserve_bytes + shared_input + sum(row["estimated_bytes"] for row in by_arm.values())
    return dict(arms=by_arm, reserve_bytes=host_reserve_bytes, input_copies_bytes=shared_input,
                minimum_free_before_staging=before_staging,
                estimated_attempt_bytes=attempts, estimated_case_bytes=cases)


def require_case_space(free_bytes, plan, maximum_starts):
    """Check the protected floor again before dispatching one case."""
    if type(maximum_starts) is not int or not 0 <= maximum_starts <= 12:
        raise ValueError("Signed-stage case ceiling is unavailable")
    required = plan["reserve_bytes"] + plan["estimated_case_bytes"] + maximum_starts * plan["estimated_attempt_bytes"]
    if free_bytes < required:
        raise ValueError("Signed-stage storage cannot admit this case without crossing the protected floor")
    return required


def calibrated_free_bytes(plan, destination):
    """Verify the live filesystem before relying on its calibrated free space."""
    if not stat.S_ISDIR(destination.lstat().st_mode):
        raise ValueError("Signed storage destination must be a non-linked directory")
    require_calibrated_filesystem(plan, destination)
    return shutil.disk_usage(destination).free


def measure_private_allocation(root, plan):
    """Count file and directory blocks without following links or crossing devices."""
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Signed allocation root must be a non-linked directory")
    require_calibrated_filesystem(plan, root)
    device = plan["filesystem"]["device"]
    block = plan["filesystem"]["fragment_size_bytes"]
    totals = dict(allocated_bytes=0, directory_bytes=0, charged_bytes=0, files=0, directories=0)
    seen = set()

    def walk(name, info, parent_fd=None):
        identity = info.st_dev, info.st_ino
        if info.st_dev != device:
            raise ValueError("Signed allocation leaves the calibrated filesystem")
        is_directory = stat.S_ISDIR(info.st_mode)
        if not is_directory and not stat.S_ISREG(info.st_mode):
            raise ValueError("Signed allocation contains a link or special file")
        if identity in seen:
            return
        seen.add(identity)
        actual = info.st_blocks * 512
        totals["allocated_bytes"] += actual
        totals["charged_bytes"] += allocated(info, block)
        if not is_directory:
            totals["files"] += 1
            return
        totals["directories"] += 1
        totals["directory_bytes"] += actual
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            opened = os.fstat(fd)
            if (opened.st_dev, opened.st_ino) != identity:
                raise ValueError("Signed allocation directory changed during measurement")
            with os.scandir(fd) as children:
                for child in children:
                    walk(child.name, child.stat(follow_symlinks=False), fd)
        finally:
            os.close(fd)

    walk(root, info)
    return totals


def record_input_allocation(staged, frozen, plan, destination):
    sizes = dict(staged_inputs=measure_private_allocation(staged, plan),
                 frozen_inputs=measure_private_allocation(frozen, plan))
    charged = sum(size["charged_bytes"] for size in sizes.values())
    receipt = dict(**sizes, allocated_bytes=sum(size["allocated_bytes"] for size in sizes.values()),
                   charged_bytes=charged, estimate_bytes=plan["input_copies_bytes"],
                   estimate_exceeded=charged > plan["input_copies_bytes"])
    durable_receipt(destination, receipt)
    return receipt


@contextmanager
def record_arm_storage(output, plan, arm, required, inputs):
    free = calibrated_free_bytes(plan, output)
    durable_receipt(output / "storage-before.json", dict(free_bytes=free, required_bytes=required))
    failure = None
    try:
        if free < required:
            raise ValueError("Private evidence storage changed during focused preflight")
        yield
    except BaseException as error:
        failure = type(error).__name__
        raise
    finally:
        try:
            usage = measure_private_allocation(output, plan)
            free = calibrated_free_bytes(plan, output)
        except (OSError, ValueError) as error:
            durable_receipt(output / "storage-after.json", dict(
                failure=failure, measurement_error=type(error).__name__,
            ))
            if failure is None:
                raise
        else:
            reserve = plan["reserve_bytes"]
            estimate = plan["arms"][arm]["estimated_bytes"]
            durable_receipt(output / "storage-after.json", dict(
                failure=failure, free_bytes=free, reserve_bytes=reserve, reserve_intact=free >= reserve,
                arm=usage, shared_inputs_allocated_bytes=inputs["allocated_bytes"],
                combined_allocated_bytes=usage["allocated_bytes"] + inputs["allocated_bytes"],
                estimate_bytes=estimate, estimate_exceeded=usage["charged_bytes"] > estimate,
            ))
            if failure is None and free < reserve:
                raise ValueError("Signed block crossed its protected storage floor")


def durable_receipt(destination, receipt):
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, sort_keys=True, separators=(",", ":"), allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


@contextmanager
def record_pool_exit(make_pool, ledger, destination, *, reservation):
    """Retain cleanup and resource evidence even when the queue or admission raises."""
    pool = None
    failure = None
    try:
        pool = make_pool()
        with pool:
            yield pool
    except BaseException as error:
        failure = type(error).__name__
        raise
    finally:
        events = list(pool.events) if pool is not None else []
        cleanup_confirmed = any(event["event"] == "pool_cleanup" for event in events)
        drain_failure = None
        try:
            ledger.drain()
            if cleanup_confirmed:
                ledger.account_group_cleanup()
        except BaseException as error:
            drain_failure = type(error).__name__
            if failure is None:
                raise
        finally:
            receipt = dict(
                reservation=reservation, controller_pid=os.getpid(), failure=failure,
                drain_failure=drain_failure, pool_created=pool is not None, cleanup_confirmed=cleanup_confirmed,
                pool_events=events, peak_rss_bytes=pool.peak_rss_bytes if pool is not None else None,
                peak_idle_rss_bytes=pool.peak_idle_rss_bytes if pool is not None else None,
                native_events=dict(Counter(event["event"] for event in ledger.events
                                           if event["event"] in ("native_started", "native_finished"))),
            )
            durable_receipt(destination, receipt)
