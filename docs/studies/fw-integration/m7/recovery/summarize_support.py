"""Print per-role worst pitch-residual differences from the pinned public replay projections."""

from hashlib import sha256
import json
from pathlib import Path


PROJECTIONS = {
    "b06": ("f04d0933a4c50f3be9670b53f9b4318ae5fd6c140d1f0630a4634d462b506a31", 17),
    "b19": ("582a09e0705d1cfa3f94dff008d53f5551f2dea597e900a38b22fae9973e5e83", 16),
}


def worst_by_role(wing, expected_digest, expected_roles):
    raw = Path(__file__).with_name(f"replay-{wing}.json").read_bytes()
    if sha256(raw).hexdigest() != expected_digest:
        raise ValueError(f"{wing} public projection digest differs")
    projection = json.loads(raw)
    if projection["workload"] != wing or len(projection["pairs"]) != 4:
        raise ValueError(f"{wing} public pair roster differs")
    worst = {}
    for pair in projection["pairs"]:
        seen = set()
        for row in pair["pitch_residual_crossings"]:
            direct, reduced = (row["arms"][key] for key in ("d", "r"))
            role = direct["case_id"]
            d, r = direct["pitch_residual_nm"], reduced["pitch_residual_nm"]
            if role in seen or role != reduced["case_id"] or d * r >= 0 or not pair["body_y_counted_with_pitch"]:
                raise ValueError(f"{wing} role or signed evidence differs")
            seen.add(role)
            entry = (abs(r - d), d, r)
            if role not in worst or entry[0] > worst[role][0]:
                worst[role] = entry
        if len(seen) != expected_roles or seen != worst.keys():
            raise ValueError(f"{wing} crossing roles differ between nominal pairs")
    return worst


def cell(row):
    if row is None:
        return "n/a"
    change, direct, reduced = (value * 1e6 for value in row)
    return f"{direct:+.3f} to {reduced:+.3f} ({change:.3f})"


def main():
    b06, b19 = (worst_by_role(wing, *pin) for wing, pin in PROJECTIONS.items())
    print("| Physical case ID | B06 D to R (abs delta) | B19 D to R (abs delta) |")
    print("| --- | ---: | ---: |")
    for role in sorted(b06.keys() | b19.keys()):
        print(f"| `{role}` | {cell(b06.get(role))} | {cell(b19.get(role))} |")


if __name__ == "__main__":
    main()
