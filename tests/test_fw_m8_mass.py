from collections import defaultdict
from copy import deepcopy
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tarfile

import pytest

from tools.fw_m8.mass import FILES, LEVELS, _model_grid, compare_mission, reconstruct_model
from tools.fw_m8.physics import M3, M3_SHA256, digest, read_public_mission


ROOT = Path(__file__).resolve().parents[1]
B06 = "0cc24c4a122885c07a5ffc4e9c1c4145e2b3c5ae"
B19 = "a78b47fbd62a3b83396267892227eb41eb526409"
B06_DESIGN = "designs/fw1-b/flying-wing-1"
B19_DESIGN = "inputs/designs/flying-wing-1"
B19_ARCHIVE = "docs/studies/fw3-issue-28/baseline/b19-frozen.tar.gz"
B19_ARCHIVE_SHA = "170576000436dcd8c06dc44837729d69726936da0dc85816e167ea2d6520e4e8"


def git(*args):
    return subprocess.check_output(("git", *args), cwd=ROOT)


def blob(revision, path):
    return git("cat-file", "blob", f"{revision}:{path}")


@pytest.fixture(scope="module")
def b06():
    directory = f"{B06_DESIGN}/geometry/b06"
    geometry = {name: blob(B06, f"{directory}/{name}") for name in FILES}
    workbook = blob(B06, f"{B06_DESIGN}/workbook.xlsx")
    names = git("ls-tree", "--name-only", f"{B06}:data/catalog").decode().splitlines()
    catalog = {name: blob(B06, f"data/catalog/{name}") for name in names if name.endswith(".json")}
    result = blob(B06, f"{B06_DESIGN}/runs/evaluation-cfbdc213877d4857a1a080f7148207c1/result.json")
    return (geometry, workbook, catalog), json.loads(result)


@pytest.fixture(scope="module")
def b19():
    archive = digest(blob(B19, B19_ARCHIVE), B19_ARCHIVE_SHA, "B19 frozen inputs")
    directory = f"{B19_DESIGN}/geometry/b19"
    with tarfile.open(fileobj=BytesIO(archive)) as package:
        geometry = {name: package.extractfile(f"{directory}/{name}").read() for name in FILES}
        workbook = package.extractfile(f"{B19_DESIGN}/workbook.xlsx").read()
        names = [name for name in package.getnames() if name.startswith("inputs/catalog/") and name.endswith(".json")
                 and name.count("/") == 2]
        catalog = {name.rsplit("/", 1)[-1]: package.extractfile(name).read() for name in names}
    data = digest((M3 / "result.json.gz").read_bytes(), M3_SHA256, "B19 historical M3 result")
    return (geometry, workbook, catalog), json.loads(gzip.decompress(data))


def assert_mass(actual, expected, tensor=None):
    assert not actual["gaps"]
    assert actual["mass_kg"] == pytest.approx(expected["mass_kg"], abs=1e-8)
    assert actual["cg_xyz_m"] == pytest.approx(expected["cg_xyz_m"], abs=1e-8)
    for a, b in zip(actual["inertia_kg_m2"], tensor or expected["inertia_kg_m2"], strict=True):
        assert a == pytest.approx(b, abs=1e-8)


def test_b06_mass_cg_and_tensor_match_historical_evidence(b06):
    inputs, historical = b06
    model = reconstruct_model(*inputs)
    for key, expected in historical["mass_cases"].items():
        assert_mass(model.evaluate(key), expected)
    assert model.evaluate("pack_forward")["cg_xyz_m"][0] < model.evaluate("pack_aft")["cg_xyz_m"][0]


def test_b19_archived_native_cruise_mass_cg_and_tensor(b19):
    inputs, historical = b19
    model = reconstruct_model(*inputs)
    for row in historical["mission_result"]["records"].values():
        if row["phase"] != "cruise":
            continue
        condition = row["condition"]
        assert_mass(model.evaluate(condition["placement"], condition["mass_case"]), condition,
                    row["checks"]["W12"]["evidence"]["inertia_kg_m2"])


def test_m7_placement_binding_contract_rejects_stale_cg_or_inertia(b19):
    inputs, historical = b19
    model = reconstruct_model(*inputs)
    # Translate actual M3 cruise comparisons into the M7 placement schema.
    # Numerical expectations and the recorded tensors both originate in M3;
    # compare_mission independently derives all values from original inputs.
    contexts = defaultdict(list)
    for row in historical["mission_result"]["records"].values():
        if row["phase"] != "cruise" or row["mode"] != "off" or row["condition"]["day"] != "warm":
            continue
        condition = row["condition"]
        placement = condition["placement"]
        contexts[condition["mass_case"]].append({
            "id": placement, "battery_x_m": condition["battery_x_m"],
            "battery_xyz_m": model.placements[placement]["battery"],
            "mass_kg": condition["mass_kg"], "cg_xyz_m": condition["cg_xyz_m"],
            "inertia_kg_m2": row["checks"]["W12"]["evidence"]["inertia_kg_m2"],
        })
    packed = [{"mass_case": level, "placements": contexts[level]} for level in LEVELS]
    mission = {"revision": model.revision, "source_hashes": dict(model.bindings),
               "primary": packed[0], "variations": packed[1:], "grid": []}
    assert compare_mission(model, mission, include_grid=False)["unique_level_placements"] == 6
    for field, pattern in (("cg_xyz_m", "CG"), ("inertia_kg_m2", "inertia")):
        broken = deepcopy(mission)
        row = broken["primary"]["placements"][0]
        row[field][0 if field == "cg_xyz_m" else 1] = [.1, .1, .1] if field == "inertia_kg_m2" else .1
        with pytest.raises(ValueError, match=pattern):
            compare_mission(model, broken, include_grid=False)


def test_mass_binding_and_missing_spar_fail_closed(b06):
    (geometry, workbook, catalog), _ = b06
    with pytest.raises(ValueError, match="stale workbook"):
        reconstruct_model(geometry, workbook + b"\n", catalog)
    sections_changed = dict(geometry)
    sections_changed["sections.json"] += b"\n"
    with pytest.raises(ValueError, match="stale sections"):
        reconstruct_model(sections_changed, workbook, catalog)
    raw = {key: json.loads(value) for key, value in geometry.items()}
    raw["analysis.json"].pop("spar")
    stripped_spar = json.dumps(raw["analysis.json"]).encode()
    raw["candidate.json"]["analysis_sha256"] = sha256(stripped_spar).hexdigest()
    reduced_geometry = geometry | {"analysis.json": stripped_spar,
                                   "candidate.json": json.dumps(raw["candidate.json"]).encode()}
    result = reconstruct_model(reduced_geometry, workbook, catalog).evaluate("pack_forward")
    assert result["mass_kg"] is not None
    assert result["cg_xyz_m"] is None
    assert result["inertia_kg_m2"] is None
    assert result["gaps"] == ["wing_spar: CG station"]


def test_independent_b19_installed_grid_matches_historical_locations(b19):
    inputs, _ = b19
    model = reconstruct_model(*inputs)
    m0 = read_public_mission()
    grid = _model_grid(model)
    assert list(grid) == m0["grid"]
    for context in (m0["primary"], *m0["variations"]):
        if context["mass_case"] != "expected":
            continue
        for row in context["placements"]:
            if row["id"] not in grid:
                continue
            battery = grid[row["id"]]
            assert battery[0] == pytest.approx(row["battery_x_m"], abs=1e-8)
            rebuilt = model.evaluate("pack_forward", context["mass_case"], battery=battery)
            assert not rebuilt["gaps"]
            assert rebuilt["mass_kg"] == pytest.approx(row["mass_kg"])
            assert rebuilt["cg_xyz_m"] == pytest.approx(row["cg_xyz_m"], abs=1e-8)

@pytest.mark.parametrize(("fault", "match"), [
    ("section frame", "section up unit norm"),
    ("signed controls", "unsupported signed control travel"),
    ("spar root", "outside exported joint skin"),
    ("definition", "missing original"),
])
def test_semantically_incompatible_rebound_light_export_rejected(b06, fault, match):
    (geometry, workbook, catalog), _ = b06
    data = {key: json.loads(value) for key, value in geometry.items()}
    candidate = data["candidate.json"]
    analysis = data["analysis.json"]
    if fault == "section frame":
        for _, section in data["sections.json"]["wing"]:
            section["up_axis"] = [2 * value for value in section["up_axis"]]
    elif fault == "signed controls":
        for row in data["controls.json"].values():
            row.update(min_deg=89, max_deg=90, positive_rotation_axis=[0, 0, 0])
    elif fault == "spar root":
        for half in analysis["spar"]["halves"].values():
            half["axis_root_mm"][1] += 50
    else:
        data["definition.json"].clear()
    outputs = {}
    for kind in ("sections", "definition", "controls", "analysis"):
        filename = f"{kind}.json"
        outputs[filename] = json.dumps(data[filename]).encode()
        digest = sha256(outputs[filename]).hexdigest()
        candidate[f"{kind}_sha256"] = digest
        if kind in {"definition", "sections"}:
            analysis[f"{kind}_sha256"] = digest
    outputs["candidate.json"] = json.dumps(candidate).encode()
    with pytest.raises(ValueError, match=match):
        reconstruct_model(outputs, workbook, catalog)


def test_bound_mass_inputs_are_read_only(b06):
    model = reconstruct_model(*b06[0])
    with pytest.raises(TypeError):
        model.parts["motor"]["station_x"] = 1000
    with pytest.raises(TypeError):
        model.catalog[model.parts["motor"]["catalog_id"]]["mass_kg"]["expected"] = 0
    with pytest.raises(TypeError):
        model.placements["pack_forward"]["battery"][0] = 0
