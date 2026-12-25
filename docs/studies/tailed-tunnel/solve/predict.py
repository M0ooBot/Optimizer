"""Blind predictions for every configuration in the source geometry. Writes predictions.csv, slopes.csv and predictions.json.

usage, from the worktree root: PYTHONPATH=src:. .venv/bin/python docs/studies/tailed-tunnel/solve/predict.py RUN_DIR

Free air, incompressible, inviscid. Nothing here reads a measurement. Every run must pass readback.check() first.

flow5 has no body and no fin. The fin stands in the plane of symmetry and would cross the tail inside the body.
Three wake directions are solved with 24 strips a side: along the body axis (flow5's and AVL's own), along the stream,
and "settled", see wake.py. If the straight wake would run through the tail, the two nearest clear directions are solved
and joined by a straight line. The error left by 24 strips falls as 1/strips (mesh.csv), so it is removed with
a second mesh of 48 strips, solved with the body-axis wake or, where that one hits the tail, one at 4 degrees.
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd

import avl_run
import flow5_deck as f5
import readback
from aircraft import SOURCE, load
from wake import NEEDED, gap, settled

HERE = Path(__file__).resolve().parent
VTAIL = SOURCE.with_name("geometry-vtail.json")
ALPHAS = np.arange(-4., 11., 2.)       # as the report measures incidence
COARSE = f5.Mesh(span=24, chord=16, chord_spacing="TANH", core_radius_m=1e-7, threads=4)
FINE = f5.Mesh(span=48, chord=16, chord_spacing="TANH", core_radius_m=1e-7, threads=6)
AVL_MESH = dict(chord=12, span=60, aligned=True)
AVL_STOCK = dict(chord=12, span=30, aligned=False)  # strips and vortex cores as AeroSandbox writes them, see mesh.csv
LOADS = ["CL", "Cm", "CDi", "CL_wing", "Cm_wing", "CL_tail", "Cm_tail"]


def cases():
    for source in (SOURCE, VTAIL):
        for setup in json.loads(source.read_text())["configurations"]:
            yield source, setup


def shares(rows, plane):
    """Totals, and the shares of the wing and the tail. The rest of Cm in AVL is the body's."""
    out = rows[["CL", "Cm", "CDi"]].copy()
    for label, names in (("wing", [w.name for w in plane.wings[:1]]), ("tail", [w.name for w in plane.wings[1:] if w.name != "fin"])):
        for key in ("CL", "Cm"):
            out[f"{key}_{label}"] = sum((rows[f"{key} {n}"] for n in names), 0. * rows.CL)
    return out.reset_index(drop=True)


def gate(job):
    source, name, options = job
    try:
        return len(readback.check(source, name, **options)), None
    except readback.GeometryMismatch as error:
        return 0, str(error)


def flow5(source, setup, out, checks, alphas, mesh=COARSE, wakes=("body", "stream", "settled"), wing_lift=None):
    """{wake: loads}, solved together where the wake direction is shared."""
    name = setup["name"]
    plane, state = load(name, source, body=False)
    left_out = [w.name for w in plane.wings if w.name == "fin"]
    plane.wings = [w for w in plane.wings if w.name != "fin"]
    aspect = plane.b_ref ** 2 / plane.s_ref
    wanted = {"body": 0. * alphas, "stream": alphas, "at 4 deg": 0. * alphas + 4}
    if wing_lift is not None:
        wanted["settled"] = settled(alphas, wing_lift, aspect)
    needs, notes = {}, {}
    for kind in wakes:
        for k, wake in enumerate(np.round(wanted[kind], 3)):
            ends, note = [(wake, 1.)], ""
            if len(plane.wings) > 1 and gap(plane, wake) < NEEDED:
                sides = [next((w for w in np.round(wake + s * np.arange(.1, 8., .1), 3) if gap(plane, w) >= NEEDED), None) for s in (-1, 1)]
                if None in sides:
                    ends, note = [], "the wake runs through the tail in every nearby direction"
                else:
                    low, high = sides
                    ends = [(low, (high - wake) / (high - low)), (high, (wake - low) / (high - low))]
                    note = f"the wake at {wake:g} deg would hit the tail; joined from {low:g} and {high:g}"
            needs[kind, k], notes[kind, k] = ends, note
    solves = sorted({(float(w), k) for (_, k), ends in needs.items() for w, _ in ends})
    if not solves:
        return {}
    folder = out / source.stem / name / f"flow5-{mesh.span}x{mesh.chord}-{'-'.join(wakes).replace(' ', '')}"
    f5.solve(folder, plane, state, [alphas[k] for _, k in solves], mesh, wake=[w for w, _ in solves])
    checks.append((source, name, dict(flow5=folder, leave_out=left_out)))
    rows = shares(f5.loads(folder), plane)
    found = {}
    for kind in wakes:
        table = []
        for k, alpha in enumerate(alphas):
            ends = needs[kind, k]
            values = sum((weight * rows.iloc[solves.index((float(w), k))] for w, weight in ends)) if ends else pd.Series(np.nan, index=LOADS)
            table.append({"body_alpha_deg": alpha, "wake_deg": wanted[kind][k], "note": notes[kind, k], **values})
        found[kind] = pd.DataFrame(table)
    return found


def avl(source, setup, out, checks, alphas, body, claf, mesh=AVL_MESH):
    name = setup["name"]
    plane, state = load(name, source, body=body)
    folder = out / source.stem / name / f"avl-{'body' if body else 'bare'}-{claf.replace(' ', '')}-{mesh['chord']}x{mesh['span']}{'' if mesh['aligned'] else '-stock'}"
    rows = avl_run.polar(folder, plane, state, alphas, claf=claf, **mesh)
    checks += [(source, name, dict(avl=folder / f"a{a:g}", claf=claf, body=body)) for a in alphas]
    return shares(rows, plane).assign(body_alpha_deg=alphas, wake_deg=0., note="")


def tail_off_name(setup, setups):
    """The configuration with the same wing, wing setting and roots, without a tail."""
    wing = setup["surfaces"][0]
    same = [c for c in setups if c["surfaces"] == [wing] and c["body"] == setup["body"]
            and (c["incidence_deg"].get(wing) or 0) == (setup["incidence_deg"].get(wing) or 0)]
    same.sort(key=lambda c: ("no_fillet" in c["name"]) != ("no_fillet" in setup["name"]))
    return same[0]["name"]


def solve_all(out, checks):
    tables = []

    def add(source, setup, method, claf, body, wake, table, mesh):
        tables.append(table.assign(source=source.name, configuration=setup["name"], report_id=setup.get("report_id", ""),
                                   report_alpha_deg=table.body_alpha_deg + setup.get("report_alpha_minus_body_alpha_deg", 0),
                                   code=method, claf=claf, body=body, wake=wake, mesh=mesh))

    def avl_case(case):
        source, setup = case
        alphas = ALPHAS - setup.get("report_alpha_minus_body_alpha_deg", 0)
        plane, _ = load(setup["name"], source)
        clafs = ["written", "one"] + ([f"one on {plane.wings[0].name}", f"one on {plane.wings[1].name}"] if len(plane.wings) > 1 else [])
        for body in ([False] if setup["surfaces"] else []) + ([True] if setup["body"] else []):
            for claf in clafs if setup["surfaces"] else ["written"]:
                table = avl(source, setup, out, checks, alphas, body, claf, AVL_MESH if setup["surfaces"] else AVL_STOCK)
                label = claf if claf in ("written", "one") else "one on the wing only" if claf.endswith(plane.wings[0].name) else "one on the tail only"
                add(source, setup, "AVL", label, body, "body axis", table, "12x60 aligned")
                if setup["surfaces"] and claf in ("written", "one"):
                    table = avl(source, setup, out, checks, alphas, body, claf, AVL_STOCK)
                    add(source, setup, "AVL", label, body, "body axis", table, "12x30 AeroSandbox")
        print("AVL", setup["name"], flush=True)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(avl_case, cases()))

    # flow5 needs one run per set of surfaces and settings: fillets, bodies and fins make no difference to it.
    groups = {}
    for source, setup in cases():
        surfaces = [s for s in setup["surfaces"] if s != "fin"]
        if surfaces:
            key = json.dumps([source.name, surfaces, {k: v for k, v in setup["incidence_deg"].items() if v}, setup.get("moment_point_m")], sort_keys=True)
            groups.setdefault(key, []).append((source, setup))
    leaders = sorted((g[0] for g in groups.values()), key=lambda c: len(c[1]["surfaces"]))
    setups = {s: json.loads(s.read_text())["configurations"] for s in (SOURCE, VTAIL)}
    results = {}

    def flow5_case(case):
        source, setup = case
        alphas = ALPHAS - setup.get("report_alpha_minus_body_alpha_deg", 0)
        alone = [s for s in setup["surfaces"] if s != "fin"] == setup["surfaces"][:1]
        lift = None
        if not alone:
            lift = results[source, tail_off_name(setup, setups[source])]["body"].CL_wing.to_numpy()
        plane, _ = load(setup["name"], source, body=False)
        plane.wings = [w for w in plane.wings if w.name != "fin"]
        reference = "body" if gap(plane, 0.) >= NEEDED else "at 4 deg"
        found = flow5(source, setup, out, checks, alphas, wakes=("body",) if alone else tuple(dict.fromkeys((reference, "body", "stream", "settled"))), wing_lift=lift)
        fine = flow5(source, setup, out, checks, alphas, FINE, wakes=(reference,))[reference]
        # First order in the strip width: the value at none is fine + (fine - coarse) x 24 / (48 - 24).
        extra = 2 * (fine[LOADS] - found[reference][LOADS])
        return {**found, "extra": extra}
    members = {(g[0][0], g[0][1]["name"]): g for g in groups.values()}
    alone = [c for c in leaders if len([s for s in c[1]["surfaces"] if s != "fin"]) == 1]
    for part in (alone, [c for c in leaders if c not in alone]):
        with ThreadPoolExecutor(3) as pool:
            for (source, setup), found in zip(part, pool.map(flow5_case, part)):
                for _, member in members[source, setup["name"]]:
                    results[source, member["name"]] = found
                print("flow5", setup["name"], flush=True)
    for (source, name), found in results.items():
        setup, = [c for c in setups[source] if c["name"] == name]
        for kind in ("body", "settled", "stream"):
            if kind in found:
                table = found[kind].copy()
                add(source, setup, "flow5", "", False, "body axis" if kind == "body" else kind, table, "24x16")
                table[LOADS] += found["extra"]
                add(source, setup, "flow5", "", False, "body axis" if kind == "body" else kind, table, "extrapolated")
    keys = ["source", "configuration", "code", "mesh", "body", "claf", "wake", "report_alpha_deg"]
    return pd.concat(tables).sort_values(keys, ignore_index=True)


def upwash(out, checks):
    """Change of tail-on loads per degree of extra upwash at the tail, from the tail setting +-1 deg about its own."""
    rows = []
    for source, setup in cases():
        tails = [s for s in setup["surfaces"][1:] if s != "fin"]
        if not tails:
            continue
        name, alphas = tails[0], ALPHAS - setup.get("report_alpha_minus_body_alpha_deg", 0)
        base = setup["incidence_deg"].get(name) or 0.
        for claf in ("written", "one"):
            for body in (False, True):
                ends = []
                for step in (-1., 1.):
                    data = json.loads(source.read_text())
                    next(c for c in data["configurations"] if c["name"] == setup["name"])["incidence_deg"][name] = base + step
                    varied = variant(out / f"variants/{source.stem}-{setup['name']}-setting{step:+g}", source, data)
                    ends.append(avl(varied, setup, out / f"upwash{step:+g}", checks, alphas[[2, 4]], body, claf))
                slope = (ends[1][LOADS] - ends[0][LOADS]).mean() / 2
                rows.append(dict(source=source.name, configuration=setup["name"], code="AVL", claf=claf, body=body,
                                 dCL_per_deg=slope.CL, dCm_per_deg=slope.Cm))
        data = json.loads(source.read_text())
        ends = []
        for step in (-1., 1.):
            next(c for c in data["configurations"] if c["name"] == setup["name"])["incidence_deg"][name] = base + step
            varied = variant(out / f"variants/{source.stem}-{setup['name']}-setting{step:+g}", source, data)
            ends.append(flow5(varied, setup, out / f"upwash{step:+g}", checks, alphas[[2, 4]], wakes=("at 4 deg",)).get("at 4 deg"))
        if all(e is not None for e in ends):
            slope = (ends[1][LOADS] - ends[0][LOADS]).mean() / 2
            rows.append(dict(source=source.name, configuration=setup["name"], code="flow5", claf="", body=False,
                             dCL_per_deg=slope.CL, dCm_per_deg=slope.Cm))
    return pd.DataFrame(rows)


def variant(folder, source, data):
    """A changed copy of the source, with its contours, that runs and is read back like the original."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / source.name
    path.write_text(json.dumps(data))
    link = folder / "airfoils"
    if not link.exists():
        link.symlink_to(source.parent / "airfoils")
    return path


def slopes(table):
    """Least squares over reported incidences -4 to 8, and tail-on less tail-off."""
    rows = []
    keys = ["source", "configuration", "report_id", "code", "claf", "body", "wake", "mesh"]
    used = table[(table.report_alpha_deg <= 8) & table.CL.notna()]
    setups = {s.name: json.loads(s.read_text())["configurations"] for s in (SOURCE, VTAIL)}
    for key, part in used.groupby(keys, sort=False):
        row = dict(zip(keys, key))
        a, cl, cm = part.report_alpha_deg, part.CL, part.Cm
        row |= dict(points=len(part), CL_per_deg=np.polyfit(a, cl, 1)[0], CL_at_0=np.polyfit(a, cl, 1)[1])
        row |= dict(dCm_dCL=np.polyfit(cl, cm, 1)[0], Cm_at_zero_CL=np.polyfit(cl, cm, 1)[1]) if np.ptp(cl) else dict(Cm_per_deg=np.polyfit(a, cm, 1)[0])
        setup = next(c for c in setups[row["source"]] if c["name"] == row["configuration"])
        if len([s for s in setup["surfaces"] if s != "fin"]) > 1:
            off_name = tail_off_name(setup, setups[row["source"]])
            claf = {"one on the wing only": "one", "one on the tail only": "written"}.get(row["claf"], row["claf"])
            wake = "body axis"  # nothing behind the wing: the wake direction hardly matters
            off = table[(table.source == row["source"]) & (table.configuration == off_name) & (table.code == row["code"])
                        & (table.claf == claf) & (table.body == row["body"]) & (table.wake == wake) & (table.mesh == row["mesh"])]
            both = part.merge(off, on="report_alpha_deg", suffixes=("", "_off"))
            dcm, dcl = both.Cm - both.Cm_off, both.CL - both.CL_off
            row |= dict(tail_off=off_name, dCm_tail_at_4=np.interp(4, both.report_alpha_deg, dcm), dCL_tail_at_4=np.interp(4, both.report_alpha_deg, dcl),
                        dCm_tail_per_deg=np.polyfit(both.report_alpha_deg, dcm, 1)[0])
        rows.append(row)
    return pd.DataFrame(rows)


def main(out):
    checks = []
    table = solve_all(out, checks)
    extra = upwash(out, checks)
    unique = {json.dumps([str(c[0]), c[1], {k: str(v) for k, v in c[2].items()}]): c for c in checks}
    with ProcessPoolExecutor(8) as pool:
        results = list(pool.map(gate, unique.values(), chunksize=4))
    failures = [(json.loads(k)[1:], e) for k, (_, e) in zip(unique, results) if e]
    if failures:
        for where, error in failures[:10]:
            print(where, error)
        raise SystemExit(f"READ-BACK FAILED on {len(failures)} of {len(results)} runs. No predictions written.")
    order = ["source", "configuration", "report_id", "report_alpha_deg", "body_alpha_deg", "code", "claf", "body", "wake", "wake_deg", "mesh", *LOADS, "note"]
    for name, frame in (("predictions.csv", table[order]), ("slopes.csv", slopes(table)), ("upwash.csv", extra)):
        frame.to_csv(HERE / name, index=False, float_format="%.6g", lineterminator="\n")
    digest = lambda p: sha256(Path(p).read_bytes()).hexdigest()
    (HERE / "predictions.json").write_text(json.dumps(dict(
        frozen=dict(sorted({n: digest(HERE / n) for n in ("predictions.csv", "slopes.csv", "upwash.csv")}.items())),
        source={p.name: digest(p) for p in (SOURCE, VTAIL)}, contours={p.name: digest(p) for p in sorted((SOURCE.parent / "airfoils").glob("*.dat"))},
        scripts={p.name: digest(p) for p in sorted(HERE.glob("*.py"))}, worker=digest(os.environ["FLOW5_WORKER"]), avl=avl_run.SHA256,
        readback=dict(runs=len(results), checks=sum(n for n, _ in results), failures=0), rows=len(table)), indent=1) + "\n")
    print(f"{len(table)} rows; read-back passed on {len(results)} runs, {sum(n for n, _ in results)} checks")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
