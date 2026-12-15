"""Replay the B19 endpoint timing change using frozen client events alone."""

import argparse
import json
from math import isfinite
from pathlib import Path


FORWARD_SOURCE = "warm-expected.cruise.pack_forward.off"
FORWARD_ALIAS = "warm-expected.grid.grid-0.off"
AFT_ENDPOINT = "warm-expected.grid.grid-8.off"


def replay(events):
    """Compute a receipt-clock availability proxy without pretending to remeasure the run."""
    cases = {}
    provisional = None
    for event in events:
        if event["event"] == "case" and event["case_id"] in (FORWARD_SOURCE, FORWARD_ALIAS, AFT_ENDPOINT):
            key = event["case_id"]
            if key in cases:
                raise ValueError(f"Duplicate endpoint case receipt: {key}")
            cases[key] = event
        elif event["event"] == "provisional_cg_stability" and provisional is None:
            provisional = event
    if len(cases) != 3 or provisional is None:
        raise ValueError("Missing a required case receipt or the provisional CG update")
    forward, alias, aft = (cases[key] for key in (FORWARD_SOURCE, FORWARD_ALIAS, AFT_ENDPOINT))
    if (alias["execution"] != "reused" or alias["counts"]
            or forward["execution"] != "dispatched" or aft["execution"] != "dispatched"):
        raise ValueError("Expected a verified forward alias and two directly solved observations")
    for key in (FORWARD_ALIAS, AFT_ENDPOINT):
        row = provisional["grid"][key]
        if row["status"] == "pending" or not row["W2"]:
            raise ValueError(f"Provisional update lacks completed W2 evidence for {key}")
    first = provisional["cruise"][FORWARD_SOURCE]
    if any(first.get(check) in (None, "pending") for check in ("W6", "W12")):
        raise ValueError("Provisional update lacks available forward cruise stability")
    source_s, alias_s, aft_s, published_s = (row["received_s"] for row in (forward, alias, aft, provisional))
    if (not all(isfinite(value) and value >= 0 for value in (source_s, alias_s, aft_s, published_s))
            or not source_s <= alias_s <= published_s or aft_s > published_s):
        raise ValueError("Endpoint timestamps do not match the recorded dependency order")
    available_s = max(source_s, aft_s)
    return dict(forward_source_receipt_s=source_s, forward_alias_receipt_s=alias_s, aft_endpoint_receipt_s=aft_s,
                recorded_provisional_cg_receipt_s=published_s,
                immediate_alias_availability_proxy_s=available_s,
                difference_from_proxy_s=published_s-available_s)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client_events", type=Path)
    args = parser.parse_args()
    with args.client_events.open(encoding="utf8") as stream:
        events = [json.loads(line) for line in stream if line.endswith("\n")]
    print(json.dumps(replay(events), indent=2))


if __name__ == "__main__":
    main()
