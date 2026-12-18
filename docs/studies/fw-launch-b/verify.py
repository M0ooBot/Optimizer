"""Offline numerical checks on the two airborne points. Run with assertions enabled."""
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text())


def audit():
    primary = read("combined.json")
    window = read("window-results.json")
    for source, key, payload in (("replay.py", "script_sha256", primary),
                                 ("parallel.py", "parallel_sha256", primary),
                                 ("window_check.py", "script_sha256", window)):
        raw = (ROOT / source).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == payload[key]
    assert primary["archive_sha256"] == "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8"
    weight = primary["weight_n"]
    assert abs(primary["full"]["0"]["thrust_n"]/weight-primary["static_tw"]) < 1e-10
    for power in primary["full"].values():
        assert not power["violations"]
    cases = primary["cases"]
    assert len(cases) == 8 and len({(c["speed_ms"], c["mode"]) for c in cases}) == 8
    with (ROOT / "strip-loads.csv").open(newline="") as f:
        strips = list(csv.DictReader(f))
    assert len(strips) == 3040
    additions = {item["id"]: item for item in window["recovered"]}
    original = [c for c in cases if c["speed_ms"] == 8 and c["mode"] == "steady-level"][0]
    assert original["status"] == "unresolved"
    corrected = dict(window["steady_level"], **read("window-roll.json"))
    for c in cases + [corrected]:
        s, v = c["state"], c["speed_ms"]
        angle = math.radians(c["path_deg"])
        assert abs(s["lift_n"]+s["upward_n"]-weight*math.cos(angle)) < .003
        assert abs(s["pitch_error_nm"]) < .0003
        if c is not corrected:
            rows = [r for r in strips if r["source"] == s["id"]]
            assert len(rows) == 380 and abs(sum(float(r["lift_N"]) for r in rows)-s["lift_n"]) < .001
        if c["mode"].startswith("steady") and c is not original:
            assert c["status"] == "numerical equilibrium" and not c["power"]["violations"]
            assert abs(c["power"]["thrust_n"]-s["thrust_n"]) <= .015
            assert abs(s["axial_error_n"]) <= .01
        profile = s["profile"]
        known = sum(r["known_drag_n"] for r in profile["strips"] if r["known_drag_n"] is not None)
        if s["id"] in additions:
            change = additions[s["id"]]
            assert abs(known+sum(a["drag_n"] for a in change["added"])-change["profile_n"]) < 1e-9
            known = change["profile_n"]
        elif c is not original:
            assert profile["covered"] == 190 and abs(known-profile["profile_n"]) < 1e-9
        if c["mode"] == "full":
            excess = s["forward_n"]-known-s["induced_n"]-weight*math.sin(angle)
            assert excess > 0 and abs(excess-additions.get(s["id"], s)["axial_error_n"]) < 1e-9
            print(v, "m/s, excess N", round(excess, 4), "15 degree rate", round(v*math.sin(angle), 4))
        rolls = c["local_roll"]
        assert {(r["setting"][0], r["setting"][2]) for r in rolls} == {
            (offset, helix) for offset in [-2, 0, 2] for helix in [-.07, .07]}
        assert len(rolls) == 6
        for r in rolls:
            assert r["available"] and r["result"]["required_roll_deg"] is not None
            assert abs(r["result"]["roll_residual"]) <= 2e-5
            assert r["result"]["travel_margin_deg"] >= 0
        margins = [r["result"]["travel_margin_deg"] for r in rolls if r["available"]]
        print(s["id"], "pitch margin", round(s["pitch_check"]["margin"], 3),
              "roll settings", len(margins), "min margin", round(min(margins), 3) if margins else None,
              "calls", len(c["roll_calls"]))
    print("Checked static, eight baseline states, the corrected level trim and 3,040 strip rows.")


if __name__ == "__main__":
    audit()
