"""Recheck the corrected 8 m/s level state at the unchanged local travel limit."""
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
from unittest.mock import patch
import parallel


def pair(args):
    n, job = args
    settings = parallel.roll_settings
    with patch.object(parallel, "roll_settings", lambda *a, **k: settings(*a, **k)[2*n:2*n+2]):
        return parallel.controls(job)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    cases = json.loads((root / "results.json").read_text())["cases"]
    for name in ("full", "off", "steady-cap", "steady-level"):
        cases.append(json.loads((root / f"10-{name}" / "case.json").read_text())["case"])
    limit = min(c["state"]["roll_room_deg"] for c in cases)
    updated = json.loads((root / "extended/results.json").read_text())["steady_level"]
    assert updated["status"] == "numerical equilibrium" and updated["state"]["roll_room_deg"] >= limit
    with ProcessPoolExecutor(3) as pool:
        rows = list(pool.map(pair, [(i, (root, updated, limit)) for i in range(3)]))
    parallel.write_json(root / "extended/roll.json",
                        {k: [sample for row in rows for sample in row[k]] for k in rows[0]})
