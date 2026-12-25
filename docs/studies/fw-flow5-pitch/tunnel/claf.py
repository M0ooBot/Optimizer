"""Rerun the archived wind tunnel AVL decks with CLAF as written and with CLAF 1.

    python docs/studies/fw-flow5-pitch/tunnel/claf.py AVL WORK

AVL is the pinned 3.52 executable from m2/avl-evidence.tar.gz. WORK must not exist.
Decks, moment datum and measurements come from commit 7ee65fe (issue #28 study).
"""
import csv
import io
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
STUDY = "7ee65fea58c91c74c5b9592afe211769bf32a6ea:docs/studies/fw3-issue-28/"
SWEEP = (-6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14)  # wide enough to interpolate every measured point in CL
NACA = (-2, 6)  # frozen interval of the archived slope regression
FX = (0, 2, 4, 6, 8)


def archived(path):
    return subprocess.run(["git", "show", STUDY + path], cwd=HERE, capture_output=True, check=True).stdout


def table(path):
    return list(csv.DictReader(io.StringIO(archived(path).decode())))


def solve(avl, source, folder, claf, angles):
    folder.mkdir(parents=True)
    for item in source.glob("wing.avl*"):
        (folder / item.name).write_bytes(item.read_bytes())
    deck = folder / "wing.avl"
    if claf == "1":
        text, count = re.subn(r"(?m)^(CLAF\n).*$", r"\g<1>1.0", deck.read_text())
        assert count
        deck.write_text(text)
    rows = []
    for angle in angles:
        keys = f"plop\ng\n\nload wing.avl\noper\na a {angle}\nx\nft\nft{angle}.txt\n\nquit\n"
        subprocess.run([avl], input=keys, cwd=folder, text=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=300)
        output = (folder / f"ft{angle}.txt").read_text()
        rows.append([angle] + [float(re.search(name + r"\s*=\s*(\S+)", output)[1])
                               for name in ("CLtot", "CDtot", "Cmtot")])
    return np.array(rows).T


def save(name, rows):
    with (HERE / name).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(row)


def main():
    avl, work = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    work.mkdir()
    for name in ("naca", "ananda"):
        with tarfile.open(fileobj=io.BytesIO(archived(f"tunnel/{name}-raw.tar.gz"))) as archive:
            archive.extractall(work / name, filter="data")

    datum = {row["case"]: row for row in table("tunnel/naca-pitch-datum-correction.csv")}
    measured = {(row["case"], row["quantity"]): float(row["tunnel_reported_slope"])
                for row in table("companion/naca-near-zero-diagnostic.csv")}
    points = [row for row in table("tunnel/naca-observations.csv") if row["quantity"] == "Cm"]
    flow5 = {row["case"]: row for row in table("companion/naca-companion-summary.csv")
             if row["configuration"] == "thick-inviscid"}
    rows = []
    for case in ("TN2284-00", "TN2284-35", "TN2284-45"):
        shift = float(datum[case]["dx_m"]) / float(datum[case]["c_ref_m"])
        for claf in ("deck", "1"):
            alpha, cl, cd, cm = solve(avl, work / f"naca/naca-models/{case}-avl", work / f"{case}-{claf}", claf, SWEEP)
            cm = cm + shift * (cl * np.cos(np.radians(alpha)) + cd * np.sin(np.radians(alpha)))
            seen = np.array([(float(row["CL"]), float(row["value"])) for row in points if row["case"] == case])
            assert cl[0] <= seen[:, 0].min() and seen[:, 0].max() <= cl[-1]
            error = np.interp(seen[:, 0], cl, cm) - seen[:, 1]
            fit = (alpha >= NACA[0]) & (alpha <= NACA[1])
            rows.append(dict(case=case, method=f"AVL CLAF {claf}",
                             dCL_dalpha=round(float(np.polyfit(alpha[fit], cl[fit], 1)[0]), 5),
                             dCm_dCL=round(float(np.polyfit(cl[fit], cm[fit], 1)[0]), 5),
                             Cm_points=len(error), mean_abs_Cm_error=round(float(np.abs(error).mean()), 4)))
        if flow5[case]["dCm_dCL"]:
            rows.append(dict(case=case, method="flow5 thick, archived",
                             dCL_dalpha=round(float(flow5[case]["dCL_dalpha_per_deg"]), 5),
                             dCm_dCL=round(float(flow5[case]["dCm_dCL"]), 5), Cm_points=0, mean_abs_Cm_error=""))
        for row in rows:
            if row["case"] == case:
                row["measured_dCL_dalpha"] = measured[case, "dCL_dalpha_per_deg"]
                row["measured_dCm_dCL"] = measured[case, "dCm_dCL"]
                row["dCm_dCL_error"] = round(row["dCm_dCL"] - row["measured_dCm_dCL"], 5)
    save("naca.csv", rows)

    attached = [row for row in table("companion/fx-points.csv") if row["phase"] == "attached"
                and row["reference_branch"] == "up" and row["comparison"] == "fixed alpha"]

    def pick(reynolds, solver, configuration, key, quantity="Cm"):
        return np.array([float(row[key]) for row in attached
                         if (row["reynolds"], row["solver"], row["configuration"], row["quantity"])
                         == (reynolds, solver, configuration, quantity)])

    solved = {claf: solve(avl, work / "ananda/ananda-models/Ananda-80000-avl", work / f"fx-{claf}", claf, SWEEP)
              for claf in ("deck", "1")}
    sweep = {claf: (values[1], values[3]) for claf, values in solved.items()}
    shared = np.isin(SWEEP, FX)
    cl, cm = ({claf: values[index][shared] for claf, values in solved.items()} for index in (1, 3))
    rows = []
    for reynolds in ("80000", "100000"):
        assert np.array_equal(pick(reynolds, "AVL", "inviscid", "alpha_deg"), FX)
        observed = pick(reynolds, "AVL", "inviscid", "observed")
        # The archived prediction uses the same datum as the deck, so no transfer is needed.
        assert np.allclose(cm["deck"], pick(reynolds, "AVL", "inviscid", "prediction"), atol=2e-5)
        lift = pick(reynolds, "AVL", "inviscid", "observed", "CL")
        flow = [pick(reynolds, "flow5", "thick-xfoil", "prediction", name) for name in ("CL", "Cm")]
        assert all(x[0] <= lift.min() and lift.max() <= x[-1] for x, _ in sweep.values())
        for method, x, y, matched in [("measured", lift, observed, observed),
                                      ("AVL CLAF deck", cl["deck"], cm["deck"], np.interp(lift, *sweep["deck"])),
                                      ("AVL CLAF 1", cl["1"], cm["1"], np.interp(lift, *sweep["1"])),
                                      ("flow5 thick + XFOIL, archived", *flow, None)]:
            rows.append(dict(reynolds=reynolds, method=method,
                             dCm_dCL=round(float(np.polyfit(x, y, 1)[0]), 4),
                             mean_Cm_error_same_alpha=round(float(np.mean(y - observed)), 4),
                             mean_Cm_error_same_CL="" if matched is None else round(float(np.mean(matched - observed)), 4)))
    save("fx.csv", rows)


if __name__ == "__main__":
    main()
