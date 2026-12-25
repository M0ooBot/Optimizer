"""Effect of CLAF 1 on B19 trim, controls and lateral derivatives.

    python docs/studies/fw-flow5-pitch/avl/side_effects.py AVL WORK/full-a6-c12 OUT

WORK is the output of run_avl.py variants. OUT must not exist. Neutral elevons except in the trim rows,
which hold CL 0.41383 (archived cruise trim). Derivatives are per radian, controls per degree.
"""
import csv
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

NAMES = "Alpha CLtot Cmtot CLa Cma Xnp CLd01 Cmd01 Cld02 Clp Clb Cnb Cnr".split()


def solve(avl, source, out, name, claf, commands):
    folder = out / f"{name}-{claf}"
    folder.mkdir()
    for item in source.glob("airplane.avl*"):
        shutil.copy(item, folder / item.name)
    deck = folder / "airplane.avl"
    if claf == "1":
        text, count = re.subn(r"(?m)^(CLAF\n)\S+", r"\g<1>1.0", deck.read_text())
        assert count == 382
        deck.write_text(text)
    keys = f"plop\ng\n\noper\n{commands}\nx\nst st.txt\n\nquit\n"
    subprocess.run([avl, "airplane.avl"], cwd=folder, input=keys, text=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=600)
    output = (folder / "st.txt").read_text()
    row = dict(state=name, claf=claf)
    row["elevon_deg"] = float(re.search(r"(?m)^\s*pitch\s*=\s*(\S+)", output)[1])
    return row | {key: float(re.search(rf"\b{key}\s*=\s*(\S+)", output)[1]) for key in NAMES}


def main():
    avl, source, out = (Path(value).resolve() for value in sys.argv[1:4])
    out.mkdir()
    states = {"4 deg": "a a 4", "8 deg": "a a 8", "trim": "a c 0.41383\nd1 pm 0"}
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda job: solve(avl, source, out, *job),
                             [(name, claf, keys) for name, keys in states.items() for claf in ("deck", "1")]))
    target = Path(__file__).with_name("side-effects.csv")
    with target.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(target.read_text())


if __name__ == "__main__":
    main()
