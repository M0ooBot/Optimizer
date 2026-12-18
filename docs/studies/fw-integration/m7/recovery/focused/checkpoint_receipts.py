"""Check retained checkpoint resource receipts without probing live capacity."""

from hashlib import sha256

from audit_signed import derive_scope
from native_check import ARMS
from projection import safe_json
from signed_admission import signed_storage_budget
from verify_seed_evidence import DIGEST, STOCK_AVL, contained, json_bytes, numeric, require


MIB = 1024**2
WORKERS = 3
MEMORY_MIB = 7168
AFFINITY = list(range(8))
CPU_SLOTS = len(AFFINITY)
COORDINATOR_MIB = 384
RESOURCE_POLICY = dict(workers=WORKERS, cpu_slots=CPU_SLOTS, math_threads=1, affinity=AFFINITY,
                       worker_memory_mib=MEMORY_MIB - COORDINATOR_MIB, coordinator_memory_mib=COORDINATOR_MIB)


def load(root, name):
    return json_bytes(contained(root, name).read_bytes())


def check_allocated(row):
    fields = ("allocated_bytes", "directory_bytes", "charged_bytes", "files", "directories")
    require(all(type(row[field]) is int and row[field] >= 0 for field in fields)
            and row["charged_bytes"] >= row["allocated_bytes"] >= row["directory_bytes"], "checkpoint_allocation_totals")
    return row["allocated_bytes"], row["charged_bytes"]


def verify_worker_pool(pool, native, caps, policy, peak_pool_bytes, coordinator_bytes, receipt):
    """Reconcile executed slots and jobs against the declared capacity."""
    workers, cpu_slots = policy["workers"], policy["cpu_slots"]
    memory = policy["worker_memory_mib"]
    require(policy == RESOURCE_POLICY and receipt["declared_workers"] == WORKERS, "checkpoint_worker_profile")
    declared_slots = receipt["pool_slot_pids"]
    require(isinstance(declared_slots, list) and len(declared_slots) == len(set(declared_slots)) == workers
            and all(type(pid) is int and pid > 0 for pid in declared_slots), "checkpoint_spawned_worker_slots")
    require(all(type(value) is int and value >= 0 for value in (peak_pool_bytes, coordinator_bytes))
            and peak_pool_bytes + coordinator_bytes <= MEMORY_MIB * MIB, "checkpoint_sampled_memory_ceiling")
    job_roles = {str((role,)): role for role in caps}
    submitted, submit_times, active, finished, slots = {}, {}, {}, {}, set()
    peak_workers = peak_reserved = peak_accounted = 0
    previous = -1.
    cleanup = False
    for event in pool:
        kind = event["event"]
        now = event["at"]
        require(numeric(now) and now >= previous and not cleanup and kind != "pool_attach",
                "checkpoint_pool_event_order")
        previous = now
        if kind == "pool_submit":
            role = job_roles[event["job"]]
            require(role not in submitted and event["cpus"] == 1 and 0 < event["memory_mib"] <= memory,
                    "checkpoint_pool_job_submission")
            submitted[role] = event["memory_mib"]
            submit_times[role] = now
        elif kind == "pool_start":
            role = job_roles[event["job"]]
            slot = event["slot_pid"]
            require(role in submitted and role not in active and role not in finished
                    and slot in declared_slots and slot not in active.values(), "checkpoint_pool_job_start")
            active[role] = slot
            slots.add(slot)
            peak_workers = max(peak_workers, len(active))
            total, reserved, idle = (event[key] for key in ("total_accounted_memory_mib", "reserved_memory_mib",
                                                                  "idle_memory_mib"))
            outstanding, available = (event[key] for key in ("outstanding_host_memory_mib", "available_host_memory_mib"))
            require(event["reserved_cpus"] == len(active) <= min(workers, cpu_slots)
                    and sum(submitted[key] for key in active) <= reserved and idle >= 0
                    and total == reserved + idle <= memory and len(slots) <= workers
                    and 0 <= outstanding <= available, "checkpoint_pool_capacity")
            peak_reserved, peak_accounted = max(peak_reserved, reserved), max(peak_accounted, total)
        elif kind == "pool_finish":
            role = job_roles[event["job"]]
            worker = event["worker_pid"]
            require(role in active and active.pop(role) == event["slot_pid"] and type(worker) is int and worker > 0,
                    "checkpoint_pool_job_completion")
            finished[role] = worker
        elif kind == "pool_cleanup":
            require(not active and submitted.keys() == finished.keys() and event["interrupted"] is False
                    and event["forced"] is False, "checkpoint_pool_clean_exit")
            cleanup = True
    require(cleanup, "checkpoint_pool_missing_cleanup")
    require(all(role in finished and row["worker_pid"] == finished[role]
                for role, attempts in native.items() for row in attempts.values()), "checkpoint_native_pool_worker")
    return dict(declared_workers=workers, spawned_pool_slots=len(declared_slots),
                declared_cpu_slots=cpu_slots, observed_pool_slots=len(slots),
                peak_queue_job_overlap=peak_workers, peak_pool_reserved_mib=peak_reserved,
                peak_pool_accounted_mib=peak_accounted, completed_pool_jobs=len(finished),
                peak_combined_sampled_rss_bytes=peak_pool_bytes + coordinator_bytes), submit_times


def verify_pool_readback(arm_root, resources):
    readback = arm_root / "pool-readback.json"
    require(readback.is_file() and not readback.is_symlink(), "checkpoint_pool_readback_missing")
    recorded = load(arm_root, "pool-readback.json")
    expected = dict(declared_workers=resources["declared_workers"], used_slots=resources["observed_pool_slots"],
                    peak_active_jobs=resources["peak_queue_job_overlap"], cleanup_confirmed=True,
                    peak_reserved_memory_mib=resources["peak_pool_reserved_mib"],
                    peak_accounted_memory_mib=resources["peak_pool_accounted_mib"],
                    started_and_finished=resources["completed_pool_jobs"])
    require(recorded == expected, "checkpoint_pool_readback_disagreement")


def verify_storage(root, arm_root, metadata, preview, ceilings, events, submit_times, calibration_raw=None):
    """Reprice preflight and case admissions against the retained calibrated byte counts."""
    admission = load(root, "signed-admission.json")
    scope = load(root, "storage-scope.json")
    inputs = load(root, "storage-inputs.json")
    before = load(arm_root, "storage-before.json")
    after = load(arm_root, "storage-after.json")
    calibration = admission["calibration"]
    if calibration_raw is None:
        calibration_raw = (safe_json(calibration) + "\n").encode()
    require(len(calibration_raw) <= 65536 and json_bytes(calibration_raw) == calibration
            and sha256(calibration_raw).hexdigest() == admission["calibration_sha256"]
            == metadata["group"]["calibration_sha256"], "checkpoint_calibration_bytes")
    require(calibration["schema"] == "fw-m7-signed-storage-calibration-v1" and calibration["wing"] == metadata["wing"]
            and calibration["avl_sha256"] == STOCK_AVL and calibration["chordwise_panels"] == 12
            and calibration["source_sha256"] and all(DIGEST.fullmatch(value) for value in calibration["source_sha256"]),
            "checkpoint_calibration_scope")
    filesystem = calibration["filesystem"]
    require(type(filesystem["device"]) is int and filesystem["device"] >= 0
            and type(filesystem["fragment_size_bytes"]) is int and filesystem["fragment_size_bytes"] > 0,
            "checkpoint_calibrated_filesystem")
    sizes = {name: calibration[name] for name in ("largest_attempt_bytes", "largest_case_bytes", "input_bytes")}
    arm, stage = metadata["arm"], metadata["stage"]
    signed_caps = derive_scope(preview)[2]
    direct = signed_caps[ARMS[0]]
    require(sum(direct.values()) == 720, "checkpoint_signed_calibration_reference")
    conservative = signed_storage_budget({method: direct for method in ARMS}, **sizes, arm=arm)
    expected_scope = signed_storage_budget(ceilings, **sizes, arm=arm, sign_control=stage == "sign")
    expected_scope["filesystem"] = filesystem
    require(admission["conservative_prestage_estimate"] == conservative
            and admission["exact_scope_estimate"] == (expected_scope if stage == "signed" else None)
            and scope == expected_scope, "checkpoint_exact_storage_scope")
    require(type(admission["free_before_staging"]) is int
            and admission["free_before_staging"] >= conservative["minimum_free_before_staging"], "checkpoint_prestage_reserve")
    reserve = scope["reserve_bytes"]
    estimate = scope["arms"][arm]["estimated_bytes"]
    require(type(before["free_bytes"]) is int and before["free_bytes"] >= before["required_bytes"] == reserve + estimate,
            "checkpoint_arm_admission")

    allocated, charged = zip(*(check_allocated(inputs[key]) for key in ("staged_inputs", "frozen_inputs")), strict=True)
    require(inputs["allocated_bytes"] == sum(allocated) and inputs["charged_bytes"] == sum(charged)
            and inputs["estimate_bytes"] == scope["input_copies_bytes"]
            and inputs["estimate_exceeded"] is (sum(charged) > scope["input_copies_bytes"]),
            "checkpoint_shared_input_allocation")
    allocated_arm, charged_arm = check_allocated(after["arm"])
    require(after["failure"] is None and "measurement_error" not in after and after["reserve_bytes"] == reserve
            and type(after["free_bytes"]) is int and after["free_bytes"] >= reserve and after["reserve_intact"] is True
            and after["shared_inputs_allocated_bytes"] == sum(allocated)
            and after["combined_allocated_bytes"] == sum(allocated) + allocated_arm
            and after["estimate_bytes"] == estimate and after["estimate_exceeded"] is (charged_arm > estimate),
            "checkpoint_arm_storage_close")

    caps = ceilings[arm]
    other_cap = max(caps.values())
    case_bytes, attempt_bytes = scope["estimated_case_bytes"], scope["estimated_attempt_bytes"]
    admitted = set()
    for event in events:
        if event["event"] != "signed_storage_admitted":
            continue
        role = event["case_id"]
        require(role in submit_times and role not in admitted and numeric(event["at"]), "checkpoint_case_storage_event")
        require(event["at"] <= submit_times[role], "checkpoint_storage_after_pool_submit")
        require(event["maximum_starts"] == caps[role] and event["concurrent_cases"] == WORKERS
                and event["other_case_starts"] == other_cap, "checkpoint_inflight_storage_binding")
        required = reserve + WORKERS * case_bytes + (caps[role] + (WORKERS - 1) * other_cap) * attempt_bytes
        require(type(event["free_bytes"]) is int and event["free_bytes"] >= event["required_bytes"] == required,
                "checkpoint_case_admitted_reserve")
        admitted.add(role)
    require(admitted == submit_times.keys(), "checkpoint_missing_storage_admission")
    return dict(calibration_sha256=admission["calibration_sha256"], reserve_bytes=reserve, arm_estimate_bytes=estimate,
                arm_charged_bytes=charged_arm, input_charged_bytes=sum(charged), case_admissions=len(admitted),
                arm_estimate_exceeded=after["estimate_exceeded"], input_estimate_exceeded=inputs["estimate_exceeded"])
