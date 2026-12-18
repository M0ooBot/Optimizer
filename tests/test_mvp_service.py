import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from time import perf_counter, sleep

import psutil
import pytest
import yaml

import planeopt
from planeopt import fingerprint, mvp_evaluate
from planeopt.mvp_candidate import read_candidate, spar_verdict
from planeopt.mvp_evaluate import _source_git, empty_mass_check, evaluate
from planeopt.mvp_inputs import ComponentMass, MassResult, read_workbook
from planeopt.mvp_server import compare, evidence_plot, save_run, server

REPO = Path(__file__).resolve().parents[1]
CATALOG = REPO / "data" / "catalog"
PROFILE = ((1., 0.), (.5, .08), (0., 0.), (.5, -.08), (1., 0.))
SPAR_CHECKS = ("straight", "through_all_joints", "tip_engagement", "wall_clearance", "print_height")


def server_parameters(*arguments, env=None):
    """MCP stdio parameters that run the study server on the planeopt this test imported.

    MCP gives its child only a few variables, such as HOME and PATH. Without
    PYTHONPATH the server would import whatever planeopt the interpreter's
    site-packages names, which can be another checkout.
    """
    from mcp import StdioServerParameters

    source = Path(planeopt.__file__).resolve().parents[1]
    return StdioServerParameters(
        command=sys.executable, args=["-m", "planeopt.mvp_server", *arguments],
        env={**(env or {}), "PYTHONPATH": str(source)}, cwd=source,
    )


def assert_server_source(record):
    """The server that wrote the record ran the planeopt source under test."""
    package = Path(planeopt.__file__).resolve().parent
    assert record["provenance"]["model_sha256"] == fingerprint._package_digest().hex()
    assert record["provenance"]["source_git"] == _source_git(package)


def _write_json(path, data):
    data = json.dumps(data).encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def design(tmp_path):
    folder = tmp_path / "study"
    (folder / "geometry").mkdir(parents=True)
    for name in ("intent.yaml", "workbook.xlsx"):
        shutil.copyfile(REPO / "designs" / "sae-adv-2027" / name, folder / name)
    return folder


def test_null_pack_capacity_leaves_the_installation_check_open(design, tmp_path):
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog, ignore=shutil.ignore_patterns("sources"))
    intent = yaml.safe_load((design / "intent.yaml").read_bytes())
    pack = catalog / f"{read_workbook(design / 'workbook.xlsx', intent).parts['battery'].catalog_id}.json"
    entry = json.loads(pack.read_text(encoding="utf-8"))
    pack.write_text(json.dumps(entry | {"capacity_mah": None}), encoding="utf-8")
    result = evaluate(design, "pending", None, None, catalog)
    rows = [requirement for requirement in result["requirements"].values()
            if f"Catalog battery '{entry['id']}' lacks capacity_mah" in str(requirement["reason"])]
    assert rows and {requirement["status"] for requirement in rows} <= {"open", "cannot assess"}


def _candidate(design, revision="sampled"):
    folder = design / "geometry" / revision
    folder.mkdir()

    def section(x, y, z, chord):
        return dict(le_mm=[x, y, z], chord_mm=chord, chord_axis=[0, 0, -1],
                    up_axis=[0, 1, 0], profile=PROFILE)

    sections = {
        "wing": [[0, section(0, 0, 0, 260)], [700, section(-700, 30, -50, 210)]],
        "tail": [[0, section(0, 30, -600, 180)], [350, section(-300, 210, -650, 140)]],
    }
    digest = _write_json(folder / "sections.json", sections)
    manifest = dict(
        schema_version=1, revision=revision, source_revision="wb-source",
        sections_sha256=digest, tail_type="v_tail", datum_offset_xyz_m=[.12, 0, .03],
        wing_key="wing", tail_key="tail",
    )
    _write_json(folder / "candidate.json", manifest)
    return folder, manifest


def test_mvp_service_stdio_writes_immutable_evidence(design):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    _candidate(design)
    _candidate(design, "uninstalled")
    input_files = [path for path in design.rglob("*") if path.is_file()]
    initial_inputs = {path: path.read_bytes() for path in input_files}

    async def exercise():
        params = server_parameters("--designs-root", str(design.parent), "--catalog", str(CATALOG))
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=30)) as client:
                await client.initialize()
                assert {tool.name for tool in (await client.list_tools()).tools} == {
                    "evaluate_candidate", "verify_finalist_export", "compare_candidates",
                    "screen_candidate_cg", "screen_design", "get_evaluation", "list_investigations", "investigate",
                    "get_mission_stability", "list_results", "get_design_geometry", "get_plot",
                    "get_spanwise_data", "get_operating_point", "get_solver_diagnostics",
                    "compare_distributions", "get_raw_solver_output",
                }

                async def call(tool, **inputs):
                    result = await client.call_tool(tool, dict(design_folder=design.name, **inputs))
                    assert not result.isError, result.content
                    return result.structuredContent

                typo = await client.call_tool("evaluate_candidate", {
                    "design_folder": design.name, "candidate_revision": "smapled",
                })
                assert typo.isError and "Unknown candidate revision" in str(typo.content)
                assert not (design / "runs").exists()
                first = await call("evaluate_candidate", candidate_revision="pending",
                                   predicted_payload_lb=1.5, include_detail=True)
                second = await call("evaluate_candidate", candidate_revision="uninstalled")
                first_path = design / "runs" / first["run_id"] / "result.json"
                original = first_path.read_bytes()
                comparison = await call("compare_candidates",
                                        evaluation_ids=[first["run_id"], second["run_id"]])
                sampled = await call("evaluate_candidate", candidate_revision="sampled",
                                     include_detail=True)
                sample_report = await call("compare_candidates",
                                           evaluation_ids=[first["run_id"], sampled["run_id"]])
                return first, second, comparison, sampled, sample_report, first_path, original

    first, second, comparison, sampled, sample_report, first_path, original = asyncio.run(exercise())
    assert first["prediction_lb"] == 1.5
    assert first["prediction_disagrees_by_factor_of_two"] is None
    assert set(first["requirements"]) == {f"R{i}" for i in range(1, 12)}
    assert first["payload"]["expected_lb"] is second["payload"]["expected_lb"] is None
    assert {"non_monotonic_scan", "failing_interval", "failing_must", "unassessed_sample"} <= second["payload"].keys()
    assert comparison["revisions"] == ["pending", "uninstalled"]
    assert {r["status"] for r in comparison["requirements"]["R8"]} == {"cannot assess"}
    html_path = Path(comparison["html"])
    assert html_path.parent == design / "runs" / comparison["run_id"]
    html = html_path.read_text(encoding="utf-8")
    assert all(name in html for name in ("pending", "uninstalled", "Evidence unavailable"))
    assert original == first_path.read_bytes()
    assert initial_inputs == {path: path.read_bytes() for path in input_files}
    assert Path(comparison["result"]) == html_path.parent / "result.json"
    saved = json.loads(Path(comparison["result"]).read_text(encoding="utf-8"))
    assert saved["comparison_conditions"] == first["comparison_conditions"]
    assert comparison["payload_comparisons"] == saved["payload_comparisons"]

    for record in (first, sampled):
        assert_server_source(record)
    pending_provenance = first["provenance"]
    sampled_provenance = sampled["provenance"]
    assert sampled_provenance["model_sha256"] == sampled["comparison_conditions"]["model_digest"]
    assert sampled_provenance["solver_versions"] == sampled["comparison_conditions"]["solver_versions"]
    assert pending_provenance["model_settings"] == sampled_provenance["model_settings"]
    model = sampled_provenance["model_settings"]
    assert model["lifting_line"] == {
        "spanwise_resolution": 4, "vortex_core_radius": 1e-6, "neuralfoil_model_size": "medium",
    }
    assert model["stall"]["nominal_section_factor"] == 1.
    assert model["avl"]["wing_target_strips_per_half"] == 24
    assert model["mass_search"] == {"payload_coarse_intervals": 8, "mass_tolerance_kg": .001}
    references = sampled_provenance["reference_dimensions"]
    plane = read_candidate(design / "geometry" / "sampled").airplane
    for field, attr in (("area_m2", "s_ref"), ("chord_m", "c_ref"), ("span_m", "b_ref")):
        assert references[field] == pytest.approx(float(getattr(plane, attr)))
        assert pending_provenance["reference_dimensions"][field] is None
    assert references["coordinate_axes"] == {"x": "aft", "y": "right", "z": "up"}
    assert "[x, y, z] CG" in references["moment_reference_convention"]
    assert json.loads(first_path.read_text(encoding="utf-8"))["provenance"] == pending_provenance
    sampled_path = design / "runs" / sampled["run_id"] / "result.json"
    assert json.loads(sampled_path.read_text(encoding="utf-8"))["provenance"] == sampled_provenance

    assert sampled["payload"]["status"] == "cannot assess"
    assert sampled["geometry_fidelity"]["wing"]["status"] == "cannot assess"
    assert sampled["geometry_fidelity"]["wing"]["max_guide_interval_mm"] == 700
    assert sampled["mass_cases"]["empty"]["cg_xyz_m"] is None
    sample_html = Path(sample_report["html"]).read_text(encoding="utf-8")
    assert "Planform for sampled" in sample_html
    assert "data:image/png;base64," in sample_html
    assert sampled["requirements"]["R8"]["status"] == "cannot assess"
    esc = sampled["catalog_mass_differences"]["esc_left"]
    assert esc["applied"] == "catalog"
    assert esc["workbook_kg"]["high"] == pytest.approx(.018)
    assert esc["catalog_kg"]["high"] == pytest.approx(.01575)
    assert len(sampled["plots"]["planform"]) == 4
    assert sampled["plots"]["planform"][0]["x_m"][0] == pytest.approx(.12)
    for name in ("workbook.xlsx", "intent.yaml", "candidate.json", "sections.json"):
        source = design if name in ("workbook.xlsx", "intent.yaml") else design / "geometry" / "sampled"
        original_bytes = (source / name).read_bytes()
        assert sampled["input_hashes"][name] == hashlib.sha256(original_bytes).hexdigest()
        snapshot = design / "runs" / sampled["run_id"] / "inputs"
        frozen = snapshot / "designs" / design.name / source.relative_to(design) / name
        assert frozen.read_bytes() == original_bytes
    assert {p.name: p.read_bytes() for p in (snapshot / "catalog").glob("*.json")} == {
        p.name: p.read_bytes() for p in CATALOG.glob("*.json")
    }


def test_source_git_follows_tracked_package_and_checks_source_dirtiness(tmp_path, monkeypatch):
    if shutil.which("git") is None:
        pytest.skip("git is unavailable")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init")
    package = tmp_path / "src" / "planeopt"
    package.mkdir(parents=True)
    module = package / "mvp_evaluate.py"
    module.write_text("# source")
    git("add", "src")
    git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "fixture")
    commit = git("rev-parse", "HEAD")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "missing"))
    installed = tmp_path / "site-packages" / "planeopt"
    installed.mkdir(parents=True)
    shutil.copyfile(module, installed / module.name)
    assert _source_git(installed) is None
    assert _source_git(package) == {"commit": commit, "package_dirty": False}
    module.write_text("# changed")
    assert _source_git(package) == {"commit": commit, "package_dirty": True}


def test_service_commands_never_inherit_the_protocol_stdin(tmp_path):
    """The MCP server reads requests from stdin, so its helper commands must not inherit it.

    Stand-ins read stdin to its end. With the server's open protocol pipe they would
    wait until the timeout and report nothing.
    """
    if sys.platform == "win32":
        pytest.skip("The stand-in commands are POSIX shell scripts")
    commands = tmp_path / "bin"
    commands.mkdir()
    for name, output in (("git", "0123abcd"), ("nvidia-smi", "Stand-in GPU")):
        path = commands / name
        path.write_text(f"#!/bin/sh\ncat > /dev/null\necho {output}\n", encoding="utf-8")
        path.chmod(0o755)
    script = (
        "import json, pathlib, planeopt\n"
        "from planeopt.mvp_evaluate import _source_git\n"
        "from planeopt.mvp_runtime import _nvidia_accelerator_models\n"
        "print(json.dumps([_source_git(pathlib.Path(planeopt.__file__).parent), _nvidia_accelerator_models()]),"
        " flush=True)\n"
    )
    environment = {**os.environ, "PATH": os.pathsep.join([str(commands), os.environ.get("PATH", "")]),
                   "PYTHONPATH": os.pathsep.join(sys.path)}
    process = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True, env=environment)
    try:
        # Keep stdin open while the child runs, as an MCP client does.
        source, accelerators = json.loads(process.stdout.readline())
    finally:
        process.stdin.close()
        process.stdout.close()
        process.wait(timeout=30)
    assert source == {"commit": "0123abcd", "package_dirty": True}
    assert accelerators == ["Stand-in GPU"]


def test_source_git_timeout_kills_a_hung_git_and_the_child_holding_its_pipes(tmp_path, monkeypatch):
    """Git's Windows wrapper leaves its pipes to its own child. The timeout must still end the call."""
    if sys.platform == "win32":
        pytest.skip("The stand-in git is a POSIX shell script")
    commands = tmp_path / "bin"
    commands.mkdir()
    holder = tmp_path / "holder.pid"
    stand_in = commands / "git"
    stand_in.write_text(f"#!/bin/sh\nsleep 60 &\necho $! > '{holder}.tmp'\nmv '{holder}.tmp' '{holder}'\nsleep 60\n",
                        encoding="utf-8")
    stand_in.chmod(0o755)
    monkeypatch.setenv("PATH", os.pathsep.join([str(commands), os.environ.get("PATH", "")]))
    monkeypatch.setattr(mvp_evaluate, "_GIT_TIMEOUT_SECONDS", .5)
    communicate = subprocess.Popen.communicate
    ready = []

    def communicate_once_holding(self, *args, **kwargs):
        # Start the timeout only once a child holds the pipes, however loaded the machine is.
        if not ready:
            deadline = perf_counter() + 30
            while not holder.exists() and perf_counter() < deadline:
                sleep(.01)
            ready.append(perf_counter())
            if not holder.exists():
                pytest.fail("The stand-in git never started the child that holds its pipes")
        return communicate(self, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "communicate", communicate_once_holding)
    assert _source_git(Path(planeopt.__file__).parent) is None
    assert perf_counter() - ready[0] < 5
    child = int(holder.read_text())
    deadline = perf_counter() + 5
    while perf_counter() < deadline:
        try:
            if psutil.Process(child).status() == psutil.STATUS_ZOMBIE:
                break
        except psutil.NoSuchProcess:
            break
        sleep(.05)
    else:
        pytest.fail("The child holding git's pipes outlived the timeout")


def test_failed_tree_kill_keeps_the_original_failure_and_ends_the_helper(monkeypatch):
    """An error from the kill must not hide the interrupt, skip the drain or leave the helper stopped."""
    communicate = subprocess.Popen.communicate
    calls = []

    def interrupted_once(self, *args, **kwargs):
        calls.append((self, kwargs.get("timeout")))
        if len(calls) == 1:
            raise KeyboardInterrupt
        return communicate(self, *args, **kwargs)

    def kill_fails_after_suspending(process):
        psutil.Process(process.pid).suspend()
        raise OSError("kill failed")

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupted_once)
    monkeypatch.setattr(mvp_evaluate, "_kill_tree", kill_fails_after_suspending)
    with pytest.raises(KeyboardInterrupt):
        mvp_evaluate._bounded_output([sys.executable, "-c", "import time; time.sleep(60)"], timeout=30)
    process = calls[0][0]
    assert [timeout for _, timeout in calls] == [30, 1]
    assert process.poll() is not None


def test_kill_tree_leaves_a_reaped_helpers_pid_alone(monkeypatch):
    """A reaped helper's PID may already belong to an unrelated process."""
    process = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
    process.wait(timeout=30)

    def untouchable(*args, **kwargs):
        pytest.fail("_kill_tree looked up a reaped helper's PID")

    monkeypatch.setattr(mvp_evaluate.psutil, "Process", untouchable)
    mvp_evaluate._kill_tree(process)


def test_server_children_inherit_a_null_stdin_while_it_serves(tmp_path):
    """Spawned case workers and solvers inherit descriptor 0, never the request pipe.

    The case worker is started as production starts it, from a one-worker spawn
    pool. On Windows a worker that inherited the request pipe hung at start-up.
    """
    pytest.importorskip("mcp")
    script = (
        "import anyio, json, multiprocessing, os, subprocess, sys\n"
        "from concurrent.futures import ProcessPoolExecutor\n"
        "def serve(main):\n"
        "    child = subprocess.run([sys.executable, '-c', 'import sys; print(len(sys.stdin.read()))'],\n"
        "                           capture_output=True, text=True, timeout=20)\n"
        "    pool = ProcessPoolExecutor(1, mp_context=multiprocessing.get_context('spawn'))\n"
        "    try:\n"
        "        worker = os.path.samestat(pool.submit(os.fstat, 0).result(timeout=60), os.stat(os.devnull))\n"
        "    except Exception as error:\n"
        "        worker = repr(error)\n"
        "    print(json.dumps(dict(null=os.path.samestat(os.fstat(0), os.stat(os.devnull)),\n"
        "                          child=child.stdout.strip(), worker=worker)), file=sys.stderr, flush=True)\n"
        "    if worker is not True:\n"
        "        # A worker that never started would hold the pool's shutdown.\n"
        "        os._exit(1)\n"
        "    pool.shutdown()\n"
        "anyio.run = serve\n"
        "from planeopt.mvp_server import main\n"
        "main()\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script, "--designs-root", str(tmp_path), "--catalog", str(CATALOG)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )
    try:
        # The request pipe stays open, as it does under an MCP client.
        process.stdin.write("pending request bytes\n")
        process.stdin.flush()
        report = json.loads(process.stderr.readline())
    finally:
        process.stdin.close()
        process.stderr.close()
        process.wait(timeout=30)
    assert report == {"null": True, "child": "0", "worker": True}


def test_candidate_uses_original_spar_checks_and_verifies_provenance(design):
    folder, manifest = _candidate(design)
    lengths = {"wing_spar": .7, "tail_spar": .35}
    manifest["mass_geometry"] = {
        "spar_lengths_m": lengths, "spar_stock_ids": {key: "stock" for key in lengths},
        "spar_linear_mass_kg_m": {key: {"low": .03, "expected": .03, "high": .03} for key in lengths},
    }
    _write_json(folder / "candidate.json", manifest)
    provenance = {key: manifest[key] for key in ("sections_sha256", "source_revision")}
    summary = {**provenance, "checks": dict.fromkeys(SPAR_CHECKS, True)}
    source = {
        **provenance, "producer": "WingBuilder", "checks": dict.fromkeys(SPAR_CHECKS, True),
        "spars": {key: {"stock": "stock", "installed_length_m": length}
                  for key, length in lengths.items()},
    }
    source["checks"]["through_all_joints"] = False
    result_path = folder / "spar-result.json"
    summary["artifact_sha256"] = _write_json(result_path, source)
    _write_json(folder / "spar.json", summary)

    candidate = read_candidate(folder)
    assert candidate.hashes["spar-result.json"] == summary["artifact_sha256"]
    failed, reason = spar_verdict(candidate)
    assert failed is False
    assert "through_all_joints" in reason

    source["checks"]["through_all_joints"] = True
    digest = _write_json(result_path, source)
    with pytest.raises(ValueError, match="checksum"):
        read_candidate(folder)

    summary["artifact_sha256"] = digest
    _write_json(folder / "spar.json", summary)
    assert spar_verdict(read_candidate(folder))[0] is True

    source["spars"]["tail_spar"]["installed_length_m"] += .1
    summary["artifact_sha256"] = _write_json(result_path, source)
    _write_json(folder / "spar.json", summary)
    assert spar_verdict(read_candidate(folder))[0] is None

    source["source_revision"] = "different-source"
    summary["artifact_sha256"] = _write_json(result_path, source)
    _write_json(folder / "spar.json", summary)
    with pytest.raises(ValueError, match="different candidate revision"):
        read_candidate(folder)


@pytest.mark.parametrize("filename", ["candidate.json", "sections.json"])
def test_candidate_rejects_files_linked_out_of_revision(design, filename):
    revision, _ = _candidate(design)
    path = revision / filename
    outside = design / filename
    path.rename(outside)
    try:
        path.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    with pytest.raises(ValueError, match="outside the revision"):
        read_candidate(revision)


def test_custom_stability_window_reaches_study_and_invalidates_old_comparison(design, monkeypatch):
    from planeopt import mvp_study

    _candidate(design, "reference")
    _candidate(design, "custom")
    observed = []
    actual_study = mvp_study.run_study

    def observe(settings):
        observed.append(settings.flight_options["static_margin_window"])
        return actual_study(settings)

    monkeypatch.setattr(mvp_study, "run_study", observe)
    reference = save_run(design, evaluate(design, "reference", None, None, CATALOG), "evaluation")
    path = design / "intent.yaml"
    intent = yaml.safe_load(path.read_text(encoding="utf-8"))
    limits = next(req["numbers"] for req in intent["requirements"] if req["id"] == "R5")
    limits["static_margin_min"]["value"] = .03
    limits["static_margin_max"]["value"] = .11
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    custom = save_run(design, evaluate(design, "custom", None, None, CATALOG), "evaluation")
    assert observed == [(.08, .15), (.03, .11)]
    assert custom["solver_settings"]["static_margin_window"] == (.03, .11)
    with pytest.raises(ValueError, match="differ between evaluations"):
        compare(design, [reference["run_id"], custom["run_id"]])



def test_comparison_ranks_disjoint_ranges_and_reports_reversals(design):
    def extreme(payload, *, component="Airframe", level="high", mass=.5):
        return {"payload_lb": payload, "variation": {"input": component, "level": level, "value": mass}}

    def evaluation(revision, bounds, extremes=(), **scan):
        low, expected, high = bounds
        record = {
            "kind": "evaluation",
            "revision": revision,
            "comparison_conditions": {"mass_cases": ["empty", "loaded"]},
            "requirements": {"R1": {"status": "passes", "reason": "fixture"}},
            "payload": {"status": "bounded" if low is not None else "cannot assess", "reason": "fixture",
                        "low_lb": low, "expected_lb": expected, "high_lb": high, "extremes": extremes, **scan},
        }
        return save_run(design, record, "evaluation")["run_id"]

    runs = [
        evaluation("first", (.7, 1.3, 1.7), [extreme(.7), extreme(.8, component="Battery")]),
        evaluation("second", (.9, 1.1, 1.4), [extreme(1.4, mass=.6), extreme(1.4, level="low")]),
        evaluation("third", (1.8, 2., 2.2), non_monotonic_scan=True, scan_issues=[{
            "variation": {"input": "Airframe", "level": "high"},
            "non_monotonic_scan": True, "failing_must": "R3",
            "failing_interval": {"lower_payload_kg": .92, "upper_payload_kg": .921},
        }]),
        evaluation("pending", (None, None, None),
                   unassessed_sample={"payload_kg": .45, "reason": "Propeller data unavailable"}),
        evaluation("incomplete", (None, 1.5, None), scan_issues=[
            {"variation": {"input": "Airframe", "level": "high"},
             "unassessed_sample": {"case": "empty", "payload_kg": 0., "reason": "R5 trim evidence missing"}},
            {"variation": {"input": "Battery", "level": "low"},
             "blocking_reason": "Missing mass or CG (Battery)"},
        ]),
    ]
    comparison = compare(design, runs)
    pairs = {tuple(row["revisions"]): row for row in comparison["payload_comparisons"]}
    assert len(pairs) == 10
    overlap = pairs["first", "second"]
    assert overlap["status"] == "overlap"
    assert overlap["winner"] is None
    assert overlap["reversals"] == [
        {"input": "Airframe", "level": "high", "values": [.5, .6], "payloads_lb": [.7, 1.4]},
    ]
    assert pairs["first", "third"]["status"] == "ordered"
    assert pairs["first", "third"]["winner"] == "third"
    assert pairs["first", "pending"]["status"] == "cannot assess"
    assert pairs["first", "pending"]["winner"] is None
    html = Path(comparison["html"]).read_text(encoding="utf-8")
    assert "Order reverses for Airframe at high" in html
    assert "Non-monotonic payload scan" in html
    assert "Airframe at high" in html
    assert "First failure interval 2.028–2.030 lb · R3" in html
    assert "Unassessed at 0.992 lb · Propeller data unavailable" in html
    assert "Range unavailable" in html
    assert "Empty case unassessed at 0.000 lb · R5 trim evidence missing" in html
    assert "Missing mass or CG (Battery)" in html


def test_comparison_rejects_result_linked_out_of_run_directory(design):
    record = save_run(design, {"kind": "evaluation"}, "evaluation")
    result = design / "runs" / record["run_id"] / "result.json"
    outside = design / "result.json"
    result.rename(outside)
    try:
        result.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    with pytest.raises(ValueError, match="Missing evaluation"):
        compare(design, [record["run_id"], "second"])



def test_empty_mass_names_largest_one_at_a_time_failure(design):
    inputs = read_workbook(design / "workbook.xlsx")

    def mass(case, payload, level, component):
        excess = {"wing_print": .2, "tail_print": .3}.get(component, 0) if level == "high" else 0.
        parts = (ComponentMass(component, .4 + excess, None, "fixture"),) if component else ()
        return MassResult(1.5 + excess, None, (), parts)

    row = empty_mass_check(mass, inputs, 1.6)
    assert row["status"] == "passes at expected, fails at an extreme"
    assert row["case"] == "empty"
    assert row["expected_margin"] == pytest.approx(.1)
    assert row["margin"] == pytest.approx(-.2)
    assert row["variation"] == {"input": "tail_print mass", "level": "high", "units": "kg", "value": .7}

    row = empty_mass_check(mass, inputs, 1.4)
    assert row["status"] == "fails"
    assert row["expected_margin"] == pytest.approx(-.1)
    assert row["margin"] == pytest.approx(-.4)
    assert row["variation"]["input"] == "tail_print mass"


def test_edited_intent_changes_speed_and_energy_verdicts(design, tmp_path, monkeypatch):
    from planeopt import mvp_study
    from planeopt.mvp_flight import evaluate_flight_case
    from test_mvp_flight import GEAR, MOTORS, airplane

    _candidate(design)
    parts = tmp_path / "catalog"
    shutil.copytree(CATALOG, parts)
    for part in parts.glob("*.json"):
        data = json.loads(part.read_bytes())
        data["approval"] = "approved"
        _write_json(part, data)

    path = design / "intent.yaml"
    baseline = yaml.safe_load(path.read_text(encoding="utf-8"))
    runway = next(r["numbers"] for r in baseline["requirements"] if r["id"] == "R3")
    runway_limit_m = 2.5
    runway["ground_roll_max"]["value"] = runway_limit_m
    plane = airplane()

    # Use the same geometry, mass and CG for every real flight solve so that
    # each verdict change comes from a single edit to intent.yaml.
    def run(intent, *checks):
        def run_flight(cfg):
            opts = dict(cfg.flight_options, cruise_speed_ms=14., fast_speed_ms=17., approach_s=20.,
                        ground_stations=5, checks=set(checks))
            flight = evaluate_flight_case(plane, 1.35, (.1, 0, .015), cfg.power({}), MOTORS, GEAR, **opts)
            return mvp_study.StudyResult(flight["requirements"], {}, [], {"loaded": flight}, [])

        monkeypatch.setattr(mvp_study, "run_study", run_flight)
        path.write_text(yaml.safe_dump(intent), encoding="utf-8")
        result = evaluate(design, "sampled", None, None, parts)
        return result["flight_evidence"]["loaded"], result["solver_settings"]

    def edit_requirement(req_id, field, value):
        intent = deepcopy(baseline)
        numbers = next(r["numbers"] for r in intent["requirements"] if r["id"] == req_id)
        numbers[field]["value"] = value
        return intent

    def approach_verdict(flight):
        assert flight["stall"]["first_section_validated"]
        return flight["requirements"]["R11"]

    before, before_settings = run(baseline, "R3", "R4", "R11")
    assert before["requirements"]["R3"]["status"] == "passes"
    assert approach_verdict(before)["status"] == "passes"
    assert before["requirements"]["R4"]["status"] == "passes"

    intent = deepcopy(baseline)
    intent["flight_cases"]["liftoff_to_stall"]["value"] = 1.2
    liftoff, _ = run(intent, "R3")
    assert liftoff["ground"]["liftoff_ms"] == pytest.approx(1.2 * before["stall"]["v_stall_ms"])
    assert before["ground"]["distance_m"] < runway_limit_m < liftoff["ground"]["distance_m"]
    assert liftoff["requirements"]["R3"]["status"] == "fails"

    intent = deepcopy(baseline)
    approach_ratio = 1.6
    intent["flight_cases"]["approach_to_stall"]["value"] = approach_ratio
    approach, _ = run(intent, "R11")
    assert approach["stall"]["approach_speed_ms"] == pytest.approx(approach_ratio * before["stall"]["v_stall_ms"])
    assert before["stall"]["approach_speed_ms"] < 9.1 < approach["stall"]["approach_speed_ms"]
    assert approach_verdict(approach)["status"] == "fails"

    approach_limit_ms = 7.5
    limit, _ = run(edit_requirement("R11", "approach_speed_max", approach_limit_ms), "R11")
    assert limit["stall"]["approach_speed_ms"] == pytest.approx(before["stall"]["approach_speed_ms"])
    assert approach_verdict(limit)["status"] == "fails"
    assert approach_verdict(limit)["margin"] == pytest.approx(approach_limit_ms - before["stall"]["approach_speed_ms"])

    reserve, reserve_settings = run(edit_requirement("R4", "usable_energy_multiplier", .01), "R3", "R4", "R11")
    assert reserve_settings == {**before_settings, "usable_energy_multiplier": .01}
    assert reserve["mission"]["energy_wh"] == pytest.approx(before["mission"]["energy_wh"])
    assert reserve["mission"]["available_wh"] < reserve["mission"]["energy_wh"] < before["mission"]["available_wh"]
    assert reserve["requirements"]["R4"]["status"] == "fails"


def test_edited_intent_changes_density_grid_and_preserves_day_markers(design):
    _candidate(design)
    original = evaluate(design, "sampled", None, None, CATALOG)
    path = design / "intent.yaml"
    intent = yaml.safe_load(path.read_text(encoding="utf-8"))
    intent["flight_cases"]["takeoff_density_altitude_curve"].update(low=-200., high=1700.)
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    updated = evaluate(design, "sampled", None, None, CATALOG)

    def grid(record):
        return {r["da_ft"]: r["markers"] for r in record["plots"]["density_altitude"]}

    original_grid = grid(original)
    updated_grid = grid(updated)
    assert set(original_grid) == set(range(-1000, 3001, 500)) | {1300.}
    assert set(updated_grid) == {-500., 1300.} | {-200. + i * 237.5 for i in range(9)}
    assert original_grid[-500.] == updated_grid[-500.] == ["cold day"]
    assert original_grid[1300.] == updated_grid[1300.] == ["design day"]


def test_missing_approach_ratio_is_rejected(design):
    path = design / "intent.yaml"
    intent = yaml.safe_load(path.read_text(encoding="utf-8"))
    del intent["flight_cases"]["approach_to_stall"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    with pytest.raises(ValueError, match="approach_to_stall"):
        evaluate(design, "pending", None, None, CATALOG)



def test_comparison_plot_separates_all_musts_p1_from_runway_payload(monkeypatch):
    from matplotlib.axes import Axes

    lines = {}
    plot = Axes.plot

    def track(axes, *args, **kwargs):
        line, = plot(axes, *args, **kwargs)
        lines[line.get_label()] = (list(line.get_xdata()), list(line.get_ydata()), line.get_linestyle())
        return [line]

    monkeypatch.setattr(Axes, "plot", track)
    record = {"plots": {"density_altitude": [
        {"da_ft": -500., "payload_lb": 1.3, "takeoff_mass_lb": 4.,
         "payload": {"flight_checks": ["R3"]}},
        {"da_ft": 0., "payload_lb": None, "takeoff_mass_lb": None,
         "payload": {"flight_checks": ["R3"]}},
        {"da_ft": 500., "payload_lb": 1.25, "takeoff_mass_lb": 3.8,
         "payload": {"flight_checks": ["R3"]}},
        {"da_ft": 1300., "payload_lb": .53, "takeoff_mass_lb": 3.5,
         "payload": {"flight_checks": ["R3", "R5", "R11"]}},
        {"da_ft": 3000., "payload_lb": 1.2, "takeoff_mass_lb": 3.,
         "payload": {"flight_checks": ["R3"]}},
    ]}}
    assert evidence_plot(record, "density_altitude")
    assert lines["Runway and weight-cap payload"][:2] == (
        [-500., 0., 500., 1300., 3000.], [1.3, None, 1.25, None, 1.2],
    )
    assert lines["Design-day P1 (all musts)"] == ([1300.], [.53], "None")
    assert lines["Runway-limited all-up mass"][:2] == (
        [-500., 0., 500., 1300., 3000.], [4., None, 3.8, 3.5, 3.],
    )


def test_compact_mcp_payload_includes_edge_scan_evidence(design, monkeypatch):
    pytest.importorskip("mcp")
    from planeopt import mvp_evaluate

    issues = [
        {"variation": {"input": "Airframe", "level": "high"},
         "unassessed_sample": {"case": "empty", "payload_kg": 0., "reason": "R5 missing trim evidence"}},
        {"variation": {"input": "Battery", "level": "low"},
         "blocking_reason": "Missing mass or CG (Battery)"},
    ]
    monkeypatch.setattr(mvp_evaluate, "evaluate", lambda *args: {
        "revision": "pending", "not_checked": [], "prediction_lb": None,
        "prediction_disagrees_by_factor_of_two": None, "geometry_fidelity": None,
        "catalog_mass_differences": [], "payload": {"status": "cannot assess", "scan_issues": issues},
        "requirements": {},
    })
    service = server(design.parent, CATALOG)
    _, compact = asyncio.run(service.call_tool("evaluate_candidate", {
        "design_folder": design.name, "candidate_revision": "pending",
    }))
    assert compact["payload"]["scan_issues"] == issues
