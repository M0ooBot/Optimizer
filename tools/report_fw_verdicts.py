"""Print a Markdown verdict table from a saved flying-wing evaluation."""

import argparse
from html import escape
import json
from pathlib import Path


_VERDICTS = tuple(f"W{number}" for number in range(1, 13))


def _cell(value):
    text = escape(" ".join(str(value).split()), quote=False)
    return text.replace("\\", "\\\\").replace("|", r"\|")


def _screen(case, name, row):
    return f"{case}{name.replace('_', ' ')} {row['status']}. {row['reason']}"


def _propeller_evidence(row):
    points = row.get("propeller_table_held") or []
    if not points:
        return None
    statuses = ", ".join(sorted({point["status"] for point in points}))
    past_data = []
    for key, label in (("rpm_beyond_data", "rpm"), ("re_beyond_data", "Re"), ("j_beyond_data", "J")):
        magnitude = max(point.get(key) or 0 for point in points)
        if magnitude > 0:
            past_data.append(f"{label} {magnitude:.4g}" if label != "rpm" else f"{magnitude:.4g} rpm")
    excess = f" by up to {', '.join(past_data)} beyond measured data" if past_data else ""
    noun = "point" if len(points) == 1 else "points"
    return f"Propeller table evidence is {statuses}{excess} ({len(points)} operating {noun})."


def _evidence(check, row):
    lines = [row["reason"]]
    if check == "W7":
        lines.extend(_screen("", name, screen) for name, screen in row.get("checks", {}).items()
                     if screen["reason"] != row["reason"])
    if check == "W10":
        for case in row.get("cases") or [row]:
            prefix = f"{case['case']} " if case.get("case") else ""
            lines.extend(_screen(prefix, name, screen) for name, screen in case.get("screens", {}).items())
    if propeller := _propeller_evidence(row):
        lines.append(propeller)
    return lines


def _primary_evidence(primary):
    lines = [primary["reason"]]
    values = [
        f"{level} {primary[level]:.4g}" for level in ("low", "expected", "high") if primary.get(level) is not None
    ]
    if values:
        lines.append(f"{', '.join(values)} {primary['unit']}")
    if eligibility := primary.get("eligibility"):
        lines.append(f"Eligibility {eligibility}. {primary.get('eligibility_reason', '')}".rstrip())
    if blockers := primary.get("blockers"):
        lines.append(f"Blockers {', '.join(blockers)}.")
    return lines


def _row(check, status, evidence):
    return f"| {check} | {_cell(status)} | {'<br>'.join(_cell(line) for line in evidence)} |"


def verdict_table(record):
    requirements = record["requirements"]
    primary = record["primary_measure"]
    heading = f"### {_cell(record['revision'])} ({_cell(record['run_id'])})"
    lines = [heading, "", "| Check | Status | Governing evidence |", "| --- | --- | --- |"]
    lines.extend(_row(check, requirements[check]["status"], _evidence(check, requirements[check]))
                 for check in _VERDICTS)
    lines.append(_row("P1", primary["status"], _primary_evidence(primary)))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="Path to the saved flying-wing result.json")
    parser.add_argument("--output", type=Path, help="Write UTF-8 Markdown to this path")
    args = parser.parse_args()
    try:
        record = json.loads(args.result.read_text(encoding="utf-8"))
        output = verdict_table(record)
        if args.output is None:
            print(output)
        else:
            if args.output.resolve() == args.result.resolve():
                raise ValueError("the Markdown output must be separate from the evaluation")
            args.output.write_text(output + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        parser.error(f"Cannot render the saved flying-wing verdicts ({error})")


if __name__ == "__main__":
    main()
