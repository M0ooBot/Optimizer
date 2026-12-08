"""SAE verdicts at the public evaluation entry point before FW-2."""

import asyncio
import json
import sys
from datetime import timedelta

import pytest

from test_mvp_service import CATALOG, SPAR_CHECKS, _candidate, _write_json, design


# Captured through MCP at origin/main 549cec9b using the checked-in SAE
# workbook, intent and catalog. Keep the expected verdicts when the intent changes.
UNASSESSED = "cannot assess"
NO_GEOMETRY = "Awaiting WingBuilder candidate geometry"
APPROVAL_PENDING = (
    "Designer approval pending for cobra-2808-30, apc-8x4e, skywalker-20-mini, tattu-funfly-1300"
)
PENDING_STATUSES = {f"R{i}": UNASSESSED for i in range(1, 12)}
CANDIDATE_STATUSES = {
    **PENDING_STATUSES,
    "R1": "passes at expected, fails at an extreme",
    "R2": "passes across the range",
    "R8": "passes across the range",
    "R11": "fails",
}


def _spar_candidate(design, revision, spar_passes, liftoff_pitch_deg):
    folder, manifest = _candidate(design, revision)
    lengths = {"wing_spar": .7, "tail_spar": .35}
    stock = "regression-tube"
    manifest["mass_geometry"] = {
        "spar_lengths_m": lengths,
        "spar_stock_ids": dict.fromkeys(lengths, stock),
        "spar_linear_mass_kg_m": {
            key: dict.fromkeys(("low", "expected", "high"), .03) for key in lengths
        },
    }
    manifest["study"] = {"liftoff_pitch_deg": liftoff_pitch_deg}
    _write_json(folder / "candidate.json", manifest)

    provenance = {key: manifest[key] for key in ("source_revision", "sections_sha256")}
    checks = dict.fromkeys(SPAR_CHECKS, True)
    checks["through_all_joints"] = spar_passes
    digest = _write_json(folder / "spar-result.json", {
        **provenance,
        "producer": "WingBuilder",
        "checks": checks,
        "spars": {key: {"stock": stock, "installed_length_m": length}
                  for key, length in lengths.items()},
    })
    _write_json(folder / "spar.json", {**provenance, "artifact_sha256": digest})


def _assert_candidate_evidence(record):
    requirements = record["requirements"]
    assert requirements["R1"]["expected_margin"] == pytest.approx(.04583422)
    assert requirements["R1"]["extreme_margin"] == pytest.approx(-.04637034)
    assert requirements["R1"]["variation"]["input"] == "wing_print mass"
    assert requirements["R1"]["variation"]["level"] == "high"
    assert requirements["R3"]["reason"] == APPROVAL_PENDING
    for requirement in ("R4", "R5", "R6", "R7", "R9", "R10"):
        assert "Flight mass or CG is incomplete" in requirements[requirement]["reason"]
        assert requirements[requirement]["margin"] is None
    stall = requirements["R11"]
    assert stall["case"] == "loaded"
    assert stall["mass_kg"] == pytest.approx(1.587573295)
    assert stall["expected_margin"] == pytest.approx(-2.1633, abs=.01)
    assert stall["critical_station"]["surface"] == "wing"


def test_sae_verdicts_through_mcp(design):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    _spar_candidate(design, "spar-passes", spar_passes=True, liftoff_pitch_deg=8.)
    _spar_candidate(design, "spar-fails", spar_passes=False, liftoff_pitch_deg=20.)

    async def evaluate_revisions():
        records = {}
        params = StdioServerParameters(command=sys.executable, args=[
            "-m", "planeopt.mvp_server", "--designs-root", str(design.parent),
            "--catalog", str(CATALOG),
        ])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=30)) as client:
                await client.initialize()
                for revision in ("pending", "spar-passes", "spar-fails"):
                    result = await client.call_tool("evaluate_candidate", {
                        "design_folder": design.name,
                        "candidate_revision": revision,
                        "include_detail": True,
                    })
                    assert not result.isError, result.content
                    record = result.structuredContent
                    assert record["revision"] == revision
                    saved = design / "runs" / record["run_id"] / "result.json"
                    assert json.loads(saved.read_bytes()) == record
                    records[revision] = record
        return records

    records = asyncio.run(evaluate_revisions())
    pending = records["pending"]
    accepted = records["spar-passes"]
    rejected = records["spar-fails"]
    for record, statuses in (
        (pending, PENDING_STATUSES),
        (accepted, CANDIDATE_STATUSES),
        (rejected, {**CANDIDATE_STATUSES, "R2": "fails", "R8": "fails"}),
    ):
        assert {key: row["status"] for key, row in record["requirements"].items()} == statuses
        assert {key: record["payload"][key] for key in ("low_lb", "expected_lb", "high_lb")} == {
            "low_lb": None, "expected_lb": None, "high_lb": None,
        }

    assert "wing_spar: mass inputs" in pending["requirements"]["R1"]["reason"]
    assert "projected span awaits geometry" in pending["requirements"]["R2"]["reason"]
    assert pending["requirements"]["R11"]["reason"] == NO_GEOMETRY
    assert pending["payload"]["status"] == UNASSESSED
    assert pending["payload"]["reason"] == NO_GEOMETRY

    _assert_candidate_evidence(accepted)
    assert "installed tube stocks and lengths" in accepted["requirements"]["R8"]["reason"]
    assert accepted["payload"]["status"] == UNASSESSED
    assert accepted["payload"]["reason"] == APPROVAL_PENDING

    _assert_candidate_evidence(rejected)
    assert "motor_left thrust line 20.00°" in rejected["requirements"]["R2"]["reason"]
    assert "through_all_joints" in rejected["requirements"]["R8"]["reason"]
    assert rejected["payload"]["status"] == "no passing sample"
    assert rejected["payload"]["failing_must"] == "R2"



def test_requirement_ids_do_not_select_checks(design):
    import yaml

    from planeopt.mvp_evaluate import evaluate

    path = design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    original = evaluate(design, "pending", None, None, CATALOG)
    _spar_candidate(design, "renamed-checks", spar_passes=False, liftoff_pitch_deg=20.)
    expected = evaluate(design, "renamed-checks", None, None, CATALOG)
    names = {}
    for requirement in intent["requirements"]:
        identifier = requirement["id"]
        names[identifier] = requirement["id"] = f"criterion {identifier}"
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")

    renamed = evaluate(design, "renamed-checks", None, None, CATALOG)
    assert renamed["requirements"] == {
        names[key]: evidence for key, evidence in expected["requirements"].items()
    }
    assert renamed["payload"]["failing_must"] == names["R2"]
    assert renamed["flight_evidence"]["loaded"]["requirements"][names["R11"]]["status"] == "fails"

    for requirement in intent["requirements"]:
        requirement["id"] = requirement["id"].removeprefix("criterion ")
        del requirement["check"]
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    legacy = evaluate(design, "pending", None, None, CATALOG)
    assert legacy["requirements"] == original["requirements"]


def test_compound_requirement_retains_per_case_check_evidence(design):
    import yaml

    from planeopt.mvp_evaluate import evaluate

    path = design / "intent.yaml"
    intent = yaml.safe_load(path.read_bytes())
    specs = {requirement["id"]: requirement for requirement in intent["requirements"]}
    trim, stall = specs["R6"], specs["R11"]
    combined_id = "combined trim and stall"
    trim["id"] = combined_id
    trim["check"] = [trim["check"], stall["check"]]
    trim["numbers"].update(stall["numbers"])
    intent["requirements"].remove(stall)
    path.write_text(yaml.safe_dump(intent), encoding="utf-8")
    _spar_candidate(design, "compound-check", spar_passes=False, liftoff_pitch_deg=20.)

    record = evaluate(design, "compound-check", None, None, CATALOG)
    for report in (record, record["flight_evidence"]["loaded"]):
        combined = report["requirements"][combined_id]
        assert combined["status"] == "fails"
        assert {key: value["status"] for key, value in combined["checks"].items()} == {
            "pitch_trim_throw": "cannot assess", "stall_speed": "fails",
        }
