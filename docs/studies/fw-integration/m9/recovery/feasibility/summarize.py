"""Reproduce the timing feasibility tables from the small public nominal summaries."""

import json
from math import isclose
from pathlib import Path


TIMING = Path(__file__).resolve().parents[2] / "timing"
CG_TARGET = 90
DELIVERY_TARGET = 300


def rows(wing):
    summary = TIMING / wing
    audit = json.loads((summary / "report.json").read_bytes())
    attribution = json.loads((summary / "attribution.json").read_bytes())
    observed = {row["id"]: row for row in attribution["attempts"]}
    for number in (1, 2, 3):
        run = f"{wing}-warm-{number}-d"
        arm, = (row for row in audit["attempts"] if row["id"] == run)
        phases = observed[run]
        if arm["arm"] != "d" or phases["arm"] != "d" or arm["status"] != "completed":
            raise ValueError(f"{run} is not a completed nominal direct attempt")
        if phases["artifacts"]["attempt"]["sha256"] != arm["original_attempt_sha256"]:
            raise ValueError(f"{run} audit and attribution refer to different captures")
        client, server, timeline = arm["client"], phases["saved"], phases["timeline"]
        cg = client["milestones_s"]["complete_cg"]
        last = timeline["client_last_case_accounted_s"]
        final = timeline["client_structured_response_s"]
        commit = timeline["client_commit_event_receipt_s"]
        stage = server["server_saved_evidence_staging_duration_s"]
        envelope = server["server_recorded_commit_elapsed_s"] - server["server_pre_saver_elapsed_s"]
        if not (client["response_s"] == final and client["commit_event_s"] == commit
                and 0 <= cg <= last <= commit <= final and 0 <= stage <= envelope
                and isclose(cg - CG_TARGET, client["target_miss_s"]["complete_cg"])
                and isclose(final - DELIVERY_TARGET, client["target_miss_s"]["committed_receipt"])):
            raise ValueError(f"{run} ordered receipt clocks or target misses do not reconcile")
        name = f"{wing.upper()} warm {number}"
        yield (name, cg, cg - CG_TARGET, last, last - DELIVERY_TARGET, commit, final, final - DELIVERY_TARGET), (
            name, stage, envelope, commit - last, final - commit, final - last, final - stage)


def table(header, data):
    print("| " + " | ".join(header) + " |")
    print("| " + " | ".join(["---", *["---:"] * (len(header) - 1)]) + " |")
    for name, *numbers in data:
        print("| " + " | ".join([name, *(f"{value:,.2f}" for value in numbers)]) + " |")


if __name__ == "__main__":
    receipt, stages = zip(*(row for wing in ("b19", "b06") for row in rows(wing)), strict=True)
    table(("Warm stock D", "Complete CG", "CG miss", "Last case", "300 s miss at last case", "Commit receipt",
           "Final receipt", "Final miss"), receipt)
    print()
    table(("Warm stock D", "Staging duration", "Server pre-saver to commit", "Client last case to commit",
           "Client commit to final", "Client last case to final", "Final less staging"), stages)
