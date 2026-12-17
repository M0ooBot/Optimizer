"""Storage admission and failure receipts for the focused signed-roll stage."""

from contextlib import contextmanager
import json
import os
from collections import Counter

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
