import asyncio
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
import yaml

from planeopt.mvp_candidate import read_candidate, spar_verdict
from planeopt.mvp_evaluate import _source_git, empty_mass_check, evaluate
from planeopt.mvp_inputs import ComponentMass, MassResult, read_workbook
from planeopt.mvp_server import compare, save_run

REPO = Path(__file__).resolve().parents[1]
CATALOG = REPO / "data" / "catalog"
PROFILE = ((1., 0.), (.5, .08), (0., 0.), (.5, -.08), (1., 0.))
SPAR_CHECKS = ("straight", "through_all_joints", "tip_engagement", "wall_clearance", "print_height")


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
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    _candidate(design)
    input_files = [path for path in design.rglob("*") if path.is_file()]
    initial_inputs = {path: path.read_bytes() for path in input_files}

    async def exercise():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "planeopt.mvp_server", "--designs-root",
                                          str(design.parent), "--catalog", str(CATALOG)],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=30)) as client:
                await client.initialize()
                assert {tool.name for tool in (await client.list_tools()).tools} == {
                    "evaluate_candidate", "compare_candidates",
                }

                async def call(tool, **inputs):
                    result = await client.call_tool(tool, dict(design_folder=design.name, **inputs))
                    assert not result.isError, result.content
                    return result.structuredContent

                first = await call("evaluate_candidate", candidate_revision="pending-a",
                                   predicted_payload_lb=1.5, include_detail=True)
                second = await call("evaluate_candidate", candidate_revision="pending-b")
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
    assert comparison["revisions"] == ["pending-a", "pending-b"]
    assert {r["status"] for r in comparison["requirements"]["R8"]} == {"cannot assess"}
    html_path = Path(comparison["html"])
    assert html_path.parent == design / "runs" / comparison["run_id"]
    html = html_path.read_text(encoding="utf-8")
    assert all(name in html for name in ("pending-a", "pending-b", "Evidence unavailable"))
    assert original == first_path.read_bytes()
    assert initial_inputs == {path: path.read_bytes() for path in input_files}
    assert json.loads((html_path.parent / "result.json").read_text(encoding="utf-8")) == comparison

    pending_provenance = first["provenance"]
    sampled_provenance = sampled["provenance"]
    assert sampled_provenance["model_sha256"] == sampled["comparison_conditions"]["model_digest"]
    assert sampled_provenance["solver_versions"] == sampled["comparison_conditions"]["solver_versions"]
    assert pending_provenance["model_settings"] == sampled_provenance["model_settings"]
    model = sampled_provenance["model_settings"]
    assert model["lifting_line"] == {
        "spanwise_resolution": 4, "vortex_core_radius": 1e-6, "neuralfoil_model_size": "medium",
    }
    assert model["stall"]["nominal_section_factor"] == .95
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

    def evaluation(revision, bounds, extremes=()):
        low, expected, high = bounds
        record = {
            "kind": "evaluation",
            "revision": revision,
            "comparison_conditions": {"mass_cases": ["empty", "loaded"]},
            "requirements": {"R1": {"status": "passes", "reason": "fixture"}},
            "payload": {"status": "bounded" if low is not None else "cannot assess", "reason": "fixture",
                        "low_lb": low, "expected_lb": expected, "high_lb": high, "extremes": extremes},
        }
        return save_run(design, record, "evaluation")["run_id"]

    runs = [
        evaluation("first", (.7, 1.3, 1.7), [extreme(.7), extreme(.8, component="Battery")]),
        evaluation("second", (.9, 1.1, 1.4), [extreme(1.4, mass=.6), extreme(1.4, level="low")]),
        evaluation("third", (1.8, 2., 2.2)),
        evaluation("pending", (None, None, None)),
    ]
    comparison = compare(design, runs)
    pairs = {tuple(row["revisions"]): row for row in comparison["payload_comparisons"]}
    assert len(pairs) == 6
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
