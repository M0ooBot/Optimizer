"""Offline B19 control estimate. Read saved trim derivatives before comparing with direct results."""
import csv
from itertools import groupby
import json
import math
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def estimate(raw, total, derivatives):
    def values(label):
        line, = (line for line in raw.splitlines() if line.rstrip().endswith(label))
        return list(map(float, line.split("|")[0].split()))

    alpha, p, _ = values("Alpha, pb/2V, p'b/2V")
    assert p == 0 and alpha == total["Alpha"] and values("CLtot") == [total["CLtot"]]
    assert values("CXtot, Cltot, Cl'tot")[1] == total["Cltot"]
    lp, _, lr = values("Clp, Clq, Clr")
    np, _, nr = values("Cnp, Cnq, Cnr")
    ld, nd = values("Cld*")[1], values("Cnd*")[1]
    assert ld == derivatives["Cld02"] and nd == derivatives["Cnd02"]
    # AVL's ST slopes are in stability axes. The imposed helix and checked
    # rolling moment use body axes. Transform both rate and moment.
    c, s = math.cos(math.radians(alpha)), math.sin(math.radians(alpha))
    damping = c*(c*lp - s*lr) - s*(c*np - s*nr)
    control = c*ld - s*nd
    assert damping < 0 and abs(control) > 1e-8
    return {h: -(total["Cltot"] + h*damping)/control for h in (-.07, .07)}


def compare():
    report = json.loads((ROOT / "combined.json").read_text())
    native = {r["id"]: r for r in report["native"]}
    with ZipFile(ROOT / "roll-trims.zip") as archive:
        for case in report["cases"]:
            source = case["state"]["id"]
            trim = native[source]
            predicted = estimate(archive.read(source + ".st").decode(), trim["total"], trim["derivatives"])
            grouped = groupby(case["roll_calls"], key=lambda r: (r["pitch"], r["pb/2V"]))
            for sample, ((pitch, h), calls) in zip(case["local_roll"], grouped, strict=True):
                offset, requested, helix, lo, hi = sample["setting"]
                assert abs(pitch-requested) < 1e-4 and h == helix and sample["available"]
                calls = list(calls)
                assert calls[0]["roll"] == 0 and len(calls) in (2, 3)
                target = sample["result"]["required_roll_deg"]
                assert abs(calls[-1]["roll"] - target) < 1e-4
                demand = predicted[h]
                yield dict(source=source, speed_ms=case["speed_ms"], mode=case["mode"],
                           original_status=case["status"], pitch_offset_deg=offset, helix=h,
                           trim_estimate_deg=demand, first_direct_command_deg=calls[1]["roll"],
                           first_direct_residual=calls[1]["Cl"], final_command_deg=target,
                           trim_error_deg=abs(demand-target), direct_calls=len(calls),
                           estimated_margin_deg=min(demand-lo, hi-demand),
                           direct_margin_deg=sample["result"]["travel_margin_deg"])


if __name__ == "__main__":
    rows = list(compare())
    assert len(rows) == 48 and sum(r["direct_calls"] for r in rows) == 136
    with (ROOT / "roll-screen.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for v in (8, 10):
        group = [r for r in rows if r["speed_ms"] == v]
        print(v, "m/s, largest trim error", max(r["trim_error_deg"] for r in group),
              "first direct command error", max(abs(r["first_direct_command_deg"]-r["final_command_deg"])
                                                 for r in group))
        for key in ("estimated_margin_deg", "direct_margin_deg"):
            r = min(group, key=lambda r: r[key])
            print(key, r[key], r["source"], r["pitch_offset_deg"])
