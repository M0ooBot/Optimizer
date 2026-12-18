"""Solver-free checkpoint contract and one-arm dispatch controls."""

from contextlib import nullcontext
import json
import os
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import native_check as runner
import signed_admission as admission
from calibrate_signed_storage import filesystem_binding
from signed_admission import GiB, signed_storage_budget


def argv(stage):
    args = [
        "b06", stage, "out", "--reservation", "reservation", "--reservation-owner", "operator",
        "--avl", "stock", "--flow5", "flow5", "--flow5-library", "library",
        "--model-sha256", "a" * 64,
    ]
    if stage == "sign":
        args.extend(("--bundle", "exchange"))
    return args


@pytest.mark.parametrize("stage", ["signed", "sign"])
def test_checkpoint_needs_explicit_finite_deadline_and_calibration(stage):
    args = argv(stage)
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--arm", runner.ARMS[0], "--timeout", "600"])
    args.extend(("--execute", "--signed-calibration", "cal", "--signed-calibration-sha256", "b" * 64))
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--arm", runner.ARMS[0]])
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--arm", runner.ARMS[0], "--timeout", "5401"])
    _, parsed = runner.parse_args([*args, "--arm", runner.ARMS[0], "--timeout", "5400"])
    assert (parsed.arm, parsed.timeout) == (runner.ARMS[0], 5400)
    _, ordinary = runner.parse_args(args)
    assert ordinary.arm is None and ordinary.timeout == 600


def test_seed_cannot_be_recast_as_checkpoint():
    args = argv("seed")
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--arm", runner.ARMS[0], "--timeout", "600", "--execute"])
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--signed-calibration", "cal", "--signed-calibration-sha256", "b" * 64, "--execute"])
    _, parsed = runner.parse_args([*args, "--execute"])
    assert parsed.arm is None and parsed.timeout == 600


def test_storage_prices_one_arm_but_validates_all_exact_sign_caps():
    size = dict(largest_attempt_bytes=4096, largest_case_bytes=4096, input_bytes=4096)
    caps = {arm: {"first": 12, "second": 3 if "powered" in arm else 12} for arm in runner.ARMS}
    full = signed_storage_budget(caps, **size, sign_control=True)
    single = signed_storage_budget(caps, **size, sign_control=True, arm=runner.ARMS[2])
    assert set(single["arms"]) == {runner.ARMS[2]}
    assert single["arms"][runner.ARMS[2]]["starts_bound"] == 15
    assert single["minimum_free_before_staging"] == (
        full["minimum_free_before_staging"] - sum(row["estimated_bytes"] for arm, row in full["arms"].items()
                                                 if arm != runner.ARMS[2])
    )
    caps[runner.ARMS[-1]]["unknown"] = 3
    with pytest.raises(ValueError, match="matched-role"):
        signed_storage_budget(caps, **size, sign_control=True, arm=runner.ARMS[2])


def test_group_matches_across_arms_and_holders_but_binds_deadline_and_stage():
    args = SimpleNamespace(stage="sign", wing="b06", timeout=5400, arm=runner.ARMS[0],
                           signed_calibration_sha256="c" * 64)
    binding = dict(request={"name": "screen"}, mission_sha256="d" * 64, model="a" * 64, models={"vsm": {}},
                   snapshot={"intent": "e" * 64}, input_hashes={"intent": "e" * 64}, affinity=[0, 1],
                   memory_mib=12288, reservation={"pid": 11},
                   resource_policy=runner.focused_resources(SimpleNamespace(workers=None), {0, 1}, 12288, 12288))
    configurations = {arm: dict(id=arm, fingerprint=f"{index:064x}") for index, arm in enumerate(runner.ARMS)}
    baseline = {"pairs": []}
    first = runner.checkpoint_binding(args, binding, {"cases": ["first"]}, configurations, baseline, runner.checkpoint_sources(args.stage))
    args.arm = runner.ARMS[1]
    binding["reservation"] = {"pid": 35}
    second = runner.checkpoint_binding(args, binding, {"cases": ["first"]}, configurations, baseline, runner.checkpoint_sources(args.stage))
    assert first["group"] == second["group"] and first["group_sha256"] == second["group_sha256"]
    assert first["attempt_id"] != second["attempt_id"] and first["holder_sha256"] != second["holder_sha256"]
    assert second["configuration"] == configurations[args.arm]
    assert second["group"]["baseline_sha256"] == runner.canonical_digest(baseline)

    def next_digest():
        return runner.checkpoint_binding(args, binding, {"cases": ["first"]}, configurations, baseline, runner.checkpoint_sources(args.stage))["group_sha256"]

    args.timeout = 5300
    assert next_digest() != second["group_sha256"]
    args.timeout = 5400
    binding["snapshot"]["intent"] = "0" * 64
    assert next_digest() != second["group_sha256"]
    binding["snapshot"]["intent"] = "e" * 64
    args.stage = "signed"
    assert next_digest() != second["group_sha256"]

    args.stage = "sign"
    result = runner.focused_result(args, binding["mission_sha256"], {"first"}, {args.arm: {}},
                                   checkpoint=second, worker_identity="3" * 64)
    assert set(result["arms"]) == {args.arm} and "comparisons" not in result
    assert result["worker_mission_identity"] == "3" * 64


@pytest.mark.parametrize(("stage", "outcome"), [
    ("signed", "complete"), ("sign", "complete"), ("sign", "deadline"),
    ("signed", "wrong_worker"), ("signed", "wrong_group"),
])
def test_exact_scope_preflight_dispatches_only_chosen_arm(stage, outcome, tmp_path, monkeypatch):
    from planeopt import fingerprint, fw_m5_pool, fw_successor_routine_bindings as bindings
    from planeopt import fw_successor_optional, fw_successor_routine_plan, fw_successor_routine_service, fw_successor_service
    from planeopt import mvp_evaluate, mvp_screen_service, mvp_server
    import audit_signed

    # Access the existing helper imports with test doubles. No checked-out assets are read.
    monkeypatch.syspath_prepend(str(runner.REPO / "tools"))
    monkeypatch.syspath_prepend(str(runner.HERE.parent))
    import fw_m7_faults
    import fw_m7_workflow
    import replay_baseline

    arm = runner.ARMS[3]
    args = SimpleNamespace(wing="b06", stage=stage, arm=arm, execute=True, timeout=5400,
                           reservation=tmp_path / "lock", reservation_owner="operator", git="unused",
                           output=tmp_path / "attempt", avl=tmp_path / "never-avl", flow5=None,
                           flow5_library=(), model_sha256="a" * 64, signed_calibration_sha256="b" * 64,
                           bundle=tmp_path / "nominal" if stage == "sign" else None,
                           workers=3, memory_mib=7168,
                           expected_group_sha256="0" * 64 if outcome == "wrong_group" else None)
    codes = ["warm-expected.launch.initial.level"]
    if stage == "signed":
        codes = [f"launch.{speed}.{mode}.roll.{sign}.{edge}" for speed in (8, 10)
                 for mode in ("off", "level", "full", "steady") for sign in (-1, 1)
                 for edge in ("low", "nominal", "high")]
    mission = {"wing": "example"}
    mission_sha = runner.canonical_digest(mission)
    prerequisites = [f"prerequisite.{i}" for i in range(24)] if stage == "signed" else []
    case_roster = {*codes, *prerequisites}
    roster = [
        dict(id=code, seed=None, phase="roll" if stage == "signed" and code in codes else "launch",
             sign=-1 if ".-1." in code else 1, edge=code.rsplit(".", 1)[-1],
             condition={"speed_m_s": 8 if ".8." in code else 10})
        for code in sorted(case_roster)
    ]
    planned = [dict(case_id=row["id"], category=row["phase"], condition=row["condition"],
                    gap=None, depends_on=prerequisites if row["phase"] == "roll" else [],
                    max_native_invocations=9 if row["phase"] == "roll" else 12)
               for row in roster]
    ceilings = {config: {item["case_id"]: item["max_native_invocations"] for item in planned}
                for config in runner.ARMS}
    configurations = {key: dict(id=key, fingerprint=runner.digest(key.encode())) for key in runner.ARMS}
    preview = dict(cases=[{"case_id": "geometry"}, *planned], configuration=configurations[runner.ARMS[0]],
                   plan_fingerprint_input={"mission_sha256": mission_sha})
    request = dict(arguments=dict(design_folder="wing", mission_declaration={}))
    plan = SimpleNamespace(mission=mission, roster=roster, preview={"cases": planned})

    def fake_stage(_git, path):
        (path / "designs/wing").mkdir(parents=True)
        (path / "intake.json").write_text("{}")

    def fake_storage(opts, *_args):
        fs = filesystem_binding(opts.output)
        return {"largest_attempt_bytes": 4096, "largest_case_bytes": 4096, "input_bytes": 4096}, fs

    def fake_case(dispatched_plan, scope, _policy, options, output, seconds, _lease, **extra):
        assert dispatched_plan is plan and scope == case_roster
        assert options["configuration"] == arm and seconds == 5400
        checkpoint = json.loads((output.parent / "checkpoint.json").read_bytes())
        assert set(extra["signed_storage"]["arms"]) == {arm}
        assert extra["worker_policy"]["workers"] == 3 and extra["worker_policy"]["worker_memory_mib"] == 6784
        run_id = extra["worker_mission_run_id"]
        assert run_id == checkpoint["worker_mission_run_id"] == "focused-" + checkpoint["attempt_id"]
        if outcome == "deadline":
            raise TimeoutError("mocked arm deadline")
        identity_data = dict(run_id=run_id if outcome != "wrong_worker" else "focused-" + "0" * 32)
        worker_mission = dict(identity_data=identity_data, identity=runner.canonical_digest(identity_data))
        return SimpleNamespace(mission=worker_mission, allowance={"avl_points": sum(ceilings[arm].values())},
                               work={}, peak_rss_bytes=0, coordinator_rss_bytes=0, wall_s=0.)

    mocked_invoke = Mock(side_effect=fake_case)
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "example").write_text("{}")
    lease = "abcd", "file", json.dumps({"holder_pid": os.getpid()}), os.getpid()
    monkeypatch.setattr(fw_m7_faults, "require_reservation", lambda *_args: lease)
    monkeypatch.setattr(fw_m7_workflow, "stage_b06", fake_stage)
    monkeypatch.setattr(runner, "read_seals", lambda *_args: (request, preview))
    monkeypatch.setattr(audit_signed, "derive_scope", lambda _preview: (set(codes), case_roster, ceilings, set(prerequisites)))
    monkeypatch.setattr(runner, "signed_storage_plan", fake_storage)
    monkeypatch.setattr(runner.os, "sched_getaffinity", lambda _pid: set(range(8)))
    monkeypatch.setattr(tempfile, "tempdir", None)
    monkeypatch.setenv("LD_LIBRARY_PATH", "")
    monkeypatch.setattr(fingerprint, "_package_digest", lambda: bytes.fromhex("a" * 64))
    monkeypatch.setattr(fingerprint, "require_unchanged_package", lambda: None)
    monkeypatch.setattr(fw_m5_pool, "memory_capacity_mib", lambda: (16000, 16000))
    monkeypatch.setattr(bindings, "native_bindings", lambda _config: {
        "avl": {"path": "never"}, "flow5": {"worker": {"path": "unused"}, "libraries": {}},
    })
    monkeypatch.setattr(bindings, "check_binaries", lambda _native: None)
    monkeypatch.setattr(bindings, "model_bindings", lambda: {"vsm": {"status": "unavailable"}})
    monkeypatch.setattr(fw_successor_routine_plan, "plan_routine", lambda *_args, **_kwargs: plan)
    monkeypatch.setattr(fw_successor_optional, "plan_optional", lambda *_args: plan)
    monkeypatch.setattr(fw_successor_routine_service, "_configuration", lambda name, *_args: configurations[name])
    monkeypatch.setattr(fw_successor_service, "_capture_snapshot", lambda *_args: (
        snapshot, snapshot, {"file": "test"}, lambda: None,
    ))
    monkeypatch.setattr(mvp_server, "input_snapshot", lambda: nullcontext(snapshot))
    monkeypatch.setattr(mvp_evaluate, "_read_bound_inputs", lambda *_args: SimpleNamespace(hashes={"intent": "test"}))
    monkeypatch.setattr(mvp_screen_service, "_snapshot_hashes", lambda _snapshot: {"file": "test"})
    monkeypatch.setattr(runner, "diagnostics_for_worker", lambda *_args: {})
    monkeypatch.setattr(runner, "invoke_cases", mocked_invoke)
    monkeypatch.setattr(runner, "project", lambda *_args, **_kwargs: {"fixture": True})
    monkeypatch.setattr("signed_admission.shutil.disk_usage", lambda _path: SimpleNamespace(free=8 * GiB))
    history = dict(pairs=[dict(pitch_residual_crossings=[{
        "arms": {"d": {"case_id": codes[0]}, "r": {"case_id": codes[0]}},
    }])])
    monkeypatch.setattr(replay_baseline, "replay", lambda *_args: history)

    errors = {"deadline": (TimeoutError, "mocked arm deadline"),
              "wrong_worker": (ValueError, "Worker mission identity differs"),
              "wrong_group": (ValueError, "operator-pinned digest")}
    if outcome in errors:
        kind, reason = errors[outcome]
        with pytest.raises(kind, match=reason):
            runner.run(args)
        assert not (args.output / "compact.json").exists()
        result = None
    else:
        result = runner.run(args)
        assert set(result["arms"]) == {arm} and result["schema"] == "fw-m7-focused-checkpoint-v1"
        assert result["worker_mission_run_id"] == "focused-" + result["attempt_id"]
    assert mocked_invoke.call_count == (0 if outcome == "wrong_group" else 1)
    if outcome == "wrong_group":
        refusal = json.loads((args.output / "group-expectation.json").read_bytes())
        assert refusal["matches"] is False and not (args.output / arm).exists()
    scope = json.loads((args.output / "scope.json").read_bytes())
    assert scope["ceilings"] == ceilings and scope["requested"] == sorted(codes)
    assert scope["cases"] == sorted(case_roster)
    assert json.loads((args.output / "bound_mission.json").read_bytes()) == mission
    checkpoint = json.loads((args.output / "checkpoint.json").read_bytes())
    assert checkpoint["group"]["baseline_sha256"] == (runner.canonical_digest(history) if stage == "sign" else None)
    assert checkpoint["group"]["scope_sha256"] == runner.canonical_digest(scope)
    if result is not None:
        assert result["attempt_id"] == checkpoint["attempt_id"]
    with pytest.raises(FileExistsError):
        runner.run(args)
    assert mocked_invoke.call_count == (0 if outcome == "wrong_group" else 1)

    if stage == "sign" and outcome == "complete":
        args.output = tmp_path / "new-attempt"
        args.expected_group_sha256 = checkpoint["group_sha256"]
        subsequent = runner.run(args)
        pin = json.loads((args.output / "group-expectation.json").read_bytes())
        assert pin == dict(expected_sha256=checkpoint["group_sha256"], actual_sha256=subsequent["group_sha256"],
                           matches=True)
        assert subsequent["attempt_id"] != checkpoint["attempt_id"]
        assert subsequent["worker_mission_run_id"] != checkpoint["worker_mission_run_id"]


def test_explicit_three_worker_memory_policy_is_fixed_and_denies_pressure():
    items = argv("signed") + ["--execute", "--arm", runner.ARMS[0], "--timeout", "5400",
                             "--signed-calibration", "cal", "--signed-calibration-sha256", "b" * 64]
    _, args = runner.parse_args([*items, "--workers", "3", "--memory-mib", "7168",
                                 "--expected-group-sha256", "1" * 64])
    assert args.expected_group_sha256 == "1" * 64
    policy = runner.focused_resources(args, set(range(8)), 12288, 7168)
    assert policy == dict(workers=3, cpu_slots=8, math_threads=1, affinity=list(range(8)),
                          worker_memory_mib=6784, coordinator_memory_mib=384)
    assert runner.focused_resources(args, set(range(8)), 7168, 5760) == policy
    with pytest.raises(ValueError, match="below the fixed"):
        runner.focused_resources(args, set(range(8)), 7167, 7167)
    with pytest.raises(ValueError, match="cannot admit all focused work claims"):
        runner.focused_resources(args, set(range(8)), 7168, 5759)
    with pytest.raises(ValueError, match="full CPU affinity"):
        runner.focused_resources(args, set(range(7)), 12288, 12288)
    with pytest.raises(SystemExit):
        runner.parse_args([*items, "--workers", "3", "--memory-mib", "5700"])
    with pytest.raises(SystemExit):
        runner.parse_args([*items, "--workers", "3"])


def test_checkpoint_syncs_raw_outputs_and_directories_before_publication(tmp_path, monkeypatch):
    root = tmp_path / "checkpoint"
    raw = root / "arm/objects"
    raw.mkdir(parents=True)
    for path in (root / "scope.json", root / "arm/worker-events", raw / "native"):
        path.write_text("evidence")
    event_paths = []
    sync = os.fsync

    def observe(fd):
        event_paths.append(os.readlink(f"/proc/self/fd/{fd}"))
        sync(fd)

    monkeypatch.setattr(admission.os, "fsync", observe)
    admission.publish_checkpoint(root, {"schema": "checkpoint"})
    assert json.loads((root / "compact.json").read_bytes()) == {"schema": "checkpoint"}
    marker_position = event_paths.index(str(root / "compact.pending.json"))
    before = event_paths[:marker_position]
    assert {str(root), str(root.parent), str(root / "arm"), str(raw), str(raw / "native"),
            str(root / "scope.json"), str(root / "arm/worker-events")} <= set(before)
    assert before.index(str(raw / "native")) < before.index(str(raw)) < before.index(str(root / "arm"))
    event_paths.clear()
    admission.record_checkpoint_failure(root, "diagnostic")
    assert event_paths == [str(root / "failure.txt"), str(root)]


@pytest.mark.parametrize("failure", ["raw_file", "completion_directory"])
def test_sync_failure_preserves_evidence_without_success_marker(tmp_path, monkeypatch, failure):
    root = tmp_path / "checkpoint"
    root.mkdir()
    raw = root / "native"
    raw.write_text("retained")
    sync = os.fsync
    failed = False

    def fail_once(fd):
        nonlocal failed
        path = os.readlink(f"/proc/self/fd/{fd}")
        if not failed and ((failure == "raw_file" and path == str(raw)) or
                           (failure == "completion_directory" and path == str(root)
                            and (root / "compact.json").exists())):
            failed = True
            raise OSError("simulated fsync failure")
        sync(fd)

    monkeypatch.setattr(admission.os, "fsync", fail_once)
    with pytest.raises(admission.CheckpointSyncError):
        admission.publish_checkpoint(root, {"schema": "checkpoint"})
    assert failed and raw.read_text() == "retained" and not (root / "compact.json").exists()
    if failure == "completion_directory":
        assert (root / "compact.pending.json").is_file()
    admission.record_checkpoint_failure(root, "sync error")
    assert (root / "failure.txt").read_text() == "sync error"
